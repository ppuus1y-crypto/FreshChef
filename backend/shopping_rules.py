"""採買規則（相容層）：報價相關規則已搬到 backend.pricing.domain.quotes，這裡保留舊名稱供舊呼叫端使用。"""
from decimal import Decimal
from .pricing.domain.quotes import STORES, FIELDS, filter_values, select_quotes  # noqa: F401  (re-exported)


def confirmed_quantities(items):
    """同批同名同單位取最大需求值，不將勾選當作入庫或扣庫存。"""
    result={}
    for item in items:
        key=(item.name,item.unit)
        result[key]=max(result.get(key,Decimal(0)),item.quantity)
    return result
