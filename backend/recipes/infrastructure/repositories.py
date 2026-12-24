"""SQLAlchemy adapters for the recipes domain ports."""
from sqlalchemy import func, select

from ..domain.cooking import CookingRecord
from ..domain.rating import RecipeRating
from .models import CookingHistory, RecipeRating as RatingRow


class SqlRatingRepository:
    def __init__(self, session):
        self.session = session

    def get(self, owner_id, preference_key):
        row = self.session.get(RatingRow, (owner_id, preference_key))
        return None if row is None else RecipeRating(owner_id, preference_key, row.recipe_id, row.stars, row.features)

    def add(self, rating):
        self.session.add(RatingRow(user_id=rating.owner_id, preference_key=rating.preference_key,
                                   recipe_id=rating.recipe_id, stars=rating.stars, features=rating.features))
        self.session.flush()

    def save(self, rating):
        row = self.session.get(RatingRow, (rating.owner_id, rating.preference_key))
        row.stars = rating.stars
        row.updated_at = func.now()
        self.session.flush()
        rating.changed = False

    def rows(self, owner_id):
        return self.session.execute(select(RatingRow.preference_key, RatingRow.stars, RatingRow.features)
                                    .where(RatingRow.user_id == owner_id))


class SqlCookingRepository:
    def __init__(self, session):
        self.session = session

    @staticmethod
    def _record(row):
        return CookingRecord(row.user_id, row.recipe_id, row.request_id, row.request_hash, row.result_json, row.id)

    def find(self, owner_id, request_id, *, lock=False):
        query = select(CookingHistory).where(CookingHistory.user_id == owner_id, CookingHistory.request_id == request_id)
        row = self.session.scalar(query.with_for_update() if lock else query)
        return None if row is None else self._record(row)

    def add(self, record):
        row = CookingHistory(user_id=record.owner_id, recipe_id=record.recipe_id, request_id=record.request_id,
                             request_hash=record.request_hash, result_json=record.result or {})
        self.session.add(row)
        self.session.flush()
        record.id = row.id
        return record

    def save(self, record):
        self.session.get(CookingHistory, record.id).result_json = record.result
