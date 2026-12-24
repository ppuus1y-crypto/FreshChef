"""ORM entry point. Models live in their bounded contexts and are re-exported at the bottom;
recipes, shopping, nutrition and notifications are still defined here until those contexts are extracted.
The full schema is managed by Alembic (baseline 0001 plus migrations)."""
from datetime import datetime
from sqlalchemy import BigInteger, String, Text, DateTime, ForeignKey, SmallInteger, Identity, func
from sqlalchemy.orm import Mapped, mapped_column
from .kernel.db import Base


from datetime import date
from sqlalchemy import Boolean, Date


# Batch 03：家庭成員／飲食限制／站內提醒，沿用原有資料庫欄位。


class Notification(Base):
    __tablename__="notifications"
    id: Mapped[int]=mapped_column(BigInteger,Identity(),primary_key=True)
    user_id: Mapped[int]=mapped_column(ForeignKey("users.id"))
    ingredient_id: Mapped[int]=mapped_column(ForeignKey("ingredients.id"))
    type: Mapped[str]=mapped_column(String(32))
    message: Mapped[str]=mapped_column(String(500))
    read: Mapped[bool]=mapped_column(Boolean,server_default="false")
    expiry_date: Mapped[date]=mapped_column(Date)
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),server_default=func.now())

# Batch 04：料理推薦、完成與辨識結果；仍使用原 29 表基線。
from sqlalchemy import Integer, Numeric, CHAR, Index, ForeignKeyConstraint, CheckConstraint
from sqlalchemy.dialects.postgresql import JSONB
from decimal import Decimal

class Recommendation(Base):
    __tablename__="recipe_recommendations"
    id: Mapped[int]=mapped_column(BigInteger,Identity(),primary_key=True)
    user_id: Mapped[int]=mapped_column(ForeignKey("users.id"))
    request_json: Mapped[dict]=mapped_column(JSONB)
    model: Mapped[str|None]=mapped_column(String(100))
    prompt_version: Mapped[str|None]=mapped_column(String(50))
    status: Mapped[str]=mapped_column(String(30))
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),server_default=func.now())

class Recipe(Base):
    __tablename__="recipes"
    id: Mapped[int]=mapped_column(BigInteger,Identity(),primary_key=True)
    user_id: Mapped[int]=mapped_column(ForeignKey("users.id"))
    recommendation_id: Mapped[int|None]=mapped_column(ForeignKey("recipe_recommendations.id"))
    title: Mapped[str]=mapped_column(String(200))
    image_url: Mapped[str|None]=mapped_column(String(1000))
    servings: Mapped[int]=mapped_column(Integer)
    # migration 0007：食譜資料庫的原始份量；外部食譜、AI 生成為 NULL（不換算）。
    base_servings: Mapped[int|None]=mapped_column(Integer)
    preference_key: Mapped[str|None]=mapped_column(String(64))
    preference_features: Mapped[list|None]=mapped_column(JSONB)
    minutes: Mapped[int|None]=mapped_column(Integer)
    difficulty: Mapped[str]=mapped_column(String(32))
    warnings: Mapped[list|None]=mapped_column(JSONB)
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),server_default=func.now())

class RecipeRating(Base):
    """一位會員對同一穩定食譜識別碼僅有一筆最新星等。"""
    __tablename__ = "recipe_ratings"
    __table_args__ = (
        ForeignKeyConstraint(["user_id", "recipe_id"], ["recipes.user_id", "recipes.id"]),
        CheckConstraint("stars BETWEEN 1 AND 5"),
    )
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    preference_key: Mapped[str] = mapped_column(String(64), primary_key=True)
    recipe_id: Mapped[int] = mapped_column(BigInteger)
    stars: Mapped[int] = mapped_column(SmallInteger)
    features: Mapped[list] = mapped_column(JSONB)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

class RecipeCatalog(Base):
    """共用食譜資料；不綁定會員，匯入資料會保留來源與授權資訊。"""
    __tablename__="recipe_catalog"
    id: Mapped[int]=mapped_column(BigInteger,Identity(),primary_key=True)
    source: Mapped[str]=mapped_column(String(50))
    external_id: Mapped[str]=mapped_column(String(200))
    source_url: Mapped[str]=mapped_column(String(1000))
    source_license: Mapped[str]=mapped_column(String(200))
    source_text: Mapped[str|None]=mapped_column(Text)
    title: Mapped[str]=mapped_column(String(200))
    cuisine_tag: Mapped[str]=mapped_column(String(50))
    tags: Mapped[list]=mapped_column(JSONB)
    ingredients: Mapped[list]=mapped_column(JSONB)
    steps: Mapped[list]=mapped_column(JSONB)
    required_kitchenware: Mapped[list]=mapped_column(JSONB)
    servings: Mapped[int]=mapped_column(Integer,server_default="2")
    minutes: Mapped[int|None]=mapped_column(Integer)
    difficulty: Mapped[str]=mapped_column(String(32),server_default="medium")
    imported_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),server_default=func.now())

