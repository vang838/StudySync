from hashlib import sha256
from unittest import TestCase
from unittest.mock import Mock

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from src.api.dependencies import get_assistant_service
from src.api.v1.chat import router as chat_router
from src.application.assistant_service import AssistantService
from src.application.rag_service import RAGResult, RAGService
from src.core.security import create_session_token
from src.db.base import Base
from src.db.chat_conversation_models import ChatConversationRecord, ChatConversationTurnRecord
from src.db.models import (
    DocumentOwnerRecord,
    DocumentRecord,
    DocumentVersionRecord,
    IngestionJobRecord,
    User,
)
from src.db.session import get_db
from src.ports.course_repository import CourseRepositoryPort
from src.ports.llm import LLMPort, LLMUnavailableError


class TestChatDocumentSelection(TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite+pysqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(self.engine)
        self.session_factory = sessionmaker(bind=self.engine, expire_on_commit=False)

        self.llm = Mock(spec=LLMPort)
        self.llm.generate.return_value = "GENERAL"

        self.rag = Mock(spec=RAGService)
        self.rag.generate.return_value = RAGResult(
            answer="Document-grounded answer.",
            citations=[],
        )

        self.course_repository = Mock(spec=CourseRepositoryPort)
        self.course_repository.get_by_id.return_value = None

        self.assistant = AssistantService(
            llm=self.llm,
            rag_service=self.rag,
            course_repository=self.course_repository,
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

        self._insert_document("mine", owner_id=1)
        self._insert_document("notes", owner_id=1)
        self._insert_document("private", owner_id=2)
        self._insert_document("published", owner_id=2, published=True)
        self._insert_document("pending", owner_id=1, job_status="processing")
        self._insert_document("failed", owner_id=1, job_status="failed")
        self._insert_document("other-course", owner_id=1, course_id="CS202")

        app = FastAPI()
        app.include_router(chat_router, prefix="/api/v1")
        app.dependency_overrides[get_db] = self._get_db
        app.dependency_overrides[get_assistant_service] = lambda: self.assistant

        self.client = TestClient(app)
        self._authenticate(1)

    def tearDown(self):
        self.client.close()
        self.engine.dispose()

    def _get_db(self):
        with self.session_factory() as db:
            yield db

    def _authenticate(self, user_id):
        self.client.cookies.set(
            "studysync_session",
            create_session_token(user_id),
        )

    def _insert_document(
        self,
        document_id,
        *,
        owner_id,
        course_id="CS101",
        published=False,
        job_status="ready",
    ):
        version_id = f"{document_id}-v1"

        with self.session_factory() as db:
            db.add(
                DocumentRecord(
                    document_id=document_id,
                    course_id=course_id,
                    owner_ref=str(owner_id),
                    title=document_id,
                    is_published=published,
                )
            )
            db.flush()

            db.add_all(
                [
                    DocumentOwnerRecord(
                        document_id=document_id,
                        user_id=owner_id,
                    ),
                    DocumentVersionRecord(
                        version_id=version_id,
                        document_id=document_id,
                        version_number=1,
                        original_filename=f"{document_id}.txt",
                        detected_media_type="text/plain",
                        file_size_bytes=100,
                        file_hash=sha256(version_id.encode()).hexdigest(),
                        object_key=f"documents/{document_id}/original.txt",
                    ),
                ]
            )
            db.flush()

            db.add(
                IngestionJobRecord(
                    job_id=f"{document_id}-job",
                    version_id=version_id,
                    status=job_status,
                    current_stage="indexed" if job_status == "ready" else "chunked",
                    pipeline_version="1",
                )
            )
            db.commit()

    def _create(self, **overrides):
        payload = {
            "question": "Explain the selected material.",
            "course_id": "CS101",
            **overrides,
        }
        return self.client.post("/api/v1/chat", json=payload)

    def _create_selected(self, document_ids):
        response = self._create(document_ids=document_ids)
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def test_selection_is_normalized_persisted_and_restored(self):
        result = self._create_selected([" notes ", "mine", "mine"])

        self.assertEqual(result["document_ids"], ["mine", "notes"])
        self.assertEqual(result["mode"], "course")

        self.rag.generate.assert_called_once_with(
            question="Explain the selected material.",
            course_id="CS101",
            document_ids=["mine", "notes"],
            hint_level=None,
            source_policy="internal_only",
            retrieval_query="Explain the selected material.",
        )
        self.llm.generate.assert_not_called()

        with self.session_factory() as db:
            conversation = db.get(
                ChatConversationRecord,
                result["conversation_id"],
            )
            self.assertEqual(conversation.document_ids, ["mine", "notes"])

        detail = self.client.get(f"/api/v1/chat/conversations/{result['conversation_id']}")
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(detail.json()["document_ids"], ["mine", "notes"])
        self.assertEqual(
            detail.json()["turns"][0]["document_ids"],
            ["mine", "notes"],
        )

        listing = self.client.get("/api/v1/chat/conversations")
        self.assertEqual(
            listing.json()["items"][0]["document_ids"],
            ["mine", "notes"],
        )

        thread = self.client.get(f"/api/v1/chat/{result['chat_id']}")
        self.assertEqual(thread.json()["document_ids"], ["mine", "notes"])

    def test_follow_up_inherits_persisted_document_selection(self):
        initial = self._create_selected(["mine", "notes"])

        for selection in ({}, {"document_ids": None}):
            with self.subTest(selection=selection):
                response = self._create(
                    conversation_id=initial["conversation_id"],
                    question="Explain this in more detail.",
                    hint_level=2,
                    **selection,
                )

                self.assertEqual(response.status_code, 201)
                self.assertEqual(
                    response.json()["document_ids"],
                    ["mine", "notes"],
                )
                self.assertEqual(
                    response.json()["conversation_id"],
                    initial["conversation_id"],
                )
                self.assertEqual(
                    self.rag.generate.call_args.kwargs["document_ids"],
                    ["mine", "notes"],
                )
                self.assertEqual(
                    self.rag.generate.call_args.kwargs["hint_level"],
                    2,
                )

    def test_reordered_selection_is_accepted(self):
        initial = self._create_selected(["mine", "notes"])

        response = self._create(
            conversation_id=initial["conversation_id"],
            document_ids=["notes", "mine", "mine"],
        )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["document_ids"], ["mine", "notes"])

    def test_existing_conversation_cannot_change_document_selection(self):
        initial = self._create_selected(["mine"])

        response = self._create(
            conversation_id=initial["conversation_id"],
            document_ids=["notes"],
        )

        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.rag.generate.call_count, 1)

    def test_course_conversation_cannot_acquire_document_selection(self):
        initial = self._create()
        self.assertEqual(initial.status_code, 201)
        self.assertIsNone(initial.json()["document_ids"])

        response = self._create(
            conversation_id=initial.json()["conversation_id"],
            document_ids=["mine"],
        )

        self.assertEqual(response.status_code, 409)
        self.rag.generate.assert_not_called()

    def test_document_selection_requires_course(self):
        response = self._create(
            course_id=None,
            document_ids=["mine"],
        )

        self.assertEqual(response.status_code, 422)
        self.rag.generate.assert_not_called()
        self.llm.generate.assert_not_called()

    def test_invalid_document_selections_are_rejected(self):
        invalid_selections = [
            [],
            [""],
            ["   "],
            ["x" * 33],
            [f"doc-{index}" for index in range(21)],
            "mine",
            [None],
        ]

        for selection in invalid_selections:
            with self.subTest(selection=selection):
                response = self._create(document_ids=selection)
                self.assertEqual(response.status_code, 422)

        self.rag.generate.assert_not_called()
        self.llm.generate.assert_not_called()

    def test_unavailable_document_rejects_entire_selection(self):
        for document_id in (
            "missing",
            "private",
            "pending",
            "failed",
            "other-course",
        ):
            with self.subTest(document_id=document_id):
                response = self._create(
                    document_ids=["mine", document_id],
                )

                self.assertEqual(response.status_code, 409)
                self.assertEqual(
                    response.json()["detail"],
                    "One or more selected documents are unavailable for AI retrieval.",
                )

        self.rag.generate.assert_not_called()
        self.llm.generate.assert_not_called()

        with self.session_factory() as db:
            self.assertEqual(
                db.scalar(select(func.count()).select_from(ChatConversationRecord)),
                0,
            )

    def test_published_document_can_be_selected(self):
        result = self._create_selected(["published"])

        self.assertEqual(result["document_ids"], ["published"])
        self.assertEqual(
            self.rag.generate.call_args.kwargs["document_ids"],
            ["published"],
        )

    def test_revoked_access_blocks_follow_up(self):
        initial = self._create_selected(["published"])

        with self.session_factory() as db:
            document = db.get(DocumentRecord, "published")
            document.is_published = False
            db.commit()

        response = self._create(
            conversation_id=initial["conversation_id"],
        )

        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.rag.generate.call_count, 1)

        with self.session_factory() as db:
            self.assertEqual(
                db.scalar(select(func.count()).select_from(ChatConversationTurnRecord)),
                1,
            )

    def test_unready_document_blocks_follow_up(self):
        initial = self._create_selected(["mine"])

        with self.session_factory() as db:
            job = db.get(IngestionJobRecord, "mine-job")
            job.status = "failed"
            db.commit()

        response = self._create(
            conversation_id=initial["conversation_id"],
        )

        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.rag.generate.call_count, 1)

    def test_document_scope_overrides_external_and_metadata_routing(self):
        for question in (
            "Search the web for operating systems resources.",
            "Who teaches this course?",
            "Who developed the theory of relativity?",
        ):
            with self.subTest(question=question):
                response = self._create(
                    question=question,
                    document_ids=["mine"],
                )

                self.assertEqual(response.status_code, 201)
                self.assertEqual(
                    self.rag.generate.call_args.kwargs["source_policy"],
                    "internal_only",
                )
                self.assertEqual(
                    self.rag.generate.call_args.kwargs["document_ids"],
                    ["mine"],
                )

        self.llm.generate.assert_not_called()
        self.course_repository.get_by_id.assert_not_called()

    def test_insufficient_document_evidence_never_falls_back_to_general(self):
        self.rag.generate.return_value = RAGResult(
            answer="Insufficient document evidence.",
            citations=[],
            evidence_status="insufficient",
        )

        result = self._create_selected(["mine"])

        self.assertEqual(result["evidence_status"], "insufficient")
        self.assertEqual(result["answer"], "Insufficient document evidence.")
        self.llm.generate.assert_not_called()

    def test_general_conversation_remains_unscoped(self):
        response = self._create(course_id=None)

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["mode"], "general")
        self.assertIsNone(response.json()["document_ids"])
        self.rag.generate.assert_not_called()

    def test_other_user_cannot_restore_or_continue_selected_conversation(self):
        initial = self._create_selected(["mine"])
        self._authenticate(2)

        response = self.client.get(f"/api/v1/chat/conversations/{initial['conversation_id']}")
        self.assertEqual(response.status_code, 404)

        response = self._create(
            conversation_id=initial["conversation_id"],
        )
        self.assertEqual(response.status_code, 404)
        self.assertEqual(self.rag.generate.call_count, 1)

    def test_failed_generation_does_not_persist_selection(self):
        self.rag.generate.side_effect = LLMUnavailableError("Simulated provider failure")

        response = self._create(document_ids=["mine"])

        self.assertEqual(response.status_code, 503)

        with self.session_factory() as db:
            self.assertEqual(
                db.scalar(select(func.count()).select_from(ChatConversationRecord)),
                0,
            )
