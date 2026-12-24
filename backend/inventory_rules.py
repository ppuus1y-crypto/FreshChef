"""Compat module: expiry rules moved to backend.inventory.domain.expiry (pure, advisor-based) and storage
rules to backend.food_knowledge. The historical function signatures are kept here for older callers."""
from .food_knowledge.domain.food_names import normalize_food_name  # noqa: F401  (re-exported)
from .food_knowledge.domain.storage_rules import storage_rule  # noqa: F401  (re-exported)
from .inventory.domain.expiry import expiry_status, parse_shelf_life  # noqa: F401  (re-exported)
from .inventory.domain.expiry import estimate_expiry as _estimate
from .inventory.infrastructure.food_knowledge_adapter import FoodKnowledgeAdapter
from .kernel.clock import today_tw  # noqa: F401  (re-exported)


def estimate_expiry(name, storage, purchase_date, opened_date=None, shelf_life=None):
    """Return an M3 suggestion; expiry is purchase/open date plus duration."""
    return _estimate(FoodKnowledgeAdapter(), name, storage, purchase_date, opened_date, shelf_life)
