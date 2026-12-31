"""七餐候選、按效期扣抵庫存與採買計價（純規劃與計價；跨領域規則經 PlanningRules port 傳入）。"""
from collections import Counter,defaultdict
from decimal import Decimal, ROUND_CEILING
import re
from itertools import combinations, combinations_with_replacement, permutations
from .search import PROTEINS, components, overlap, repetition, protein_variety, weekly_paths
from .taste import blocked
from .allocation import allocate, applied
from .catalog_options import catalog_options

class NoFeasiblePlan(ValueError): pass

class BudgetShortfall(NoFeasiblePlan):
    def __init__(self, minimum, affordable=None):
        self.affordable = affordable
        self.minimum = minimum
        super().__init__(f"預算不足，最低需 NT${minimum:,.0f}")


# 取自 V1.3.5 展示版 market.js；每人原始份量，不按預算縮減。
COOKING_NOTICE = "使用食用油與鹽適量調味；食材與調味料須人工核對過敏原，肉品及蛋務必煮熟。"


def meal_conflicts(rules, title, steps, names, restrictions):
    return rules.conflict([title, *steps, *names], restrictions)


def saved_day_conflicts(rules, day, restrictions):
    steps = day["steps"]
    # Only built-in meals append this display notice. Keep all catalog instructions.
    if "recipe_id" not in day and steps and steps[-1] == COOKING_NOTICE:
        steps = steps[:-1]
    return meal_conflicts(rules, day["title"], steps, (i["name"] for i in day["ingredients"]), restrictions)


POOL = [
 ('番茄雞蛋豆腐飯','炒鍋',[('白米',90,'克'),('牛番茄',120,'克'),('雞蛋',2,'顆'),('板豆腐',150,'克'),('青花菜',100,'克')],['用炒鍋加水煮飯。','番茄、豆腐與蛋炒熟，青花菜汆燙搭配。']),
 ('雞胸高麗菜飯','炒鍋',[('白米',90,'克'),('雞胸肉',130,'克'),('高麗菜',180,'克')],['用炒鍋加水煮飯。','雞肉切片炒熟，高麗菜炒熟。']),
 ('地瓜豆腐蔬菜餐','電鍋',[('地瓜',250,'克'),('板豆腐',200,'克'),('青花菜',150,'克'),('紅蘿蔔',80,'克')],['地瓜蒸熟。','豆腐、蔬菜蒸熟後調味。']),
 ('雞肉番茄拌飯','炒鍋',[('白米',90,'克'),('雞胸肉',130,'克'),('牛番茄',150,'克'),('青花菜',100,'克')],['用炒鍋加水煮飯。','炒熟雞肉與番茄；蔬菜汆燙。']),
 ('高麗菜蛋豆腐飯','炒鍋',[('白米',90,'克'),('雞蛋',2,'顆'),('板豆腐',150,'克'),('高麗菜',150,'克')],['用炒鍋加水煮飯。','高麗菜、豆腐與蛋炒熟。']),
 ('雞胸地瓜蔬菜餐','電鍋',[('地瓜',250,'克'),('雞胸肉',150,'克'),('紅蘿蔔',100,'克'),('青花菜',100,'克')],['地瓜蒸熟。','雞肉與蔬菜蒸熟。']),
 ('番茄蔬菜豆腐飯','炒鍋',[('白米',90,'克'),('板豆腐',220,'克'),('牛番茄',120,'克'),('紅蘿蔔',80,'克'),('高麗菜',100,'克')],['用炒鍋加水煮飯。','豆腐及蔬菜炒熟後搭配。'])
]

def price_needs(rules, amounts, quotes, cache, whole, budget, minimum=None, *, estimate=False):
    purchases=[]
    total=Decimal(0)
    for (name,unit),qty in (amounts.items() if estimate else sorted(amounts.items())):
        if qty <= 0:
            continue
        key=(name,unit,qty)
        if key not in cache:
            options = quotes.get((name,unit))
            if not options:
                # A stock-only ingredient cannot cover the full week.
                return None
            if options[0].get("source_type") == "wholesale":
                # Sold by weight. Never round wholesale needs to a whole kilogram.
                cache[key] = dict(offer=options[0], packs=1,
                                  total=Decimal(str(options[0]["price"]))*qty/1000)
            else:
                cache[key]=rules.select_quotes(options,name,qty,unit)[0]
        quote=cache[key]
        line_total = quote['total']
        if whole:
            line_total = line_total.to_integral_value(rounding=ROUND_CEILING)
        total += line_total
        if total>budget and minimum is not None and total>=minimum: return None
        if estimate:
            continue
        purchases.append(dict(name=name,quantity=float(qty),unit=unit,offer=quote['offer'],packs=quote['packs'],total=int(line_total) if whole else float(line_total)))
    return total, purchases


def reprice(rules, days, offers, stock, budget):
    quotes = defaultdict(list)
    for offer in offers:
        if offer["availability"] != "out_of_stock" and offer["currency"] == "TWD":
            quotes[offer["product_name"], offer["unit"]].append(offer)
    amounts = Counter()
    for day in days:
        for item in day["ingredients"]:
            amounts[item["name"],item["unit"]] += Decimal(str(item["quantity"]))
    amounts.subtract(applied(days, stock))
    return price_needs(rules, amounts, quotes, {}, True, budget)


