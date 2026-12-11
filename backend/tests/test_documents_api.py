from unittest import TestCase
from unittest.mock import Mock

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from src.api.dependencies import get_document_ingestion_service, get_object_storage
from src.application.document_ingestion_service import (
    DocumentIngestionResult,
    DocumentIngestionService,
    DuplicateDocumentError,
)
from src.core.security import create_session_token
from src.db.base import Base
from src.db.models import (
    Course,
    DocumentOwnerRecord,
    DocumentPublicationRecord,
    DocumentRecord,
    DocumentVersionRecord,
    User,
    UserCourseSave,
)
from src.db.session import get_db
from src.main import app
from src.ports.object_storage import ObjectStoragePort


class TestDocumentsAPI(TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite+pysqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(self.engine)
        self.db = Session(self.engine)

        self.user = User(
            user_first_name="Ada",
            user_last_name="Lovelace",
            user_email="ada@example.com",
            password_hash="hashed-password",
        )
        self.other_user = User(
            user_first_name="Alan",
            user_last_name="Turing",
            user_email="alan@example.com",
            password_hash="hashed-password",
        )
        self.course = Course(
            course_id="CS537",
            title="Operating Systems",
            subject="Computer Science",
            year=2026,
        )
        self.db.add_all([self.user, self.other_user, self.course])
        self.db.flush()

        self.membership = UserCourseSave(
            user_id=self.user.user_id,
            course_id=self.course.course_id,
            is_archived=False,
        )
        self.db.add(self.membership)
        self.db.commit()

        self.service = Mock(spec=DocumentIngestionService)
        self.storage = Mock(spec=ObjectStoragePort)
        self.storage.download.side_effect = lambda *, key, fileobj: fileobj.write(b"document-bytes")

        def override_get_db():
            yield self.db

        app.dependency_overrides[get_db] = override_get_db
        app.dependency_overrides[get_document_ingestion_service] = lambda: self.service
        app.dependency_overrides[get_object_storage] = lambda: self.storage

        self.client = TestClient(app)
        self._authenticate(self.user.user_id)

    def tearDown(self):
        self.client.close()
        app.dependency_overrides.clear()
        self.db.close()
        self.engine.dispose()

    def _authenticate(self, user_id: int):
        self.client.cookies.set("studysync_session", create_session_token(user_id))

    def _upload_document(self, course_id: str = "CS537"):
        return self.client.post(
            "/api/v1/documents",
            data={"course_id": course_id, "title": "Lecture Notes"},
            files={"file": ("lecture.pdf", b"%PDF-1.7\nStudySync", "application/pdf")},
        )

    def _insert_document(self, is_published: bool = False, has_publication: bool = False):
        document = DocumentRecord(
            document_id="doc123",
            course_id=self.course.course_id,
            title="Lecture Notes",
            is_published=is_published,
        )
        version = DocumentVersionRecord(
            version_id="ver123",
            document_id=document.document_id,
            version_number=1,
            original_filename="lecture.pdf",
            declared_media_type="application/pdf",
            detected_media_type="application/pdf",
            file_size_bytes=14,
            file_hash="a" * 64,
            object_key="documents/doc123/versions/ver123/original.pdf",
        )
        owner = DocumentOwnerRecord(
            document_id=document.document_id,
            user_id=self.user.user_id,
        )

        self.db.add_all([document, version, owner])

        if has_publication:
            self.db.add(
                DocumentPublicationRecord(
                    document_id=document.document_id,
                    user_id=self.user.user_id,
                )
            )

        self.db.commit()

    def test_upload_document(self):
        self.service.ingest.return_value = DocumentIngestionResult(
            document_id="doc123",
            version_id="ver123",
            job_id="job123",
            course_id="CS537",
            title="Lecture Notes",
            original_filename="lecture.pdf",
            file_size_bytes=18,
            status="queued",
        )

        response = self._upload_document()

        self.assertEqual(response.status_code, 202)

        body = response.json()
        self.assertEqual(body["document_id"], "doc123")
        self.assertEqual(body["version_id"], "ver123")
        self.assertEqual(body["job_id"], "job123")
        self.assertEqual(body["status"], "queued")

        self.service.ingest.assert_called_once()
        self.assertEqual(
            self.service.ingest.call_args.kwargs["user_id"],
            self.user.user_id,
        )

    def test_duplicate_document_returns_conflict(self):
        self.service.ingest.side_effect = DuplicateDocumentError(
            "This document has already been uploaded to the course."
        )

        response = self._upload_document()

        self.assertEqual(response.status_code, 409)
        self.assertEqual(
            response.json()["detail"],
            "This document has already been uploaded to the course.",
        )

    def test_upload_to_missing_course_returns_not_found(self):
        response = self._upload_document("MISSING")

        self.assertEqual(response.status_code, 404)
        self.service.ingest.assert_not_called()

    def test_upload_without_course_membership_returns_forbidden(self):
        self._authenticate(self.other_user.user_id)

        response = self._upload_document()

        self.assertEqual(response.status_code, 403)
        self.service.ingest.assert_not_called()

    def test_upload_to_archived_course_returns_forbidden(self):
        self.membership.is_archived = True
        self.db.commit()

        response = self._upload_document()

        self.assertEqual(response.status_code, 403)
        self.service.ingest.assert_not_called()

    def test_unauthenticated_upload_returns_unauthorized(self):
        self.client.cookies.clear()

        response = self._upload_document()

        self.assertEqual(response.status_code, 401)
        self.service.ingest.assert_not_called()

    def test_owner_can_download_private_document(self):
        self._insert_document()

        response = self.client.get("/api/v1/documents/doc123/download")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, b"document-bytes")
        self.storage.download.assert_called_once()

    def test_non_owner_cannot_download_private_document(self):
        self._insert_document()
        self._authenticate(self.other_user.user_id)

        response = self.client.get("/api/v1/documents/doc123/download")

        self.assertEqual(response.status_code, 403)
        self.storage.download.assert_not_called()

    def test_unauthenticated_user_cannot_download_private_document(self):
        self._insert_document()
        self.client.cookies.clear()

        response = self.client.get("/api/v1/documents/doc123/download")

        self.assertEqual(response.status_code, 403)
        self.storage.download.assert_not_called()

    def test_non_owner_cannot_preview_private_document(self):
        self._insert_document()
        self._authenticate(self.other_user.user_id)

        response = self.client.get(
            "/api/v1/documents/doc123/download",
            params={"preview": True},
        )

        self.assertEqual(response.status_code, 403)
        self.storage.download.assert_not_called()

    def test_unauthenticated_user_can_download_published_document(self):
        self._insert_document(is_published=True)
        self.client.cookies.clear()

        response = self.client.get("/api/v1/documents/doc123/download")

        self.assertEqual(response.status_code, 200)
        self.storage.download.assert_called_once()

    def test_non_owner_can_download_document_with_publication(self):
        self._insert_document(has_publication=True)
        self._authenticate(self.other_user.user_id)

        response = self.client.get("/api/v1/documents/doc123/download")

        self.assertEqual(response.status_code, 200)
        self.storage.download.assert_called_once()

    def test_download_missing_document_returns_not_found(self):
        response = self.client.get("/api/v1/documents/missing/download")

        self.assertEqual(response.status_code, 404)
        self.storage.download.assert_not_called()
