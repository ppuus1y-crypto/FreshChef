"""Assign an existing saved plan to a display week without copying its contents."""
from alembic import op
import sqlalchemy as sa

revision = "0015"
down_revision = "0014"


def upgrade():
    op.create_table(
        "weekly_plan_assignments",
        sa.Column("user_id", sa.BigInteger(), sa.ForeignKey("users.id"), primary_key=True),
        sa.Column("week_start", sa.Date(), primary_key=True),
        sa.Column("plan_id", sa.BigInteger(), sa.ForeignKey("weekly_meal_plans.id", ondelete="CASCADE"), nullable=False),
    )


def downgrade():
    op.drop_table("weekly_plan_assignments")
