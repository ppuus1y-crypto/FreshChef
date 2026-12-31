"""W2 drafts are signed snapshots. Only confirmation writes a plan."""
from typing import Literal
from datetime import date, timedelta
from decimal import Decimal
import hashlib
import hmac
import json
import time
import os
from ..application.catalog import load_catalog
from ..domain.meal_plan import MealPlan, PlanChanged
from ..infrastructure.repository import SqlMealPlanRepository
from ..application.preferences import weekly_profile, blocked
from ...pricing.api import live_prices, refreshing

from fastapi import APIRouter
from pydantic import Field, field_validator

from ...kernel.envelope import ok
from ...kernel.deps import Member
from ...kernel.schemas import StrictBody
from ...integrations.llm.client import get_llm_client, LLMError
from ..application.planner import build_menu, build_plan, order_by_storage, saved_day_conflicts, BudgetShortfall, NoFeasiblePlan, valid_staples
from .schemas import MealPlanInput
from ...pricing.api import get_offers
from ...household import api as household
from ...household.api import restrictions_for
from ...kernel.errors import fail
from ...kernel.security import key
from ...identity.api import authorized

router = APIRouter()
GROUPS = {
    "蔬菜": {"菠菜", "小白菜", "絲瓜", "地瓜葉", "茄子", "白花椰菜", "青江菜", "芹菜", "青椒", "甜椒", "玉米筍", "黑木耳", "金針菇", "小黃瓜", "白蘿蔔", "香菇", "杏鮑菇", "洋蔥", "青花菜", "牛番茄", "高麗菜", "紅蘿蔔"},
    "蛋白質": {"豬肉絲", "豬絞肉", "雞胸肉", "板豆腐", "雞蛋", "雞腿肉", "豆腐", "豬肉"},
    "主食": {"地瓜", "白米", "白飯"},
}


class Draft(MealPlanInput):
    dish_count: int | None = Field(default=None, ge=1, le=5, strict=True)
    week_start: str
    allow_freezing: bool = False
    exclude: bool = False
    preferences: bool = False

    @field_validator("week_start")
    @classmethod
    def monday(cls, value):
        start = date.fromisoformat(value)
        if start.weekday() or start > date.max - timedelta(days=6):
            raise ValueError("請選擇週一")
        return start.isoformat()


class UnpricedDraft(StrictBody):
    estimate: Literal[False]
    people: int = Field(ge=1, le=12, strict=True)
    dish_count: int = Field(ge=1, le=5, strict=True)
    week_start: str
    allow_freezing: bool = False
    exclude: bool = False
    preferences: bool = False

    @field_validator("week_start")
    @classmethod
    def monday(cls, value):
        return Draft.monday(value)


class Confirmation(StrictBody):
    snapshot: str = Field(max_length=500000)
    signature: str = Field(pattern="^[0-9a-f]{64}$")


def signature(snapshot):
    return hmac.new(key().encode(), b"m6-draft:"+snapshot.encode(), hashlib.sha256).hexdigest()


def weekly_restrictions(session, uid, exclude_dislikes):
    return [r for r in restrictions_for(session, uid)
            if exclude_dislikes or r["kind"] in {"allergen", "avoid"}]


def arrange(days, urgent, preferences, client, *, preserve_order=False):
    original = list(days)
    mode = "規則排程"
    if client:
        try:
            result = client.chat_json(
                '安排七晚晚餐，依偏好搭配不同料理。只回傳 JSON {"order":[0,1,2,3,4,5,6]}，每個索引一次。',
                {"meals": [d["title"] for d in days], "preferences": preferences})
            order = result.get("order") if isinstance(result, dict) else None
            if (isinstance(order, list) and all(type(i) is int for i in order)
                    and sorted(order) == list(range(7))):
                days = [days[i] for i in order]
                mode = "AI 排程"
        except LLMError:
            pass
    remaining = list(days)
    result = []
    pending = list(urgent)
    while remaining:
        def rank(meal):
            names = {item["name"] for item in meal["ingredients"]}
            repeat = bool(result and meal.get("main_group") and
                          meal["main_group"] == result[-1].get("main_group"))
            return tuple(name not in names for name in pending), repeat
        day = remaining[0] if preserve_order else min(remaining, key=rank)
        remaining.remove(day)
        names = {item["name"] for item in day["ingredients"]}
        day["fresh"] = [name for name in pending if name in names]
        pending = [name for name in pending if name not in names]
        day["missing_groups"] = [k for k, group in GROUPS.items() if not names & group]
        day["day"] = len(result)+1
        result.append(day)
    if (not preserve_order and result and result[0].get("courses")
            and not valid_staples([d["courses"][0]["title"] for d in result])):
        return arrange(original, urgent, None, None, preserve_order=True)
    return result, mode


