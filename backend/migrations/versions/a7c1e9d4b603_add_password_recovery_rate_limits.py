"""Add persistent password recovery rate limits.

Revision ID: a7c1e9d4b603
Revises: f5d21c8a06bd
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "a7c1e9d4b603"
down_revision: Union[str, Sequence[str], None] = "f5d21c8a06bd"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    table = "password_recovery_rate_limits"
    index = "ix_password_recovery_rate_limits_expires_at"

    if not sa.inspect(op.get_bind()).has_table(table):
        op.create_table(
            table,
            sa.Column("scope", sa.String(32), nullable=False),
            sa.Column("subject_key", sa.String(64), nullable=False),
            sa.Column("request_count", sa.Integer(), nullable=False),
            sa.Column("expires_at", sa.BigInteger(), nullable=False),
            sa.PrimaryKeyConstraint("scope", "subject_key"),
            sa.CheckConstraint(
                "request_count > 0",
                name="ck_password_recovery_rate_limit_count",
            ),
        )

    indexes = {item["name"] for item in sa.inspect(op.get_bind()).get_indexes(table)}

    if index not in indexes:
        op.create_index(index, table, ["expires_at"])


def downgrade() -> None:
    table = "password_recovery_rate_limits"

    if sa.inspect(op.get_bind()).has_table(table):
        op.drop_table(table)