def build_plan(rules, budget, people, tools, restrictions, offers, legacy_catalog=None, profile=None, *, urgent=(), count=7, fixed=(), skip=None, catalog=None, previous=(), stock=None, swap_day=None, week=None):
    """在預算內按保鮮、主食材多樣性及偏好挑選七餐。"""
    if legacy_catalog is not None:
        return build_legacy_plan(rules, budget, people, tools, restrictions, offers, legacy_catalog, profile)
    pool=[]
    quotes=defaultdict(list)
    for offer in offers:
        if offer['availability']!='out_of_stock' and offer['currency']=='TWD':
            quotes[(offer['product_name'],offer['unit'])].append(offer)
    available = set(quotes) | set(stock or {})
    for title,tool,needs,steps in POOL:
        needs=[*needs,('食用油',10,'毫升'),('鹽',1,'克')]
        if tool in tools and not meal_conflicts(rules, title, steps, (n for n,_,_ in needs), restrictions) and all((n,u) in available for n,_,u in needs):
            pool.append((title,tool,needs,steps))
    pool = [(title, tool, [(n,q*people,u) for n,q,u in needs], steps)
            for title,tool,needs,steps in pool]
    sources = {}
    seen = {meal[0] for meal in pool}
    for meal, row in catalog_options(rules, catalog or [], tools, restrictions, available, people):
        if meal[0] not in seen:
            sources[meal[0]] = row
            pool.append(meal)
            seen.add(meal[0])
    metadata = {}
    scores = {}
    for title, _, needs, _ in pool:
        row = sources.get(title, {})
        key = rules.catalog_key(row) if row.get("source") else rules.legacy_key(title)
        fs = rules.features(row.get("ingredients") or [{"name": n} for n,_,_ in needs], row.get("cuisine"))
        metadata[title] = dict(preference_key=key, preference_features=fs,
                               rating=profile.stars.get(key) if profile else None)
        scores[title] = profile.score(key, fs) if profile else 0
    pool = [m for m in pool if not blocked(profile, metadata[m[0]]["preference_key"], m[0])]
    if stock:
        def covered(meal):
            need = Counter()
            for name, qty, unit in meal[2]:
                if (name,unit) not in quotes:
                    need[name,unit] += qty
            return all(q <= sum(v for _,v in stock[k]) for k,q in need.items())
        pool = [meal for meal in pool if covered(meal)]
    components_by_meal = [components(meal[2]) for meal in pool] if catalog is not None else []
    groups = [main for main,_ in components_by_meal]
    search = catalog is not None and not fixed and len(pool) > 12
    progress = [0]
    def estimate(amounts):
        cost = price_needs(rules, amounts, quotes, cache, True, budget, estimate=True)
        return cost[0] if cost is not None else None

    names_by_meal = [{x[0] for x in meal[2]} for meal in pool]
    minimum=None
    best=None
    cache={}
    if fixed:
        # Lock six dinners by title and reprice their combined packages with each alternative.
        titles = [meal[0] for meal in pool]
        if any(name not in titles for name in fixed):
            raise NoFeasiblePlan("原菜單條件已變更，請重新排週")
        locked = tuple(titles.index(name) for name in fixed)
        combos = (locked+(i,) for i, name in enumerate(titles) if name != skip and name not in fixed)
        if not any(name != skip and name not in fixed for name in titles):
            raise NoFeasiblePlan("目前沒有不重複且可完整計價的替代菜")
    elif catalog is not None:
        if len(pool) < count:
            raise NoFeasiblePlan("排除忌口與低星後，可完整計價的不重複菜色不足，請確認廚具、評價與報價")
        combos = (weekly_paths(pool, count, urgent, scores, stock, estimate, budget, week, progress)
                  if search else combinations(range(len(pool)), count))
    else:
        combos = combinations_with_replacement(range(len(pool)),count)
    for combo in combos:
        diversity=len(set(combo))
        if not urgent and best and diversity < -best[0][1]: continue
        amounts=Counter()
        for i in combo:
            for name,q,unit in pool[i][2]:
                amounts[(name,unit)]+=q
        if stock:
            order = list(combo)
            if fixed:
                order.insert((swap_day or len(order))-1, order.pop())
            elif urgent and not search:
                pending = list(urgent)
                ordered = []
                while pending and order:
                    i = min(order, key=lambda j: tuple(n not in names_by_meal[j] for n in pending))
                    ordered.append(i)
                    order.remove(i)
                    pending = [n for n in pending if n not in names_by_meal[i]]
                order = ordered + order
            amounts.subtract(allocate((pool[i][2] for i in order), stock))
        cost = price_needs(rules, amounts, quotes, cache, catalog is not None, budget, minimum)
        if cost is None:
            continue
        total, purchases = cost
        minimum = total if minimum is None else min(minimum,total)
        if total > budget:
            continue
        used = {name for name, _ in amounts}
        priority = tuple(name not in used for name in urgent)
        recent = fixed and pool[combo[-1]][0] in previous
        penalty = previous.index(pool[combo[-1]][0])+1 if recent else 0
        affinity = sum(scores[pool[i][0]] for i in combo)
        ordered = order if stock else combo
        if fixed and not stock and swap_day:
            ordered = list(combo)
            ordered.insert(swap_day-1, ordered.pop())
        selected = [groups[i] for i in ordered] if groups else []
        variety = repetition(selected) + (overlap(components_by_meal[i][1] for i in ordered) if groups else 0,)
        storage_rank = ()
        if fixed and swap_day and not stock:
            hint = shortest_storage(rules, (name for name, _, _ in pool[combo[-1]][2]))
            storage_rank = swap_priority(hint, swap_day)
        rank=(priority,-diversity,penalty,variety,storage_rank,-affinity,protein_variety(selected),-sum(pool[i][0] in sources for i in combo),total,combo)
        if best is None or rank<best[0]:
            best=(rank,purchases,order if stock and not fixed else combo)
    if best is None and minimum is not None:
        raise BudgetShortfall(minimum, progress[0] if search else None)
    if best is None: raise NoFeasiblePlan('目前沒有符合預算、廚具、忌口及完整報價的七餐方案')
    (*_,total,_index),purchases,combo=best
    replacement = pool[combo[-1]][0] if fixed else None
    remaining=Counter(combo)
    days=[]
    while remaining:
        for i in list(remaining):
            title,tool,needs,steps=pool[i]
            days.append(dict(day=len(days)+1,title=title,tool=tool,
                ingredients=[dict(name=n,quantity=float(q),unit=u) for n,q,u in needs],
                steps=[*steps, COOKING_NOTICE]))
            days[-1].update(metadata[title])
            if groups:
                days[-1]["main_group"] = groups[i]
            if title in sources:
                row = sources[title]
                days[-1].update(required_kitchenware=row["tools"], difficulty=row.get("difficulty","medium"),
                                minutes=row.get("minutes"), recipe_id=row["id"],source_url=row["url"],license=row["license"],
                                steps=steps, demo_portions=row["estimated"])
            remaining[i]-=1
            if remaining[i]==0: del remaining[i]
    if fixed:
        days = [next(d for d in days if d["title"] == replacement)]
    return total,days,purchases



