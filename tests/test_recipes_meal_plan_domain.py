"""Aggregates of recipes and meal_planning, exercised against in-memory repositories (no database)."""
from datetime import date, timedelta

import pytest

from backend.meal_planning.domain.meal_plan import MealPlan, PlanChanged
from backend.recipes.domain.cooking import (CookingRecord, NotCompletable, RequestReused, ensure_recipe_is_safe,
                                            ensure_stock_usable)
from backend.recipes.domain.rating import RecipeRating, StarsOutOfRange, rate


class MemoryRatings:
    def __init__(self):
        self.rows, self.saved = {}, 0

    def get(self, owner_id, key):
        return self.rows.get((owner_id, key))

    def add(self, rating):
        self.rows[(rating.owner_id, rating.preference_key)] = rating

    def save(self, rating):
        self.saved += 1


def test_first_rating_creates_and_rerating_keeps_the_first_snapshot():
    repo = MemoryRatings()
    first = rate(repo, 7, "k", 11, 5, ["cuisine:台式"])
    again = rate(repo, 7, "k", 99, 2, [])
    assert again is first and (first.stars, first.recipe_id, first.changed) == (2, 11, True)
    assert repo.saved == 1


def test_stars_outside_one_to_five_are_rejected():
    with pytest.raises(StarsOutOfRange):
        RecipeRating(7, "k", 1, 6)
    with pytest.raises(StarsOutOfRange):
        rate(MemoryRatings(), 7, "k", 1, 0, [])


def test_cooking_record_replays_the_same_request_and_rejects_a_changed_one():
    record = CookingRecord(7, 1, "req", "hash-a")
    record.finish({"cooking_id": 3})
    assert record.replay("hash-a") == {"cooking_id": 3}
    with pytest.raises(RequestReused) as caught:
        record.replay("hash-b")
    assert (caught.value.status, caught.value.code) == (409, "CONFLICT")


class Food:
    def __init__(self, status="remaining", expiry=None):
        self.stock_status, self.expiry_date = status, expiry


TODAY = date(2026, 12, 25)


def test_stock_must_be_in_the_recipe_remaining_and_unexpired():
    ensure_stock_usable(Food(expiry=TODAY), TODAY, True, False)
    for food, in_recipe in ((Food(expiry=TODAY), False), (Food("depleted", TODAY), True), (Food(expiry=None), True),
                            (Food(expiry=TODAY - timedelta(days=1)), True)):
        with pytest.raises(NotCompletable):
            ensure_stock_usable(food, TODAY, in_recipe, False)


def test_allergen_conflicts_block_cooking():
    with pytest.raises(NotCompletable):
        ensure_stock_usable(Food(expiry=TODAY), TODAY, True, True)
    with pytest.raises(NotCompletable):
        ensure_recipe_is_safe(True)
    ensure_recipe_is_safe(False)


def test_a_draft_is_rejected_when_a_day_is_no_longer_allowed():
    plan = MealPlan(7, 3000, 2, 2500, [{"day": 1, "title": "a"}, {"day": 2, "title": "b"}], [])
    plan.ensure_still_allowed(lambda day: True)
    with pytest.raises(PlanChanged) as caught:
        plan.ensure_still_allowed(lambda day: day["title"] != "b")
    assert (caught.value.status, caught.value.code) == (422, "PLAN_CHANGED")
