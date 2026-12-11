from unittest import TestCase
from unittest.mock import Mock

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from src.application.document_ingestion_worker import DocumentIngestionWorker
from src.core.security import create_session_token
from src.db.base import Base
from src.db.models import (
    DocumentChunkRecord,
    DocumentOwnerRecord,
    DocumentRecord,
    DocumentVersionRecord,
    IngestionJobRecord,
    User,
    utcnow,
)
from src.db.session import get_db
from src.main import app


class TestDocumentIngestionRetryApi(TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite+pysqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(self.engine)
        self.session_factory = sessionmaker(bind=self.engine, expire_on_commit=False)

        with self.session_factory() as db:
            owner = User(
                user_first_name="Ada",
                user_last_name="Lovelace",
                user_email="owner@example.com",
                password_hash="hashed-password",
            )
            other_user = User(
                user_first_name="Grace",
                user_last_name="Hopper",
                user_email="other@example.com",
                password_hash="hashed-password",
            )

            db.add_all([owner, other_user])
            db.flush()

            self.owner_id = owner.user_id
            self.other_user_id = other_user.user_id

            db.add(
                DocumentRecord(
                    document_id="doc-1",
                    course_id="CS537",
                    owner_ref=str(self.owner_id),
                    title="Operating Systems Notes",
                    is_published=False,
                )
            )
            db.flush()

            db.add_all(
                [
                    DocumentOwnerRecord(document_id="doc-1", user_id=self.owner_id),
                    DocumentVersionRecord(
                        version_id="version-1",
                        document_id="doc-1",
                        version_number=1,
                        original_filename="notes.txt",
                        detected_media_type="text/plain",
                        file_size_bytes=12,
                        file_hash="a" * 64,
                        object_key="documents/doc-1/versions/version-1/original.txt",
                    ),
                ]
            )
            db.flush()

            db.add(
                IngestionJobRecord(
                    job_id="job-1",
                    version_id="version-1",
                    status="failed",
                    current_stage="chunked",
                    pipeline_version="1",
                    retry_count=3,
                    failure_code="RuntimeError",
                    failure_message="Indexing failed.",
                    started_at=utcnow(),
                )
            )
            db.flush()

            db.add(
                DocumentChunkRecord(
                    chunk_id="chunk-1",
                    job_id="job-1",
                    chunk_index=0,
                    text="Example document content.",
                )
            )
            db.commit()

        def override_get_db():
            with self.session_factory() as db:
                yield db

        app.dependency_overrides[get_db] = override_get_db

        self.client = TestClient(app)
        self.client.cookies.set(
            "studysync_session",
            create_session_token(self.owner_id),
        )
        self.retry_url = "/api/v1/documents/doc-1/ingestion/retry"

    def tearDown(self):
        self.client.close()
        app.dependency_overrides.clear()
        self.engine.dispose()

    def _retry(self, job_id="job-1"):
        return self.client.post(self.retry_url, json={"job_id": job_id})

    def test_failed_job_is_requeued_without_creating_another_job(self):
        response = self._retry()

        self.assertEqual(response.status_code, 202)
        self.assertEqual(
            response.json(),
            {
                "document_id": "doc-1",
                "job_id": "job-1",
                "status": "queued",
                "current_stage": "chunked",
                "retry_count": 0,
                "failure_code": None,
                "completed_at": None,
            },
        )

        with self.session_factory() as db:
            job = db.get(IngestionJobRecord, "job-1")

            self.assertEqual(job.status, "queued")
            self.assertEqual(job.version_id, "version-1")
            self.assertEqual(job.current_stage, "chunked")
            self.assertEqual(job.pipeline_version, "1")
            self.assertEqual(job.retry_count, 0)
            self.assertIsNone(job.failure_code)
            self.assertIsNone(job.failure_message)
            self.assertIsNone(job.started_at)
            self.assertIsNone(job.completed_at)
            self.assertIsNotNone(db.get(DocumentChunkRecord, "chunk-1"))
            self.assertEqual(db.scalar(select(func.count()).select_from(IngestionJobRecord)), 1)

    def test_duplicate_retry_is_rejected(self):
        self.assertEqual(self._retry().status_code, 202)
        self.assertEqual(self._retry().status_code, 409)

        with self.session_factory() as db:
            self.assertEqual(db.get(IngestionJobRecord, "job-1").status, "queued")
            self.assertEqual(db.scalar(select(func.count()).select_from(IngestionJobRecord)), 1)

    def test_non_failed_jobs_cannot_be_retried(self):
        for job_status in ("queued", "processing", "ready"):
            with self.subTest(status=job_status):
                with self.session_factory() as db:
                    job = db.get(IngestionJobRecord, "job-1")
                    job.status = job_status
                    db.commit()

                self.assertEqual(self._retry().status_code, 409)

                with self.session_factory() as db:
                    self.assertEqual(db.get(IngestionJobRecord, "job-1").status, job_status)

    def test_unauthenticated_retry_is_rejected(self):
        self.client.cookies.clear()

        self.assertEqual(self._retry().status_code, 401)

    def test_non_owner_cannot_retry_even_if_document_is_published(self):
        with self.session_factory() as db:
            document = db.get(DocumentRecord, "doc-1")
            document.is_published = True
            db.commit()

        self.client.cookies.set(
            "studysync_session",
            create_session_token(self.other_user_id),
        )

        self.assertEqual(self._retry().status_code, 404)

        with self.session_factory() as db:
            self.assertEqual(db.get(IngestionJobRecord, "job-1").status, "failed")

    def test_missing_job_returns_not_found(self):
        with self.session_factory() as db:
            db.delete(db.get(IngestionJobRecord, "job-1"))
            db.commit()

        self.assertEqual(self._retry().status_code, 404)

    def test_stale_job_identifier_is_rejected(self):
        self.assertEqual(self._retry("old-job").status_code, 409)

    def test_missing_job_identifier_is_rejected(self):
        response = self.client.post(self.retry_url, json={})

        self.assertEqual(response.status_code, 422)

    def test_older_document_version_cannot_be_retried(self):
        with self.session_factory() as db:
            db.add(
                DocumentVersionRecord(
                    version_id="version-2",
                    document_id="doc-1",
                    version_number=2,
                    original_filename="notes.txt",
                    detected_media_type="text/plain",
                    file_size_bytes=20,
                    file_hash="b" * 64,
                    object_key="documents/doc-1/versions/version-2/original.txt",
                )
            )
            db.flush()

            db.add(
                IngestionJobRecord(
                    job_id="job-2",
                    version_id="version-2",
                    status="ready",
                    current_stage="indexed",
                    pipeline_version="1",
                    completed_at=utcnow(),
                )
            )
            db.commit()

        self.assertEqual(self._retry().status_code, 409)

        with self.session_factory() as db:
            self.assertEqual(db.get(IngestionJobRecord, "job-1").status, "failed")
            self.assertEqual(db.get(IngestionJobRecord, "job-2").status, "ready")

    def test_requeued_job_resumes_without_rechunking(self):
        self.assertEqual(self._retry().status_code, 202)

        chunking_factory = Mock()

        def indexing_factory(db):
            service = Mock()

            def index_job(*, job_id):
                job = db.get(IngestionJobRecord, job_id)
                job.status = "ready"
                job.current_stage = "indexed"
                job.completed_at = utcnow()
                db.commit()
                return 1

            service.index_job.side_effect = index_job
            return service

        worker = DocumentIngestionWorker(
            session_factory=self.session_factory,
            chunking_factory=chunking_factory,
            indexing_factory=indexing_factory,
        )

        self.assertTrue(worker.run_once())
        chunking_factory.assert_not_called()

        response = self.client.get("/api/v1/documents/doc-1/ingestion")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "ready")
        self.assertEqual(response.json()["current_stage"], "indexed")
        self.assertFalse(worker.run_once())