def price_inputs(session):
    if os.getenv("M6_MARKET_CACHE"):
        offers = live_prices()
        if not offers:
            fail(503, "PRICE_PENDING", "正在更新賣場價格，暫無可用報價，請稍後再試。")
        return offers, load_catalog(session, offers)
    offers = get_offers(session)
    return offers, load_catalog(session, offers, os.getenv("M6_LOCAL_DEMO") == "1")


@router.post("/meal-plans/draft",operation_id="post_meal_plans_draft")
def draft(data: Draft | UnpricedDraft, claims: Member):
    start = date.fromisoformat(data.week_start)
    with authorized(claims) as (s, user, _):
        uid = user.id
        tools = household.owned_tool_names(s, uid)
        restrictions = weekly_restrictions(s, uid, data.exclude)
        preferences = weekly_profile(s, uid, data.preferences)
        if isinstance(data, UnpricedDraft):
            try:
                _, days, _ = build_menu(load_catalog(s, []), data.people, tools, restrictions,
                                         preferences, data.dish_count, allow_freezing=data.allow_freezing)
            except NoFeasiblePlan as error:
                fail(422, "NO_FEASIBLE_PLAN", str(error))
            plan = dict(user_id=uid, week_start=data.week_start, people=data.people, scope="dinner",
                        budget=None, estimated_total=None, days=order_by_storage(days), purchases=[])
            return preview(plan, "不估價", data.exclude, bool(data.preferences and preferences.stars), data.preferences)
        offers, catalog = price_inputs(s)
    urgent = []
    args = data.budget, data.people, tools, restrictions, offers
    try:
        if data.dish_count:
            total, days, purchases = build_menu(catalog, data.people, tools, restrictions,
                                          preferences, data.dish_count, offers, data.budget, allow_freezing=data.allow_freezing)
        else:
            total, days, purchases = build_plan(*args, catalog=catalog, week=start, profile=preferences)
    except BudgetShortfall as error:
        if data.dish_count:
            fail(422, "LOW_BUDGET", f"{error}。可減少每晚道數或提高預算。")
        if error.affordable is not None:
            fail(422, "LOW_BUDGET", f"{error}。目前預算可安排 {error.affordable} 天。")
        for count in range(6, 0, -1):
            try:
                build_plan(*args, count=count, catalog=catalog, urgent=urgent, week=start, profile=preferences)
                break
            except NoFeasiblePlan:
                continue
        else:
            count = 0
        fail(422, "LOW_BUDGET", f"{error}。目前預算可安排 {count} 天。")
    except NoFeasiblePlan as error:
        if os.getenv("M6_MARKET_CACHE") and refreshing():
            fail(422, "NO_FEASIBLE_PLAN", f"{error} 背景正在更新報價，請稍後再試或調整條件。")
        fail(422, "NO_FEASIBLE_PLAN", str(error))
    # Send only selected dish names in preference order, never the member rating history.
    preferred = None
    if data.preferences and preferences.stars:
        def score(day):
            if "courses" in day:
                return sum((c.get("rating") or 0) for c in day["courses"])
            return preferences.score(day["preference_key"], day["preference_features"])
        preferred = [d["title"] for d in sorted(days, key=score, reverse=True) if score(d) > 0]
    days, mode = arrange(days, urgent, preferred, get_llm_client())
    days = order_by_storage(days)
    plan = dict(user_id=uid, week_start=data.week_start, people=data.people,
                budget=float(data.budget), estimated_total=int(total), scope="dinner",
                days=days, purchases=purchases)
    return preview(plan, mode, data.exclude, bool(data.preferences and preferences.stars), data.preferences)


def preview(plan, mode, exclude, available, enabled):
    snapshot = json.dumps({"expires": int(time.time())+1800, "plan": plan, "mode": mode,
                           "exclude": exclude, "available": available, "enabled": enabled}, ensure_ascii=False)
    return ok(dict(plan=plan, mode=mode, preference_available=available,
                   snapshot=snapshot, signature=signature(snapshot)))


