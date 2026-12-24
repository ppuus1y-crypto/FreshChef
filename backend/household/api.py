"""Public surface of the household context for other contexts."""
from sqlalchemy import select
from ..kernel.security import invalid
from .models import FamilySettings, FamilyMember, MemberFoodRestriction


def create_default_settings(session, user_id):
    """Give a newly registered member an empty family-settings row (same insert registration always did)."""
    session.add(FamilySettings(user_id=user_id))


def restrictions_for(s,uid,member_ids=None):
    existing=set(s.scalars(select(FamilyMember.id).where(FamilyMember.user_id==uid)))
    if member_ids and not set(member_ids)<=existing: invalid("成員不存在或不可存取")
    q=select(MemberFoodRestriction).join(FamilyMember,FamilyMember.id==MemberFoodRestriction.member_id).where(FamilyMember.user_id==uid)
    if member_ids: q=q.where(MemberFoodRestriction.member_id.in_(member_ids))
    return [{"kind":r.kind,"name":r.name} for r in s.scalars(q.order_by(MemberFoodRestriction.id))]