Index("uq_recipe_catalog_source_external", RecipeCatalog.source, RecipeCatalog.external_id, unique=True)

class RecipeIngredient(Base):
    __tablename__="recipe_ingredients"
    id: Mapped[int]=mapped_column(BigInteger,Identity(),primary_key=True)
    user_id: Mapped[int]=mapped_column(ForeignKey("users.id"))
    recipe_id: Mapped[int]=mapped_column(ForeignKey("recipes.id"))
    ingredient_id: Mapped[int|None]=mapped_column(ForeignKey("ingredients.id"))
    name: Mapped[str]=mapped_column(String(80))
    quantity: Mapped[Decimal]=mapped_column(Numeric(12,3))
    unit: Mapped[str]=mapped_column(String(30))
    available: Mapped[bool]=mapped_column(Boolean)

class RecipeStep(Base):
    __tablename__="recipe_steps"
    recipe_id: Mapped[int]=mapped_column(ForeignKey("recipes.id"),primary_key=True)
    step_no: Mapped[int]=mapped_column(Integer,primary_key=True)
    instruction: Mapped[str]=mapped_column(Text)

class RecipeKitchenware(Base):
    __tablename__="recipe_kitchenware"
    recipe_id: Mapped[int]=mapped_column(ForeignKey("recipes.id"),primary_key=True)
    kitchenware_id: Mapped[int]=mapped_column(ForeignKey("kitchenware_catalog.id"),primary_key=True)

class CookingHistory(Base):
    __tablename__="cooking_history"
    id: Mapped[int]=mapped_column(BigInteger,Identity(),primary_key=True)
    user_id: Mapped[int]=mapped_column(ForeignKey("users.id"))
    recipe_id: Mapped[int]=mapped_column(ForeignKey("recipes.id"))
    request_id: Mapped[str]=mapped_column(CHAR(36))
    request_hash: Mapped[str]=mapped_column(CHAR(64))
    result_json: Mapped[dict]=mapped_column(JSONB)
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),server_default=func.now())


# Batch 05：採買及公開報價，原 schema/seed 不變。
class ShoppingItem(Base):
    __tablename__="shopping_items"
    id: Mapped[int]=mapped_column(BigInteger,Identity(),primary_key=True)
    user_id: Mapped[int]=mapped_column(ForeignKey("users.id"))
    name: Mapped[str]=mapped_column(String(100))
    quantity: Mapped[Decimal]=mapped_column(Numeric(12,3))
    unit: Mapped[str]=mapped_column(String(30))
    checked: Mapped[bool]=mapped_column(Boolean,server_default="false")
    created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),server_default=func.now())
    updated_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),server_default=func.now())


# Batch 06：營養來源與週晚餐快照，沿用 Alembic 0001。
class FoodNutrition(Base):
    __tablename__="food_nutrition"
    id: Mapped[str]=mapped_column(String(100),primary_key=True)
    name: Mapped[str]=mapped_column(String(200))
    aliases: Mapped[str]=mapped_column(Text)
    description: Mapped[str]=mapped_column(Text)
    energy: Mapped[Decimal|None]=mapped_column(Numeric(14,6))
    protein: Mapped[Decimal|None]=mapped_column(Numeric(14,6))
    carbs: Mapped[Decimal|None]=mapped_column(Numeric(14,6))
    fat: Mapped[Decimal|None]=mapped_column(Numeric(14,6))
    sugar: Mapped[Decimal|None]=mapped_column(Numeric(14,6))
    sodium: Mapped[Decimal|None]=mapped_column(Numeric(14,6))
    fiber: Mapped[Decimal|None]=mapped_column(Numeric(14,6))
    source_url: Mapped[str]=mapped_column(String(1000))
    source_version: Mapped[str]=mapped_column(String(100))
    imported_at: Mapped[datetime]=mapped_column(DateTime(timezone=True),server_default=func.now())


# M2 cost guard: one row per member per Taipei day, incremented before each Gemini call.

# --- moved to bounded contexts (re-exported: alembic-less tooling, scripts and tests import backend.models) ---
from .kernel.db import Base, MasterFields  # noqa: F401,E402
from .identity.models import User, Admin, SessionFields, UserSession, AdminSession, PasswordReset, AdminLog  # noqa: F401,E402
from .household.models import FamilySettings, FamilyMember, MemberFoodRestriction, UserKitchenware, Kitchenware  # noqa: F401,E402
from .food_knowledge.infrastructure.models import FoodCategory, FoodCatalog, FoodCatalogCategory  # noqa: F401,E402
from .inventory.infrastructure.models import Ingredient, IngredientCategory  # noqa: F401,E402
from .intake.infrastructure.models import OCRRecord, GeminiUsage  # noqa: F401,E402
from .meal_planning.infrastructure.models import WeeklyMealPlan, WeeklyMealDay  # noqa: F401,E402
from .pricing.infrastructure.models import PriceComparison  # noqa: F401,E402
# Still defined below until their contexts are extracted (a same-named recipes.py / shopping.py /
# nutrition.py / notifications.py module blocks creating the package today): recipes, shopping,
# nutrition, notifications.
