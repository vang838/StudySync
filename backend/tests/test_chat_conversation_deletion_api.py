from unittest import TestCase
from unittest.mock import Mock

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from src.api.dependencies import get_assistant_service
from src.api.v1.chat import delete_conversation, router
from src.application.assistant_service import AssistantResult, AssistantService
from src.core.security import create_session_token
from src.db.base import Base
from src.db.chat_conversation_models import ChatConversationRecord, ChatConversationTurnRecord
from src.db.chat_evidence_models import ChatEvidenceAssessmentRecord
from src.db.models import ChatMessageRecord, ChatThreadRecord, DocumentOwnerRecord, DocumentRecord, User
from src.db.session import get_db


class TestChatConversationDeletionAPI(TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite+pysqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )

        @event.listens_for(self.engine, "connect")
        def enable_foreign_keys(connection, _):
            connection.execute("PRAGMA foreign_keys=ON")

        Base.metadata.create_all(self.engine)
        self.session_factory = sessionmaker(bind=self.engine, expire_on_commit=False)

        self.assistant = Mock(spec=AssistantService)
        self.assistant.generate.return_value = AssistantResult(
            answer="Test assistant response.",
            mode="general",
            citations=[],
        )

        with self.session_factory() as db:
            db.add_all(
                [
                    User(
                        user_id=1,
                        user_first_name="Ada",
                        user_last_name="Lovelace",
                        user_email="ada@example.com",
                        password_hash="unused-test-hash",
                    ),
                    User(
                        user_id=2,
                        user_first_name="Grace",
                        user_last_name="Hopper",
                        user_email="grace@example.com",
                        password_hash="unused-test-hash",
                    ),
                ]
            )
            db.commit()

        app = FastAPI()
        app.include_router(router, prefix="/api/v1")
        app.dependency_overrides[get_db] = self._get_db
        app.dependency_overrides[get_assistant_service] = lambda: self.assistant

        self.client = TestClient(app, raise_server_exceptions=False)
        self._authenticate(1)

    def tearDown(self):
        self.client.close()
        self.engine.dispose()

    def _get_db(self):
        with self.session_factory() as db:
            yield db

    def _authenticate(self, user_id):
        self.client.cookies.set("studysync_session", create_session_token(user_id))

    def _create_chat(self, question="Test question", conversation_id=None):
        payload = {"question": question}

        if conversation_id is not None:
            payload["conversation_id"] = conversation_id

        response = self.client.post("/api/v1/chat", json=payload)

        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def _conversation_url(self, conversation_id):
        return f"/api/v1/chat/conversations/{conversation_id}"

    def _record_counts(self):
        models = (
            ChatConversationRecord,
            ChatConversationTurnRecord,
            ChatThreadRecord,
            ChatMessageRecord,
            ChatEvidenceAssessmentRecord,
        )

        with self.session_factory() as db:
            return tuple(db.scalar(select(func.count()).select_from(model)) for model in models)

    def test_deletes_all_conversation_records(self):
        first = self._create_chat()
        second = self._create_chat(
            question="Follow-up question",
            conversation_id=first["conversation_id"],
        )

        self.assertEqual(self._record_counts(), (1, 2, 2, 4, 2))

        inference_calls = self.assistant.generate.call_count

        response = self.client.delete(self._conversation_url(first["conversation_id"]))

        self.assertEqual(response.status_code, 204)
        self.assertEqual(response.content, b"")
        self.assertEqual(self._record_counts(), (0, 0, 0, 0, 0))
        self.assertEqual(self.assistant.generate.call_count, inference_calls)

        listing = self.client.get("/api/v1/chat/conversations")
        self.assertEqual(listing.json(), {"items": [], "has_more": False})

        self.assertEqual(
            self.client.get(self._conversation_url(first["conversation_id"])).status_code,
            404,
        )

        for chat in (first, second):
            self.assertEqual(
                self.client.get(f"/api/v1/chat/{chat['chat_id']}").status_code,
                404,
            )
            self.assertEqual(
                self.client.get(f"/api/v1/chat/{chat['chat_id']}/stream").status_code,
                404,
            )

    def test_preserves_other_conversations(self):
        target = self._create_chat("Delete this conversation")
        retained = self._create_chat("Keep this conversation")

        self._authenticate(2)
        other_user = self._create_chat("Another student's conversation")

        self._authenticate(1)

        response = self.client.delete(self._conversation_url(target["conversation_id"]))

        self.assertEqual(response.status_code, 204)
        self.assertEqual(self._record_counts(), (2, 2, 2, 4, 2))

        self.assertEqual(
            self.client.get(self._conversation_url(retained["conversation_id"])).status_code,
            200,
        )

        self._authenticate(2)

        self.assertEqual(
            self.client.get(self._conversation_url(other_user["conversation_id"])).status_code,
            200,
        )

    def test_preserves_uploaded_documents(self):
        chat = self._create_chat()

        with self.session_factory() as db:
            db.add(
                DocumentRecord(
                    document_id="test-document",
                    course_id="CS101",
                    title="Homework",
                    is_published=False,
                )
            )
            db.flush()

            db.add(
                DocumentOwnerRecord(
                    document_id="test-document",
                    user_id=1,
                )
            )

            conversation = db.get(
                ChatConversationRecord,
                chat["conversation_id"],
            )
            conversation.course_id = "CS101"
            conversation.document_ids = ["test-document"]

            db.commit()

        response = self.client.delete(self._conversation_url(chat["conversation_id"]))

        self.assertEqual(response.status_code, 204)

        with self.session_factory() as db:
            self.assertIsNotNone(db.get(DocumentRecord, "test-document"))

            owner = db.scalar(
                select(DocumentOwnerRecord).where(
                    DocumentOwnerRecord.document_id == "test-document",
                    DocumentOwnerRecord.user_id == 1,
                )
            )

            self.assertIsNotNone(owner)

    def test_rejects_deletion_by_another_user(self):
        chat = self._create_chat()
        url = self._conversation_url(chat["conversation_id"])

        self._authenticate(2)

        response = self.client.delete(url)

        self.assertEqual(response.status_code, 404)
        self.assertEqual(self._record_counts(), (1, 1, 1, 2, 1))

        self._authenticate(1)
        self.assertEqual(self.client.get(url).status_code, 200)

    def test_requires_authentication(self):
        chat = self._create_chat()
        self.client.cookies.clear()

        response = self.client.delete(self._conversation_url(chat["conversation_id"]))

        self.assertEqual(response.status_code, 401)
        self.assertEqual(self._record_counts(), (1, 1, 1, 2, 1))

    def test_missing_and_already_deleted_conversations_return_404(self):
        missing = "0" * 32

        self.assertEqual(
            self.client.delete(self._conversation_url(missing)).status_code,
            404,
        )

        chat = self._create_chat()
        url = self._conversation_url(chat["conversation_id"])

        self.assertEqual(self.client.delete(url).status_code, 204)
        self.assertEqual(self.client.delete(url).status_code, 404)
        self.assertEqual(self._record_counts(), (0, 0, 0, 0, 0))

    def test_deleted_conversation_cannot_be_continued(self):
        chat = self._create_chat()
        conversation_id = chat["conversation_id"]

        self.client.delete(self._conversation_url(conversation_id))
        inference_calls = self.assistant.generate.call_count

        response = self.client.post(
            "/api/v1/chat",
            json={
                "conversation_id": conversation_id,
                "question": "Continue the deleted conversation.",
            },
        )

        self.assertEqual(response.status_code, 404)
        self.assertEqual(self.assistant.generate.call_count, inference_calls)
        self.assertEqual(self._record_counts(), (0, 0, 0, 0, 0))

    def test_deletes_conversation_without_turns(self):
        conversation_id = "a" * 32

        with self.session_factory() as db:
            db.add(
                ChatConversationRecord(
                    conversation_id=conversation_id,
                    user_id=1,
                    course_id=None,
                )
            )
            db.commit()

        response = self.client.delete(self._conversation_url(conversation_id))

        self.assertEqual(response.status_code, 204)
        self.assertEqual(self._record_counts(), (0, 0, 0, 0, 0))

    def test_does_not_persist_response_if_conversation_was_deleted_during_generation(self):
        chat = self._create_chat()
        conversation_id = chat["conversation_id"]

        def generate_after_deletion(**kwargs):
            with self.session_factory() as db:
                delete_conversation(
                    conversation_id=conversation_id,
                    db=db,
                    current_user=db.get(User, 1),
                )

            return AssistantResult(
                answer="Generated response for deleted conversation.",
                mode="general",
                citations=[],
            )

        self.assistant.generate.side_effect = generate_after_deletion

        response = self.client.post(
            "/api/v1/chat",
            json={
                "conversation_id": conversation_id,
                "question": "Follow-up question.",
            },
        )

        self.assertEqual(response.status_code, 404)
        self.assertEqual(self._record_counts(), (0, 0, 0, 0, 0))

    def test_rolls_back_partial_deletion_on_database_failure(self):
        chat = self._create_chat()
        url = self._conversation_url(chat["conversation_id"])

        def fail_thread_deletion(conn, cursor, statement, parameters, context, executemany):
            if statement.lstrip().upper().startswith("DELETE FROM CHAT_THREADS"):
                raise RuntimeError("Simulated database failure")

        event.listen(self.engine, "before_cursor_execute", fail_thread_deletion)

        try:
            response = self.client.delete(url)
        finally:
            event.remove(self.engine, "before_cursor_execute", fail_thread_deletion)

        self.assertEqual(response.status_code, 500)
        self.assertEqual(self._record_counts(), (1, 1, 1, 2, 1))
        self.assertEqual(self.client.get(url).status_code, 200)