def build_legacy_plan(rules, budget, people, tools, restrictions, offers, catalog=(), profile=None):
    """完整報價及家庭限制是硬條件。在可負擔方案中先多樣性、再偏好、最後整包成本。
    保留七道原候選；另外挑至多五道完全有報價、廚具及份量的資料庫食譜。
    """
    profile=profile or rules.new_profile()
    pool=[]
    quotes=defaultdict(list)
    for offer in offers:
        if offer['availability']!='out_of_stock' and offer['currency']=='TWD':
            quotes[(offer['product_name'],offer['unit'])].append(offer)
    def candidate(title, tool_names, needs, steps, key, fs, difficulty="medium", minutes=None, allergens=()):
        if blocked(profile, key, title): return None
        if not set(tool_names)<=tools or rules.conflict([title,*steps,*[n for n,_,_ in needs]],restrictions) or rules.conflict(allergens,restrictions,{"allergen"}):
            return None
        if not needs or not all((n,u) in quotes for n,_,u in needs): return None
        return dict(title=title,tools=tool_names,needs=needs,steps=steps,preference_key=key,
                    preference_features=fs,difficulty=difficulty,minutes=minutes,score=profile.score(key,fs))
    for title,tool,needs,steps in POOL:
        needs=[*needs,('食用油',10,'毫升'),('鹽',1,'克')]
        row=candidate(title,[tool],[(n,Decimal(q)*people,u) for n,q,u in needs],steps,rules.legacy_key(title),
                      rules.features([{"name":n} for n,_,_ in needs]))
        if row: pool.append(row)
    imported=[]
    for r in catalog:
        # 不把「適量」視為可計價數字；不猜缺失的報價、單位、人份或替代食材。
        base=r.get("servings")
        if not isinstance(base,int) or base<1 or not r.get("required_kitchenware") or not r.get("steps"): continue
        needs=[]
        for i in r["ingredients"]:
            n,u=i["name"],i["unit"]
            if n in ("水","清水","冷開水"): continue
            qty=(Decimal(str(i["quantity"]))*people/base).quantize(Decimal("0.001"))
            if u=="適量" or qty<=0 or qty>999999: break
            needs.append((n,qty,u))
        else:
            allergens=[t.split(":",1)[1] for t in r.get("tags",[]) if t.startswith("過敏原:")]
            allergens += [v for a in allergens for v in rules.allergen_categories.get(a,())]
            row=candidate(r["title"],r["required_kitchenware"],needs,r["steps"],
                rules.catalog_key({"source":r["catalog_source"],"external_id":r["external_id"]}),
                rules.features(r["ingredients"],r.get("cuisine_tag")),r["difficulty"],r.get("minutes"),allergens)
            if row:
                # 單餐整包成本已超出整週預算者不入選。
                amounts=Counter()
                for n,q,u in needs: amounts[n,u]+=q
                cost=sum(rules.select_quotes(quotes[n,u],n,q,u)[0]["total"] for (n,u),q in amounts.items())
                if cost<=budget: imported.append((row,cost))
    imported.sort(key=lambda x:(-x[0]["score"],x[1],x[0]["preference_key"]))
    pool.extend(r for r,_ in imported[:5])
    best=None
    cache={}
    for combo in combinations_with_replacement(range(len(pool)),7):
        diversity=len(set(combo))
        if best and diversity < -best[0][0]: continue
        preference=sum(pool[i]["score"] for i in combo)
        if best and diversity == -best[0][0] and preference < -best[0][1]: continue
        amounts=Counter()
        for i in combo:
            for name,q,unit in pool[i]["needs"]:
                amounts[(name,unit)]+=q
        purchases=[]
        total=Decimal(0)
        for (name,unit),qty in sorted(amounts.items()):
            key=(name,unit,qty)
            if qty>999999: break
            if key not in cache:
                cache[key]=rules.select_quotes(quotes[(name,unit)],name,qty,unit)[0]
            quote=cache[key]
            total+=quote['total']
            if total>budget: break
            purchases.append(dict(name=name,quantity=float(qty),unit=unit,offer=quote['offer'],packs=quote['packs'],total=float(quote['total'])))
        else:
            rank=(-diversity,-preference,total,combo)
            if best is None or rank<best[0]:
                best=(rank,purchases)
    if best is None: raise NoFeasiblePlan('目前沒有符合預算、廚具、忌口及完整報價的七餐方案')
    (_,_,total,combo),purchases=best
    remaining=Counter(combo)
    days=[]
    while remaining:
        for i in sorted(remaining,key=lambda i:(-pool[i]["score"],i)):
            r=pool[i]
            days.append(dict(day=len(days)+1,title=r["title"],tool="、".join(r["tools"]),required_kitchenware=r["tools"],
                difficulty=r["difficulty"],minutes=r["minutes"],preference_key=r["preference_key"],
                preference_features=r["preference_features"],ingredients=[dict(name=n,quantity=float(q),unit=u) for n,q,u in r["needs"]],
                steps=[*r["steps"],'食材與調味料須人工核對過敏原，肉品及蛋務必煮熟。']))
            remaining[i]-=1
            if remaining[i]==0: del remaining[i]
    return total,days,purchases