def verified(data, uid):
    if not hmac.compare_digest(signature(data.snapshot), data.signature):
        fail(400, "INVALID_DRAFT", "草稿無效，請重新排週")
    payload = json.loads(data.snapshot)
    if payload["plan"]["user_id"] != uid or payload["expires"] <= time.time():
        fail(400, "INVALID_DRAFT", "草稿已失效，請重新排週")
    return payload


class Swap(Confirmation):
    course: int | None = Field(default=None, ge=0, le=5, strict=True)
    day: int = Field(ge=1, le=7)


@router.post("/meal-plans/swap",operation_id="post_meal_plans_swap")
def swap(data: Swap, claims: Member):
    with authorized(claims) as (s, user, _):
        payload = verified(data, user.id)
        plan = payload["plan"]
        enabled = payload.get("enabled", payload["available"])
        profile = weekly_profile(s, user.id, enabled)
        tools = household.owned_tool_names(s, user.id)
        restrictions = weekly_restrictions(s, user.id, payload["exclude"])
        priced = plan["budget"] is not None
        offers, catalog = price_inputs(s) if priced else (None, load_catalog(s, []))
    days = plan["days"]
    old = days[data.day-1]
    if data.course is not None and data.course >= len(old.get("courses", [])):
        fail(422, "NO_SWAP", "找不到要替換的料理。")
    if "courses" in old:
        try:
            total, days, purchases = build_menu(catalog, plan["people"], tools, restrictions,
                profile, len(old["courses"])-1, offers, Decimal(str(plan["budget"])) if priced else None, days, data.day, data.course,
                allow_freezing=old.get("allow_freezing", False))
        except NoFeasiblePlan as error:
            fail(422, "NO_SWAP", f"換菜失敗，保留原草稿。{error}")
        plan.update(days=days, estimated_total=total if priced else None, purchases=purchases)
        return preview(plan, payload["mode"], payload["exclude"], bool(enabled and profile.stars), enabled)
    previous = old.get("replaced", [])
    fixed = [d["title"] for d in days if d["day"] != data.day]
    try:
        total, choices, purchases = build_plan(
            Decimal(str(plan["budget"])), plan["people"], tools, restrictions, offers,
            catalog=catalog, swap_day=data.day, profile=profile, previous=previous, fixed=fixed, skip=old["title"], urgent=[])
    except NoFeasiblePlan as error:
        fail(422, "NO_SWAP", f"換菜失敗，保留原草稿。{error}")
    replacement = order_by_storage(arrange(choices, [], None, None)[0])[0]
    replacement["day"] = data.day
    replacement["replaced"] = [name for name in previous if name != old["title"]][-15:] + [old["title"]]
    days[data.day-1] = replacement
    plan.update(estimated_total=int(total), purchases=purchases)
    return preview(plan, payload["mode"], payload["exclude"], bool(enabled and profile.stars), enabled)


@router.post("/meal-plans/confirm", status_code=201, operation_id="post_meal_plans_confirm")
def confirm(data: Confirmation, claims: Member):
    with authorized(claims) as (s, user, _):
        payload = verified(data, user.id)
        plans = SqlMealPlanRepository(s)
        # authorized holds the user row lock through commit, including retries.
        existing = plans.find_id_by_signature(user.id, data.signature)
        if existing is not None:
            return ok({"id": existing})
        profile = weekly_profile(s, user.id, False)
        restrictions = weekly_restrictions(s, user.id, payload["exclude"])
        plan = payload["plan"]
        week = MealPlan(owner_id=user.id, budget=plan["budget"], people=plan["people"], estimated_total=plan["estimated_total"],
                        days=plan["days"], purchases=plan["purchases"], week_start=date.fromisoformat(plan["week_start"]), scope=plan["scope"],
                        draft_signature=data.signature)
        try:
            week.ensure_still_allowed(lambda day: all(
                not blocked(profile, item.get("preference_key"), item["title"])
                and not saved_day_conflicts(item, restrictions)
                for item in day.get("courses", [day])))
        except PlanChanged as exc:
            fail(exc.status, exc.code, exc.message)
        plans.add(week)
        return ok({"id": week.id})


@router.get("/meal-plans/week/{start}",operation_id="get_meal_plans_week_start")
def by_week(start: date, claims: Member):
    with authorized(claims) as (s, user, _):
        return ok({"id": SqlMealPlanRepository(s).latest_id_for_week(user.id, start)})

@router.get("/meal-plans",operation_id="get_meal_plans")
def history(claims: Member):
    with authorized(claims) as (s, user, _):
        return ok(SqlMealPlanRepository(s).recent(user.id))
