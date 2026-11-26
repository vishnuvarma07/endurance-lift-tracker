"""indexes for common queries

Revision ID: 0002
Revises: 0001
"""
from typing import Sequence, Union

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0002"
down_revision: Union[str, Sequence[str], None] = "0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# (index name, table, columns)
INDEXES = [
    ("ix_split_user_id", "split", ["user_id"]),
    ("ix_split_day_split_id_order", "split_day", ["split_id", "day_order"]),
    ("ix_exercises_day_id_order", "split_day_exercises", ["split_day_id", "exercise_order"]),
    ("ix_workouts_user_id_date", "workouts", ["user_id", "date"]),
    ("ix_workouts_user_day_date", "workouts", ["user_id", "split_day_id", "date"]),
    ("ix_sets_workout_id", "sets", ["workout_id"]),
]


def upgrade() -> None:
    """Add the indexes. Some databases already have them, hence if_not_exists."""
    for name, table, columns in INDEXES:
        op.create_index(name, table, columns, if_not_exists=True)


def downgrade() -> None:
    """Remove the indexes."""
    for name, table, _ in INDEXES:
        op.drop_index(name, table_name=table, if_exists=True)
