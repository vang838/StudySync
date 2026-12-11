from datetime import timedelta
from hashlib import sha256
from unittest import TestCase

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from src.api.v1.document_ingestion import router
from src.application.document_access import ready_document_scope
from src.core.security import create_session_token
from src.db.base import Base
from src.db.models import (
    DocumentOwnerRecord,
    DocumentPublicationRecord,
    DocumentRecord,
    DocumentVersionRecord,
    IngestionJobRecord,
    User,
    utcnow,
)
from src.db.session import get_db


class TestDocumentContextOptionsAPI(TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite+pysqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(self.engine)
        self.session_factory = sessionmaker(bind=self.engine, expire_on_commit=False)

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

        self._add_document("mine", owner_id=1)
        self._add_document("private", owner_id=2)
        self._add_document("published", owner_id=2, published=True)
        self._add_document("publication", owner_id=2)
        self._add_document("queued", owner_id=1, job_status="queued")
        self._add_document("processing", owner_id=1, job_status="processing")
        self._add_document("failed", owner_id=1, job_status="failed")
        self._add_document("missing-job", owner_id=1, job_status=None)
        self._add_document("other-course", owner_id=1, course_id="CS202")
        self._add_document("not-indexed", owner_id=1, stage="chunked")

        with self.session_factory() as db:
            db.add(DocumentPublicationRecord(document_id="publication", user_id=2))
            db.commit()

        app = FastAPI()
        app.include_router(router, prefix="/api/v1")
        app.dependency_overrides[get_db] = self._get_db

        self.client = TestClient(app)
        self.client.cookies.set("studysync_session", create_session_token(1))
        self.url = "/api/v1/documents/context/options"

    def tearDown(self):
        self.client.close()
        self.engine.dispose()

    def _get_db(self):
        with self.session_factory() as db:
            yield db

    def _add_document(
        self,
        document_id,
        *,
        owner_id,
        course_id="CS101",
        published=False,
        job_status="ready",
        stage=None,
    ):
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

            db.add(DocumentOwnerRecord(document_id=document_id, user_id=owner_id))
            self._add_version(db, document_id, job_status=job_status, stage=stage)
            db.commit()

    def _add_version(self, db, document_id, *, version_number=1, job_status="ready", stage=None):
        version_id = f"{document_id}-v{version_number}"

        db.add(
            DocumentVersionRecord(
                version_id=version_id,
                document_id=document_id,
                version_number=version_number,
                original_filename=f"{document_id}.txt",
                detected_media_type="text/plain",
                file_size_bytes=100,
                file_hash=sha256(version_id.encode()).hexdigest(),
                object_key=f"documents/{document_id}/{version_id}.txt",
            )
        )
        db.flush()

        if job_status is not None:
            db.add(
                IngestionJobRecord(
                    job_id=f"{version_id}-job",
                    version_id=version_id,
                    status=job_status,
                    current_stage=stage or ("indexed" if job_status == "ready" else "chunked"),
                    pipeline_version="1",
                )
            )

    def _options(self, course_id="CS101"):
        response = self.client.get(self.url, params={"course_id": course_id})
        self.assertEqual(response.status_code, 200, response.text)

        return {item["document_id"]: item for item in response.json()}

    def test_requires_authentication(self):
        self.client.cookies.clear()

        response = self.client.get(self.url, params={"course_id": "CS101"})

        self.assertEqual(response.status_code, 401)

    def test_requires_valid_course_id(self):
        for params in ({}, {"course_id": ""}, {"course_id": "   "}):
            with self.subTest(params=params):
                response = self.client.get(self.url, params=params)
                self.assertEqual(response.status_code, 422)

    def test_lists_only_accessible_documents_in_selected_course(self):
        options = self._options()

        self.assertEqual(
            set(options),
            {
                "mine",
                "published",
                "publication",
                "queued",
                "processing",
                "failed",
                "missing-job",
                "not-indexed",
            },
        )

        for option in options.values():
            self.assertEqual(option["course_id"], "CS101")
            self.assertEqual(
                set(option),
                {
                    "document_id",
                    "version_id",
                    "course_id",
                    "title",
                    "original_filename",
                    "status",
                },
            )

        self.assertEqual(set(self._options("CS202")), {"other-course"})
        self.assertEqual(self._options("UNKNOWN"), {})

    def test_readiness_matches_authorized_retrieval_scope(self):
        options = self._options()

        self.assertEqual(options["mine"]["status"], "ready")
        self.assertEqual(options["published"]["status"], "ready")
        self.assertEqual(options["queued"]["status"], "queued")
        self.assertEqual(options["processing"]["status"], "processing")
        self.assertEqual(options["failed"]["status"], "failed")
        self.assertEqual(options["missing-job"]["status"], "unavailable")
        self.assertEqual(options["not-indexed"]["status"], "unavailable")

        with self.session_factory() as db:
            ready_ids = set(db.scalars(ready_document_scope(user_id=1, course_id="CS101")))

        self.assertEqual(
            {document_id for document_id, option in options.items() if option["status"] == "ready"},
            ready_ids,
        )

    def test_latest_version_is_returned_without_falling_back_to_ready_version(self):
        with self.session_factory() as db:
            self._add_version(db, "mine", version_number=2, job_status="queued")
            db.commit()

        option = self._options()["mine"]

        self.assertEqual(option["version_id"], "mine-v2")
        self.assertEqual(option["status"], "queued")

    def test_latest_ingestion_job_determines_readiness(self):
        with self.session_factory() as db:
            db.add(
                IngestionJobRecord(
                    job_id="mine-reprocessing",
                    version_id="mine-v1",
                    status="failed",
                    current_stage="chunked",
                    pipeline_version="1",
                    created_at=utcnow() + timedelta(seconds=1),
                )
            )
            db.commit()

        self.assertEqual(self._options()["mine"]["status"], "failed")

    def test_revoked_publication_removes_document_from_options(self):
        with self.session_factory() as db:
            document = db.get(DocumentRecord, "published")
            document.is_published = False
            db.commit()

        self.assertNotIn("published", self._options())
