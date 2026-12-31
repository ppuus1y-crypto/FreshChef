"""Member-local weekly plan numbers and explicitly unpriced menus."""
from alembic import op
import sqlalchemy as sa

revision = "0014"
down_revision = "0013"
table = "weekly_meal_plans"
check = "weekly_meal_plans_purchases_check"


def upgrade():
    op.add_column(table, sa.Column("plan_number", sa.BigInteger()))
    op.execute("""
        WITH numbered AS (
            SELECT id, row_number() OVER (PARTITION BY user_id ORDER BY created_at, id) AS n
            FROM weekly_meal_plans
        )
        UPDATE weekly_meal_plans p SET plan_number = numbered.n FROM numbered WHERE p.id = numbered.id
    """)
    op.alter_column(table, "plan_number", nullable=False)
    op.create_unique_constraint("uq_weekly_member_number", table, ["user_id", "plan_number"])
    for field in ("budget", "estimated_total"):
        op.alter_column(table, field, nullable=True)
    op.drop_constraint(check, table, type_="check")
    op.create_check_constraint(check, table, """
        CASE WHEN jsonb_typeof(purchases) = 'array' THEN
            (budget IS NULL AND estimated_total IS NULL AND jsonb_array_length(purchases) = 0)
            OR (budget IS NOT NULL AND estimated_total IS NOT NULL AND jsonb_array_length(purchases) > 0)
        ELSE false END
    """)


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT EXISTS (SELECT 1 FROM weekly_meal_plans WHERE budget IS NULL)")):
        raise RuntimeError("Cannot downgrade while unpriced menus exist.")
    op.drop_constraint(check, table, type_="check")
    op.create_check_constraint(check, table, "CASE WHEN jsonb_typeof(purchases) = 'array' THEN jsonb_array_length(purchases) > 0 ELSE false END")
    for field in ("budget", "estimated_total"):
        op.alter_column(table, field, nullable=False)
    op.drop_constraint("uq_weekly_member_number", table, type_="unique")
    op.drop_column(table, "plan_number")