# Simple grain staples only. A rice bowl with its own protein is a composite meal.
GRAIN = re.compile("白米|糙米|胚芽米|蓬萊米|五穀米|米飯|白飯|^米$")
MIXED = re.compile("螞蟻上樹|冬粉|粉絲|米粉|粄條|麵線|河粉|米苔目|米血|粿條|米糕|年糕|飯糰|壽司|蛋包飯|蓋飯|燴飯|炒飯|拌飯|便當|三明治|漢堡|水餃|披薩|飯捲")
PROTEIN = re.compile("排骨|肉|雞|鴨|豬|牛(?!蒡|奶|番茄)|魚|蝦|海鮮|蛋|豆腐|香腸|鮪|蛤|干貝")


def course_role(title, names):
    if MIXED.search(title) or any(n in {"冬粉","粉絲","米粉","麵條","意大利麵","義大利麵"} for n in names):
        return None
    rice = any(GRAIN.search(n) or n in {"米飯", "米", "大米", "在來米", "糯米"} for n in names)
    if rice and title.endswith(("飯", "粥")):
        if PROTEIN.search(title):
            return None
        return "主食"
    if rice or re.search("飯|粥|麵(?!粉)|套餐|蔬菜餐|饅頭|吐司|麵包|甜點|沙拉餐", title):
        return None
    return "菜"


def _amounts(items):
    result = Counter()
    for i in items:
        result[i["name"], i["unit"]] += Decimal(str(i["quantity"]))
    return result


def _dinner(number, dishes):
    return dict(day=number, title="、".join(d["title"] for d in dishes),
                tool="、".join(dict.fromkeys(d["tool"] for d in dishes)),
                ingredients=[i for d in dishes for i in d["ingredients"]],
                steps=[s for d in dishes for s in d["steps"]], courses=dishes,
                fresh=[], main_group=dishes[1]["group"])


def shortest_storage(rules, names):
    hints = (rules.storage_hint(name) for name in dict.fromkeys(names))
    return min((h for h in hints if h), key=lambda h: h["days"], default=None)


def swap_priority(hint, day):
    # Day one is purchase day. Prefer the shortest known window that still fits.
    if not hint:
        return (1, 0)
    days = hint["days"]
    return (0, days) if days >= day - 1 else (2, -days)


ANIMAL = {"雞肉", "豬肉", "牛肉", "魚類", "蝦類"}
ROTATION = ("雞肉", "魚類", "豬肉", "牛肉", "雞肉", "蝦類", "豬肉")


def storage_options(rules, name, allow_freezing):
    hint = rules.storage_hint(name)
    if allow_freezing and hint and not hint["inferred"] and components([(name, 100, "克")])[0] in ANIMAL:
        frozen = rules.frozen_days(name)
        if frozen and frozen > hint["days"]:
            return hint, dict(hint, days=frozen, method="冷凍")
    return hint, hint


