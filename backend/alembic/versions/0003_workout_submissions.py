"""workout submissions table for duplicate protection

Revision ID: 0003
Revises: 0002
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "0003"
down_revision: Union[str, Sequence[str], None] = "0002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create the table, unless an earlier create_all() startup already did."""
    if sa.inspect(op.get_bind()).has_table("workout_submissions"):
        return
    op.create_table(
        "workout_submissions",
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), primary_key=True),
        sa.Column("request_id", sa.String(36), primary_key=True),
        sa.Column("workout_id", sa.Integer(), sa.ForeignKey("workouts.id"), nullable=False),
    )


def downgrade() -> None:
    """Drop the table. Workouts stay; only retry protection history is lost."""
    op.drop_table("workout_submissions")
