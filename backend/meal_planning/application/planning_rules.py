"""The real PlanningRules: the recipes, pricing and food_knowledge behaviour the planner needs, via their apis."""
from ...food_knowledge import api as food
from ...pricing import api as pricing
from ...recipes import api as recipes


class DefaultPlanningRules:
    allergen_categories = food.ALLERGEN_CATEGORIES
    check_amount_tag = recipes.CHECK_AMOUNT_TAG

    def storage_hint(self, name):
        # Generic recipe names do not always have an exact M3 entry.
        alternatives = {"雞肉": ("雞胸肉", "雞腿"), "雞腿肉": ("雞腿",),
                        "雞肉絲": ("雞胸肉", "雞腿"), "豆腐": ("板豆腐", "嫩豆腐")}
        rule = food.storage_rule(name)
        inferred = rule is None
        if inferred:
            choices = (food.storage_rule(n) for n in alternatives.get(name, ()))
            rule = min((r for r in choices if r and r["days"]), key=lambda r: r["days"], default=None)
        if rule and rule["days"]:
            return dict(name=name, days=rule["days"], method=food.STORAGE_LABELS[rule["storage"]],
                        inferred=inferred)
        return None

    def frozen_days(self, name):
        entry = food.storage_food_for(name)
        if not entry or entry["default_storage"] != "refrigerated":
            return None
        days = entry["storage"]["frozen"]["days"]
        return days if type(days) is int else None

    def conflict(self, texts, restrictions, kinds=None):
        return recipes.conflict(texts, restrictions) if kinds is None else recipes.conflict(texts, restrictions, kinds)

    def catalog_key(self, row):
        return recipes.catalog_key(row)

    def legacy_key(self, title):
        return recipes.legacy_key(title)

    def features(self, ingredients, cuisine=None):
        return recipes.features(ingredients, cuisine)

    def select_quotes(self, offers, name, quantity, unit):
        return pricing.select_quotes(offers, name, quantity, unit)

    def new_profile(self):
        return recipes.PreferenceProfile()


RULES = DefaultPlanningRules()
