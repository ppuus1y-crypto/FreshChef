"""Public surface of the recipes context for other contexts (shopping, meal planning)."""
from sqlalchemy import select
from ..food_knowledge.api import canonical
from .infrastructure.models import Recipe, RecipeCatalog, RecipeIngredient, RecipeRating
from .application.candidates import catalog_rows, owned_recipe, save_recipe, snapshot  # noqa: F401


def missing_ingredients(session, owner_id, recipe_id):
    """{(canonical name, unit)} the member still lacks for one of their saved recipes; None when it is not theirs."""
    recipe = session.scalar(select(Recipe.id).where(Recipe.id == recipe_id, Recipe.user_id == owner_id).with_for_update())
    if recipe is None:
        return None
    return {(canonical(name), unit) for name, unit in session.execute(
        select(RecipeIngredient.name, RecipeIngredient.unit).where(
            RecipeIngredient.user_id == owner_id, RecipeIngredient.recipe_id == recipe,
            RecipeIngredient.available.is_(False)))}


def catalog_entries(session):
    """Every shared catalog recipe (ORM rows), by id."""
    return list(session.scalars(select(RecipeCatalog).order_by(RecipeCatalog.id)))


def catalog_entry(session, catalog_id):
    """One shared catalog recipe by id, or None."""
    return session.get(RecipeCatalog, catalog_id)


def rating_rows(session, owner_id):
    """[(preference_key, stars, features, recipe title)] for every recipe the member rated."""
    return session.execute(select(RecipeRating.preference_key, RecipeRating.stars, RecipeRating.features, Recipe.title)
                           .join(Recipe, Recipe.id == RecipeRating.recipe_id)
                           .where(RecipeRating.user_id == owner_id, Recipe.user_id == owner_id)).all()

# --- re-exports used by meal planning (generated from its actual imports) ---
from .domain.taste import PreferenceProfile, annotate, catalog_key, features, legacy_key  # noqa: F401,E402
from .domain.rules import CHECK_AMOUNT_TAG, TO_TASTE, conflict, rank_recipes  # noqa: F401,E402
from .application.validation import catalog_recipes  # noqa: F401,E402
from .infrastructure.rating_store import profile_for, rating_for, save_rating  # noqa: F401,E402
from .interface.schemas import RecipeRatingInput  # noqa: F401,E402