def with_storage(rules, day):
    hints, freeze = [], []
    for name in dict.fromkeys(i["name"] for i in day["ingredients"]):
        normal, extended = storage_options(rules, name, day.get("allow_freezing", False))
        if not normal:
            continue
        if normal != extended and normal["days"] < day["day"] - 1:
            freeze.append(extended)
            hints.append(extended)
        else:
            hints.append(normal)
    result = {k: v for k,v in day.items() if k not in ("freeze", "storage_hint")}
    if hints:
        result["storage_hint"] = min(hints, key=lambda h: h["days"])
    if freeze:
        result["freeze"] = freeze
    return result


def order_by_storage(rules, days):
    """Respect all ingredient deadlines even when an AI order moves a dinner."""
    def deadline(day):
        hints = [storage_options(rules, i["name"], day.get("allow_freezing", False))[1]
                 for i in day["ingredients"]]
        return min((h["days"] for h in hints if h), default=float("inf"))

    limits = [deadline(day) for day in days]
    order = sorted(range(len(days)), key=limits.__getitem__)
    if days and days[0].get("courses"):
        staples = [d["courses"][0]["title"] for d in days]
        mains = [d.get("main_group") for d in days]
        best = len(days)+1
        for seq in permutations(order):
            if any(limits[i] < offset for offset, i in enumerate(seq)):
                continue
            if not valid_staples([staples[i] for i in seq]):
                continue
            repeats = sum(mains[i] in PROTEINS and mains[i] == mains[j] for i,j in zip(seq, seq[1:]))
            if repeats < best:
                best, order = repeats, seq
                if not best:
                    break
        if best > len(days):
            raise NoFeasiblePlan("無法兼顧保存天數與主食輪替，請重新排週。")
    return [with_storage(rules, dict(days[i], day=n)) for n,i in enumerate(order, 1)]


def valid_staples(titles):
    return (all(n <= 2 for n in Counter(titles).values())
            and all(a != b for a,b in zip(titles, titles[1:])))


# Match the same vegetable even when it occurs in a soup, staple or meat dish.
# Distinct varieties (such as 大黃瓜 and 小黃瓜) remain separate.
VEGETABLES = re.compile(
    "絲瓜|冬瓜|南瓜|苦瓜|小黃瓜|大黃瓜|黃瓜|胡瓜|櫛瓜|瓠瓜|佛手瓜|地瓜葉|地瓜|山藥|芋頭|"
    "高麗菜|大白菜|小白菜|白菜|青江菜|菠菜|莧菜|空心菜|油菜|青花菜|白花椰菜|花椰菜|"
    "番茄|紅蘿蔔|白蘿蔔|洋蔥|茄子|青椒|甜椒|彩椒|馬鈴薯|芹菜|韭菜|四季豆|敏豆|"
    "蘆筍|茭白筍|玉米筍|竹筍|玉米|綠豆芽|黃豆芽|香菇|杏鮑菇|金針菇|木耳|毛豆")
VEG_ALIASES = {"絲瓜絡": "絲瓜", "番薯": "地瓜", "甘藷": "地瓜", "甘藍菜": "高麗菜",
               "包心菜": "高麗菜", "胡蘿蔔": "紅蘿蔔", "西紅柿": "番茄", "青花椰菜": "青花菜",
               "敏豆": "四季豆", "銀芽": "綠豆芽", "洋芋": "馬鈴薯"}


def vegetable_keys(names):
    result = set()
    for name in names:
        if name.endswith(("醬", "粉", "油", "醋", "精", "高湯")):
            continue
        for alias, canonical in VEG_ALIASES.items():
            name = name.replace(alias, canonical)
        match = VEGETABLES.search(name)
        if match:
            result.add(match.group())
        elif re.search("菜|瓜|筍|菇|豆芽|木耳", name):
            result.add(name)
    return result


