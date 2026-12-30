"""Storage-specific ingredient name normalization for M3 inventory batches.

This curated alias list contains only unambiguous naming variants. It is kept
separate from the broader M4 synonym equivalence table, which also groups
ingredient varieties, cuts, and products for recipe and allergy matching.
"""
import unicodedata


INVENTORY_NAME_ALIASES = {
    "番薯": "地瓜",
    "蕃薯": "地瓜",
    "甘薯": "地瓜",
    "胡蘿蔔": "紅蘿蔔",
    "洋芋": "馬鈴薯",
    "蕃茄": "番茄",
    "蛤蠣": "蛤蜊",
    "豆乾": "豆干",
    "甘藍": "高麗菜",
    "捲心菜": "高麗菜",
    "包心菜": "高麗菜",
}


def normalize_inventory_name(name: str) -> str:
    """Normalize spelling and whitespace without changing food identity."""
    return unicodedata.normalize("NFKC", name or "").strip().casefold()


def canonical_inventory_name(name: str) -> str:
    """Return the M3 display/storage name for an unambiguous alias or input.

    Other names keep their NFKC-normalized, trimmed, case-folded input form.
    In particular, this function does not collapse varieties, cuts, or other
    semantically broader M4 synonym groups.
    """
    normalized = normalize_inventory_name(name)
    return INVENTORY_NAME_ALIASES.get(normalized, normalized)
