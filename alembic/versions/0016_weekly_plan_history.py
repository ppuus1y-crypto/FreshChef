"""Keep member numbering independent of retained plans and materialize active weeks."""
from alembic import op
import sqlalchemy as sa

revision = "0016"
down_revision = "0015"


def upgrade():
    op.create_table(
        "weekly_plan_counters",
        sa.Column("user_id", sa.BigInteger(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("last_number", sa.BigInteger(), nullable=False),
    )
    op.execute("""
        INSERT INTO weekly_plan_counters (user_id, last_number)
        SELECT user_id, max(plan_number) FROM weekly_meal_plans GROUP BY user_id
    """)
    # Preserve explicit overrides, including those pointing to a different original week.
    op.execute("""
        INSERT INTO weekly_plan_assignments (user_id, week_start, plan_id)
        SELECT DISTINCT ON (user_id, week_start) user_id, week_start, id
        FROM weekly_meal_plans WHERE week_start IS NOT NULL
        ORDER BY user_id, week_start, created_at DESC, id DESC
        ON CONFLICT (user_id, week_start) DO NOTHING
    """)


def downgrade():
    op.drop_table("weekly_plan_counters")
