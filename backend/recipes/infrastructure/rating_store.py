"""會員評價持久化。呼叫者必須在 authorized() 的交易與會員鎖內。"""
from ..domain.rating import rate
from .repositories import SqlRatingRepository
from ..domain.taste import PreferenceProfile, snapshot_key, features


def profile_for(s, uid):
    return PreferenceProfile(SqlRatingRepository(s).rows(uid))


def key_for(row):
    return row.preference_key or snapshot_key(row.id)


def rating_for(s, uid, key):
    return SqlRatingRepository(s).get(uid, key)


def save_rating(s, row, stars, ingredients):
    key = key_for(row)
    if row.preference_key is None:
        row.preference_key = key
    if row.preference_features is None:
        row.preference_features = features(ingredients)
    rating = rate(SqlRatingRepository(s), row.user_id, key, row.id, stars, row.preference_features)
    return {"preference_key": key, "rating": stars, "recipe_id": rating.recipe_id}
