"""Adapters that satisfy the domain's FoodKnowledge and ReferenceCatalog ports with food_knowledge.api."""
from ...food_knowledge import api as food


class FoodKnowledgeAdapter:
    labels = food.STORAGE_LABELS

    def food_for(self, name):
        return food.storage_food_for(name)


class ReferenceCatalogAdapter:
    def __init__(self, session):
        self.session = session

    def catalog_exists(self, catalog_id):
        return food.catalog_exists(self.session, catalog_id)

    def category_state(self, category_id):
        return food.category_state(self.session, category_id)