def build_menu(rules, rows, people, tools, restrictions, profile, count, offers=None,
         budget=None, original=None, swap=None, course=None, allow_freezing=False):
    quotes = defaultdict(list)
    for o in offers or []:
        if o["availability"] != "out_of_stock" and o["currency"] == "TWD":
            quotes[o["product_name"], o["unit"]].append(o)
    priced = offers is not None
    available = set(quotes) if priced else None
    pools = {"主食": {}, "菜": {}}
    scores, needs, cache = {}, {}, {}
    for (title, tool, items, steps), row in catalog_options(rules, rows, tools, restrictions, available, people):
        role = course_role(title, [n for n, _, _ in items])
        key = rules.catalog_key(row)
        if not role or title in pools[role] or blocked(profile, key, title):
            continue
        scores[title] = profile.score(key, rules.features(row["ingredients"], row.get("cuisine")))
        ingredients = [dict(name=n, quantity=float(q), unit=u) for n,q,u in items]
        needs[title] = _amounts(ingredients)
        pools[role][title] = dict(title=title, role=role, tool=tool, ingredients=ingredients,
            group=components(items)[0], steps=steps, catalog_id=row["id"], preference_key=key,
            rating=profile.stars.get(key), source_url=row["url"], license=row["license"])

    # Plain rice keeps a priced staple available when the catalog has only mixed meals.
    rice_tool = next((t for t in ("電鍋","湯鍋","炒鍋") if t in tools), None)
    if (rice_tool and (not priced or ("白米","克") in quotes)
            and not rules.conflict(["白飯","白米"], restrictions)
            and not blocked(profile, None, "白飯") and "白飯" not in pools["主食"]):
        ingredients = [dict(name="白米", quantity=90*people, unit="克")]
        pools["主食"]["白飯"] = dict(title="白飯", role="主食", tool=rice_tool, group="白米", rating=None,
            ingredients=ingredients, steps=["白米洗淨，加水煮熟後燜約 10 分鐘。"])
        needs["白飯"] = _amounts(ingredients)
        scores["白飯"] = 0
    if not pools["主食"]:
        raise NoFeasiblePlan("目前找不到符合條件的主食，請確認廚具、家庭限制或白米報價。")

    existing = original or []
    fixed = [d for d in existing if d["day"] != swap]
    excluded = {c["title"] for d in existing for c in d["courses"] if c["role"] == "菜"}
    sides = [t for t in pools["菜"] if t not in excluded]
    retained = []
    if course is not None:
        old = existing[swap-1]["courses"]
        retained = old[:course] + old[course+1:]
    required = int(course != 0) if course is not None else count * (1 if swap else 7)
    if len(sides) < required:
        raise NoFeasiblePlan("符合條件的菜色不足，請減少道數或調整廚具與偏好。")
    base = _amounts(i for d in fixed for i in d["ingredients"])
    base.update(_amounts(i for d in retained for i in d["ingredients"]))
    if priced and not set(base) <= set(quotes):
        raise NoFeasiblePlan("原計畫的部分報價已失效，請重新排週。")

    def cost(q):
        return price_needs(rules, q, quotes, cache, True, budget, estimate=True)[0] if priced else 0

    def soup(title):
        return title.endswith(("湯", "羹", "湯品"))

    # Reserve the limited long-keeping recipes for the end of the week first.
    # M3 durations are offsets from Monday, not one-based meal numbers.
    hints = {name: storage_options(rules, name, allow_freezing)
             for amounts in needs.values() for name, _ in amounts}
    def window(amounts, index):
        return min((hints[name][index]["days"] for name, _ in amounts if hints[name][index]),
                   default=float("inf"))
    windows = {t: window(amounts, 1) for t, amounts in needs.items()}
    chilled = {t: window(amounts, 0) for t, amounts in needs.items()}
    # Do not treat an unrecognised cut as a verified freezer candidate.
    unverified = {name for name, (normal, _) in hints.items()
                  if not normal and components([(name, 100, "克")])[0] in ANIMAL}
    uncertain = {t for t, amounts in needs.items() if any(name in unverified for name,_ in amounts)}
    vegetable = re.compile("菜|瓜|筍|菇|豆芽|敏豆|四季豆|番茄|茄子|花椰|蘿蔔|洋蔥|木耳|青椒|甜椒|青江|菠菜")
    veg = {t for t,d in pools["菜"].items() if d["group"] not in PROTEINS
           and vegetable.search(d["group"]) and not soup(t)}
    produce = {t: vegetable_keys(name for name, _ in amounts)
               for t, amounts in needs.items()}
    for dish in retained:
        produce[dish["title"]] = vegetable_keys(i["name"] for i in dish["ingredients"])
    recent = existing[swap-1].get("recent_swaps", []) if swap else []

    def choose(economy, targets, balanced=True, separate=True):
        week = list(existing)
        total = base.copy()
        used = Counter(c["title"] for d in fixed for c in d["courses"])
        groups = Counter(c["group"] for d in fixed for c in d["courses"] if c["role"] == "菜")
        for n in ([swap] if swap else range(7, 0, -1)):
            dishes = list(retained)
            roles = [old[course]["role"]] if course is not None else ["主食"] + ["菜"] * count
            for role in roles:
                pool = pools[role]
                has_soup = any(soup(d["title"]) for d in dishes)
                if role == "主食":
                    staples = [d["courses"][0]["title"] for d in week]
                    if course == 0:
                        options = [t for t in pool if t != old[0]["title"]]
                    elif swap:
                        neighbours = staples[max(0,n-2):n-1] + staples[n:n+1]
                        options = [t for t in pool if t not in neighbours and used[t] < 2]
                    else:
                        options = [t for t in pool if used[t] < 2 and t not in staples[:1]]
                    if not options:
                        raise NoFeasiblePlan("主食選擇不足。新計畫需至少四種主食，每種最多兩次且不能連續。")
                else:
                    options = [t for t in sides if not used[t] and not (has_soup and soup(t))]
                if not options:
                    raise NoFeasiblePlan("菜色不足以搭配每晚最多一道湯，請減少道數。")
                options = [t for t in options if windows[t] >= n - 1]
                if not options:
                    weekday = "一二三四五六日"[n-1]
                    raise NoFeasiblePlan(f"週{weekday}缺少從週一可保存到當天的{role}，請減少道數或調整條件。")
                occupied_veg = set().union(*(produce[d["title"]] for d in dishes))
                options = [t for t in options if not occupied_veg.intersection(produce[t])]
                if not options:
                    raise NoFeasiblePlan("找不到同餐蔬菜不重複的搭配，請減少道數或調整條件。")
                if course == 0:
                    # Evaluate every staple against the retained basket, including plain rice.
                    totals = {t: cost(total + needs[t]) for t in options}
                    affordable = [t for t in options if not priced or totals[t] <= budget]
                    if not affordable:
                        if "白飯" in totals:
                            rice = totals["白飯"]
                            raise NoFeasiblePlan(f"換成白飯後整週需 NT${rice:,.0f}，超出預算 NT${rice-budget:,.0f}。白米依整包計價。")
                        raise BudgetShortfall(min(totals.values()))
                    options = [t for t in affordable if t not in recent] or affordable
                    if "白飯" in options:
                        options = ["白飯"]
                slot = course if course is not None else len(dishes)
                target = targets[n-1] if slot == 1 else None
                previous = week[0]["main_group"] if week and not swap else None

                if n > 3:
                    options = [t for t in options if t not in uncertain] or options
                occupied = {d["group"] for d in dishes}
                def category(t):
                    g = pool[t]["group"]
                    if not slot:
                        return 0
                    if slot == 1:
                        if swap:
                            # All meats and seafood compete equally, including the current family.
                            return 0 if g in ANIMAL else 1 if g in PROTEINS else 2
                        if target:
                            if target == "任選":
                                return int(g not in ANIMAL)
                            if g == target:
                                return 0
                            if g in ANIMAL:
                                return 1 + int(g == previous) + 2*int(groups[g] >= 2)
                            if g in PROTEINS and target == "蝦類":
                                return 2
                            return 4 if g in PROTEINS else 5
                        return int(g not in PROTEINS) if balanced else 0
                    if not balanced:
                        return 0
                    if count == 5 and slot == 2:
                        return int(g not in {"魚類", "蝦類", "豆製品", "雞蛋"})
                    if count == 4 and slot == 3:
                        return int(g not in {"豆製品", "雞蛋"})
                    if slot == count and count >= 3:
                        return 0 if soup(t) else 1 if g not in ANIMAL else 2
                    return 0 if t in veg else 1 if g not in PROTEINS and not soup(t) else 2

                def rank(t):
                    g = pool[t]["group"]
                    penalty = (used[t], g in occupied, -scores[t], 0 if swap else groups[g])
                    before = Counter({k:total[k] for k in needs[t]})
                    price = cost(before + needs[t]) - cost(before) if priced else 0
                    window = min(windows[t], 7)
                    storage = (windows[t] == float("inf"), chilled[t] < n-1, -window if n >= 5 else window)
                    if economy:
                        return (price, storage, penalty, t)
                    return (penalty, storage, price, t)

                if swap and not economy:
                    if priced and course is not None:
                        options = [t for t in options if cost(total + needs[t]) <= budget] or options
                    # Never lock a manual replacement to its original protein family.
                    if slot == 1:
                        options = [t for t in options if pool[t]["group"] in ANIMAL] or options
                    options = [t for t in options if t not in recent] or options
                if not (swap and economy and not balanced):
                    buckets = {t: category(t) for t in options}
                    priority = min(buckets.values())
                    options = [t for t in options if buckets[t] == priority]
                if slot > 1 and separate and (balanced or any(targets)):
                    options = [t for t in options if pool[t]["group"] not in occupied] or options
                title = min(options, key=rank)
                dishes.insert(course if course is not None else len(dishes), pool[title])
                total.update(needs[title])
                used[title] += 1
                if role == "菜":
                    groups[pool[title]["group"]] += 1
            dinner = _dinner(n, dishes)
            dinner["allow_freezing"] = allow_freezing
            if swap:
                replaced = existing[n-1]["courses"] if course is None else [old[course]]
                dinner["recent_swaps"] = (recent + [c["title"] for c in replaced])[-24:]
                week[n-1] = dinner
            else:
                week.insert(0, dinner)
        return cost(total), week, total

    def quality(result):
        price, week, _ = result
        mains = [d["main_group"] for d in week]
        sides = [c for d in week for c in d["courses"][1:]]
        proteins = sum(g in PROTEINS for g in mains)
        variety = len(set(mains) & ANIMAL)
        quota = sum((Counter(mains) & Counter(ROTATION)).values())
        repeats = sum(a == b for a,b in zip(mains, mains[1:]))
        excess = sum(max(0, n-2) for g,n in Counter(mains).items() if g in ANIMAL)
        rotation = (proteins + 2*variety + 2*quota - repeats - 2*excess) / 31
        pairings = sum(any(c["title"] in veg for c in d["courses"][2:]) for d in week)
        diversity = (len({c["group"] for c in sides}) / len(sides) + (pairings/7 if count > 1 else 1))/2
        cold = sum(chilled[c["title"]] < d["day"]-1 for d in week for c in d["courses"])
        taste = sum(min(1, max(0, scores[c["title"]]/4)) for c in sides) / len(sides)
        saving = 1 - float(price/budget) if priced else 0
        return 35*rotation + 25*diversity + 20*(1-cold/7) + 10*taste + 10*saving

    free = (None,)*7
    attempts = [(False, ROTATION, True)]
    if not swap:
        attempts.extend((False, ROTATION[k:]+ROTATION[:k], True) for k in (2, 4))
    if priced:
        attempts.append((True, ROTATION, True))
        if not swap:
            attempts.extend((True, ROTATION[k:]+ROTATION[:k], False, False) for k in (0, 2, 4))
            attempts.extend((True, ROTATION[k:]+ROTATION[:k], False) for k in (0, 2, 4))
            attempts.append((True, ("任選",)*7, False))
            attempts.append((True, free, True))
            attempts.extend((True, pattern, False) for pattern in (
                ("雞肉", "豬肉", None, "魚類", "雞肉", None, "豬肉"),
                ("雞肉", None, "豬肉", None, "牛肉", None, None),
                ("雞肉", None, None, "豬肉", None, None, None),
                ("雞肉", None, None, None, None, None, None)))
        attempts.append((True, free, False))

    def upgrade(result):
        # Reuse paid packs. Spread the remaining budget over low-cost protein
        # substitutions, recalculating the complete basket after each change.
        price, week, total = result
        week = list(week)
        taken = {c["title"] for day in week for c in day["courses"]}
        counts = Counter(d["main_group"] for d in week)
        for index in (0, 3, 6, 2, 5, 1, 4):
            day = week[index]
            current = day["main_group"]
            if current in ANIMAL and counts[current] <= 2:
                continue
            dishes = list(day["courses"])
            rest = total - needs[dishes[1]["title"]]
            has_soup = any(soup(c["title"]) for c in dishes[2:])
            adjacent = {week[j]["main_group"] for j in (index-1, index+1) if 0 <= j < 7}
            other_veg = set().union(*(produce[c["title"]] for c in dishes[:1]+dishes[2:]))
            choices = []
            for t in sides:
                g = pools["菜"][t]["group"]
                if (other_veg & produce[t] or g not in ANIMAL or counts[g] >= 2 or t in taken or windows[t] < index
                        or (index >= 3 and t in uncertain) or (has_soup and soup(t))):
                    continue
                amount = cost(rest + needs[t])
                if amount <= budget:
                    choices.append((g in adjacent, counts[g], amount, -scores[t], t))
            if not choices:
                continue
            _, _, price, _, title = min(choices)
            total = rest + needs[title]
            taken.add(title)
            dishes[1] = pools["菜"][title]
            counts[current] -= 1
            counts[dishes[1]["group"]] += 1
            week[index] = dict(_dinner(index+1, dishes), allow_freezing=allow_freezing)
        return price, week, total

    def vary_sides(result):
        # Preserve a vegetable slot even when the initial basket prioritised cost.
        price, week, total = result
        taken = {c["title"] for day in week for c in day["courses"]}
        for day in week:
            dishes = day["courses"]
            for slot, dish in enumerate(dishes):
                title = dish["title"]
                veg_slot = slot == (3 if count == 5 else 2)
                if veg_slot and title not in veg and not soup(title):
                    others = dishes[:slot] + dishes[slot+1:]
                    occupied = set().union(*(produce[d["title"]] for d in others))
                    rest = total - needs[title]
                    choices = []
                    for t in sides:
                        if t not in veg or t in taken or occupied & produce[t] or windows[t] < day["day"]-1:
                            continue
                        amount = cost(rest + needs[t])
                        if not priced or amount <= budget:
                            choices.append((-scores[t], amount, t))
                    if choices:
                        _, price, replacement = min(choices)
                        total = rest + needs[replacement]
                        taken.add(replacement)
                        dishes = list(dishes)
                        dishes[slot] = pools["菜"][replacement]
                        title = replacement

            # Keep a soup in the final slot when both side dishes are present.
            if 3 <= count <= 4 and soup(dishes[2]["title"]) and dishes[-1]["title"] in veg:
                dishes = list(dishes)
                dishes[2], dishes[-1] = dishes[-1], dishes[2]
            week[day["day"]-1] = dict(_dinner(day["day"], dishes), allow_freezing=allow_freezing)
        return price, week, total

    best = minimum = failure = None
    for attempt in attempts:
        try:
            candidate = choose(*attempt)
        except NoFeasiblePlan as exc:
            failure = exc
            continue
        if priced and candidate[0] > budget:
            minimum = candidate[0] if minimum is None else min(minimum, candidate[0])
            continue
        if swap:
            best = candidate
            break
        if best is None or quality(candidate) > quality(best):
            best = candidate
    if best is None:
        if minimum is not None:
            raise BudgetShortfall(minimum)
        raise failure
    if priced and not swap:
        improved = upgrade(best)
        if quality(improved) > quality(best):
            best = improved
    if not swap and count >= 2:
        best = vary_sides(best)
    _, days, total = best
    if swap:
        days[swap-1] = with_storage(rules, days[swap-1])
    if not priced:
        return 0, days, []
    price, purchases = price_needs(rules, total, quotes, cache, True, budget)
    return int(price), days, purchases
