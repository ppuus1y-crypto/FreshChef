"""Read-only shared recipes. Supplemental packs are local M6 demo fixtures only."""
from decimal import Decimal, ROUND_UP
from ...recipes import api as recipes
from ..domain.measures import PACKS, PORTIONS, ESTIMATES, canonical, measure  # noqa: F401  (re-exported for callers)
from ...recipes.api import conflict, CHECK_AMOUNT_TAG
from ...food_knowledge.api import ALLERGEN_CATEGORIES

# (unit, package quantity, demo TWD). Never inserted into price_comparisons.
def load_catalog(session, offers, demo=False):
    if demo:
        present = {(o["product_name"], o["unit"]) for o in offers}
        offers.extend(dict(store="M6 模擬估價", product_name=name, unit=unit,
                           price=price, package_quantity=size, currency="TWD",
                           source_type="demo", availability="unknown", source_url=None, observed_at=None)
                      for name, (unit,size,price) in PACKS.items() if (name,unit) not in present)
    return [dict(source=r.source, external_id=r.external_id, cuisine=r.cuisine_tag,
                 difficulty=r.difficulty, minutes=r.minutes, title=r.title.strip(), tools=r.required_kitchenware, ingredients=r.ingredients,
                 steps=r.steps, tags=r.tags, servings=r.servings, url=r.source_url,
                 license=r.source_license, demo=demo, id=r.id)
            for r in recipes.catalog_entries(session)]


def catalog_options(rows, tools, restrictions, quotes, people):
    for row in rows:
        if CHECK_AMOUNT_TAG in row["tags"]:
            continue
        if not set(row["tools"]) <= tools or not row["servings"] or not row["steps"]:
            continue
        if any(t in row["title"] for t in ("蛋糕","布丁","餅乾","飲料","甜湯","冰淇淋","雞蛋糕")):
            continue
        needs = []
        estimated = False
        for item in row["ingredients"]:
            name, unit = item["name"], item["unit"]
            if name in ("水","冷開水","開水"):
                continue
            name,q,unit,converted = measure(item, quotes)
            estimated |= converted
            if (name,unit) not in quotes or q <= 0:
                break
            qty = (q * people / row["servings"]).quantize(Decimal(".001"), rounding=ROUND_UP)
            needs.append((name,qty,unit))
        else:
            texts = [row["title"], *[i["name"] for i in row["ingredients"]], *row["steps"], *row["tags"], *[n for n,_,_ in needs]]
            allergens = [t.split(":",1)[1] for t in row["tags"] if t.startswith("過敏原:")]
            allergens += [v for a in allergens for v in ALLERGEN_CATEGORIES.get(a, ())]
            if needs and not conflict(texts, restrictions) and not conflict(allergens, restrictions, {"allergen"}):
                yield (row["title"], "、".join(row["tools"]) or "免開火", needs, row["steps"]), dict(row, estimated=estimated)
