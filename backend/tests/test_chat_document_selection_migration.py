from datetime import datetime, timezone
from importlib import import_module
from unittest import TestCase
from unittest.mock import patch

import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations

previous_migration = import_module("migrations.versions.f5d21c8a06bd_add_chat_conversations")
migration = import_module("migrations.versions.a9c4e2b71d63_add_conversation_document_ids")


class TestChatDocumentSelectionMigration(TestCase):
    def setUp(self):
        self.engine = sa.create_engine("sqlite+pysqlite:///:memory:")
        self.connection = self.engine.connect()

        metadata = sa.MetaData()
        users = sa.Table(
            "users",
            metadata,
            sa.Column("user_id", sa.Integer(), primary_key=True),
        )
        sa.Table(
            "chat_threads",
            metadata,
            sa.Column("chat_id", sa.String(32), primary_key=True),
        )
        metadata.create_all(self.connection)

        self.operations = Operations(MigrationContext.configure(self.connection))

        with patch.object(previous_migration, "op", self.operations):
            previous_migration.upgrade()

        self.connection.execute(users.insert().values(user_id=1))

        conversations = self._conversations()
        now = datetime.now(timezone.utc)

        self.connection.execute(
            conversations.insert().values(
                conversation_id="conversation-1",
                user_id=1,
                course_id="CS101",
                created_at=now,
                updated_at=now,
            )
        )

    def tearDown(self):
        self.connection.close()
        self.engine.dispose()

    def _conversations(self):
        return sa.Table(
            "chat_conversations",
            sa.MetaData(),
            autoload_with=self.connection,
        )

    def _upgrade(self):
        with patch.object(migration, "op", self.operations):
            migration.upgrade()

    def test_upgrade_preserves_existing_conversations(self):
        self._upgrade()

        table = self._conversations()
        row = self.connection.execute(sa.select(table)).one()

        self.assertEqual(row.conversation_id, "conversation-1")
        self.assertEqual(row.user_id, 1)
        self.assertEqual(row.course_id, "CS101")
        self.assertIsNone(row.document_ids)
        self.assertTrue(table.c.document_ids.nullable)

    def test_upgrade_is_repeatable_and_preserves_selection(self):
        self._upgrade()

        table = self._conversations()

        self.connection.execute(
            table.update().where(table.c.conversation_id == "conversation-1").values(document_ids=["mine", "notes"])
        )

        self._upgrade()

        table = self._conversations()
        row = self.connection.execute(sa.select(table)).one()

        self.assertEqual(row.document_ids, ["mine", "notes"])

    def test_downgrade_removes_selection_without_deleting_conversations(self):
        self._upgrade()

        with patch.object(migration, "op", self.operations):
            migration.downgrade()

        table = self._conversations()

        self.assertNotIn("document_ids", table.c.keys())

        row = self.connection.execute(sa.select(table)).one()
        self.assertEqual(row.conversation_id, "conversation-1")
        self.assertEqual(row.course_id, "CS101")
