"""initial tables

The schema as it existed before Alembic. Databases created by the old
create_all() startup code already have these tables, so each one is created only
if it's missing.

Revision ID: 0001
Revises:
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "0001"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def id_column():
    """Auto-incrementing integer primary key."""
    return sa.Column("id", sa.Integer(), primary_key=True)


def required(name, type_, *args):
    """A NOT NULL column."""
    return sa.Column(name, type_, *args, nullable=False)


def upgrade() -> None:
    """Create any of the original tables that don't exist yet."""
    existing = set(sa.inspect(op.get_bind()).get_table_names())

    def create(name, *columns):
        if name not in existing:
            op.create_table(name, *columns)

    # Order matters: a table must exist before another can reference it.
    create(
        "users",
        id_column(),
        required("username", sa.String()),
        required("password_hash", sa.String()),
        sa.UniqueConstraint("username"),
    )
    create(
        "split",
        id_column(),
        required("user_id", sa.Integer(), sa.ForeignKey("users.id")),
        required("name", sa.String()),
    )
    create(
        "split_day",
        id_column(),
        required("name", sa.String()),
        required("split_id", sa.Integer(), sa.ForeignKey("split.id")),
        required("day_order", sa.Integer()),
    )
    create(
        "split_day_exercises",
        id_column(),
        required("split_day_id", sa.Integer(), sa.ForeignKey("split_day.id")),
        required("name", sa.String()),
        required("exercise_order", sa.Integer()),
        required("target_sets", sa.Integer()),
        required("is_active", sa.Boolean()),
    )
    create(
        "workouts",
        id_column(),
        required("user_id", sa.Integer(), sa.ForeignKey("users.id")),
        required("split_day_id", sa.Integer(), sa.ForeignKey("split_day.id")),
        required("date", sa.DateTime()),
    )
    create(
        "sets",
        id_column(),
        required("exercise_id", sa.Integer(), sa.ForeignKey("split_day_exercises.id")),
        required("workout_id", sa.Integer(), sa.ForeignKey("workouts.id")),
        required("set_number", sa.Integer()),
        required("weight", sa.Float()),
        required("reps", sa.Integer()),
    )
    create(
        "exercise_notes",
        sa.Column(
            "exercise_id", sa.Integer(),
            sa.ForeignKey("split_day_exercises.id"), primary_key=True,
        ),
        required("content", sa.String()),
    )


def downgrade() -> None:
    """Refused: undoing this would drop every table and all user data."""
    raise RuntimeError("Downgrading past 0001 would delete all data.")
