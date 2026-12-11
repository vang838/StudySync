"""Add document selection to chat conversations.

Revision ID: a9c4e2b71d63
Revises: f5d21c8a06bd
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "a9c4e2b71d63"
down_revision: Union[str, Sequence[str], None] = "f5d21c8a06bd"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    columns = {column["name"] for column in sa.inspect(op.get_bind()).get_columns("chat_conversations")}

    if "document_ids" not in columns:
        op.add_column(
            "chat_conversations",
            sa.Column("document_ids", sa.JSON(none_as_null=True), nullable=True),
        )


def downgrade() -> None:
    columns = {column["name"] for column in sa.inspect(op.get_bind()).get_columns("chat_conversations")}

    if "document_ids" in columns:
        op.drop_column("chat_conversations", "document_ids")
