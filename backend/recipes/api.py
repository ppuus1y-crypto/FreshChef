"""Public surface of the recipes context for other contexts (shopping, meal planning)."""
from sqlalchemy import select
from ..food_knowledge.api import canonical
from .infrastructure.models import Recipe, RecipeIngredient
from .interface.router import catalog_rows, owned_recipe, save_recipe, snapshot  # noqa: F401


def missing_ingredients(session, owner_id, recipe_id):
    """{(canonical name, unit)} the member still lacks for one of their saved recipes; None when it is not theirs."""
    recipe = session.scalar(select(Recipe.id).where(Recipe.id == recipe_id, Recipe.user_id == owner_id).with_for_update())
    if recipe is None:
        return None
    return {(canonical(name), unit) for name, unit in session.execute(
        select(RecipeIngredient.name, RecipeIngredient.unit).where(
            RecipeIngredient.user_id == owner_id, RecipeIngredient.recipe_id == recipe,
            RecipeIngredient.available.is_(False)))}
