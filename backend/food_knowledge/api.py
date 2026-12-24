"""Public surface of the food_knowledge context.

Other contexts import from here (never from food_knowledge.domain.* or .infrastructure.*), so the
vocabulary and safety rules can be reorganised inside the context without touching callers.
"""
from .domain.allergens import allergen_tags, extra as allergen_extras  # noqa: F401
from .domain.diets import KEYS as DIET_KEYS  # noqa: F401
from .domain.food_names import FOOD_CLASSES, food_names, normalize_food_name  # noqa: F401
from .domain.matching import mentions, plain_food, processed_of  # noqa: F401
from .domain.reference_lists import ALLERGEN_CATEGORIES, KITCHENWARE, OFFICIAL_CATEGORIES  # noqa: F401
from .domain.storage_rules import storage_rule  # noqa: F401
from .domain.synonyms import canonical, group, norm, same_food, substitute  # noqa: F401
