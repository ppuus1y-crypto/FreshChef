"""Public surface of the household context for other contexts."""
from .models import FamilySettings


def create_default_settings(session, user_id):
    """Give a newly registered member an empty family-settings row (same insert registration always did)."""
    session.add(FamilySettings(user_id=user_id))
