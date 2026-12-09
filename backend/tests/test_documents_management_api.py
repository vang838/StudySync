from datetime import datetime, timezone
from unittest import TestCase

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from src.db.base import Base
from src.db.models import (
    DocumentOwnerRecord,
    DocumentPublicationRecord,
    DocumentRecord,
    DocumentVersionRecord,
    IngestionJobRecord,
    User,
)
from src.db.session import get_db

from src.api.dependencies import get_object_storage

from src.main import app
from src.ports.object_storage import ObjectStorageError

from src.core.security import create_session_token


class _FakeStorage:
    def __init__(self, failing_keys: set[str] | None = None):
        self.deleted_keys: list[str] = []
        self.downloaded_keys: list[str] = []
        self._failing_keys = failing_keys or set()

    def upload(self, *, key, fileobj, content_type=None):
        raise NotImplementedError

    def download(self, *, key, fileobj):
        self.downloaded_keys.append(key)
        fileobj.write(b"document-bytes")

    def delete(self, *, key):
        if key in self._failing_keys:
            raise ObjectStorageError("Deletion failure")
        self.deleted_keys.append(key)


class TestDocumentsManagementApi(TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite+pysqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(self.engine)
        self.db = Session(self.engine)
        self.storage = _FakeStorage()

        self.user = User(
            user_first_name="Ada",
            user_last_name="Lovelace",
            user_email="ada@example.com",
            password_hash="hashed-password",
        )
        self.db.add(self.user)
        self.db.commit()

        def _override_get_db():
            try:
                yield self.db
            finally:
                pass

        app.dependency_overrides[get_db] = _override_get_db
        app.dependency_overrides[get_object_storage] = lambda: self.storage

        self.client = TestClient(app)
        self.client.cookies.set(
            "studysync_session", create_session_token(self.user.user_id, password_hash=self.user.password_hash)
        )

    def tearDown(self):
        self.client.close()
        app.dependency_overrides.clear()
        self.db.close()
        self.engine.dispose()

    def _insert_document(
        self,
        *,
        document_id: str,
        course_id: str,
        title: str,
        version_id: str,
        object_key: str,
        is_published: bool = False,
    ):
        document = DocumentRecord(
            document_id=document_id,
            course_id=course_id,
            owner_ref=None,
            title=title,
            is_published=is_published,
        )
        version = DocumentVersionRecord(
            version_id=version_id,
            document_id=document_id,
            version_number=1,
            original_filename=f"{title}.pdf",
            declared_media_type="application/pdf",
            detected_media_type="application/pdf",
            file_size_bytes=128,
            file_hash=f"{document_id:0<64}"[:64],
            content_hash=None,
            object_key=object_key,
            created_at=datetime.now(timezone.utc),
        )
        owner = DocumentOwnerRecord(document_id=document_id, user_id=self.user.user_id)
        self.db.add_all([document, version, owner])
        self.db.commit()

    def test_list_documents(self):
        self._insert_document(
            document_id="doc1",
            course_id="CS101",
            title="Week 1 Notes",
            version_id="ver1",
            object_key="documents/doc1/versions/ver1/original.pdf",
            is_published=True,
        )
        self._insert_document(
            document_id="doc2",
            course_id="CS102",
            title="Week 2 Notes",
            version_id="ver2",
            object_key="documents/doc2/versions/ver2/original.pdf",
            is_published=False,
        )

        response = self.client.get("/api/v1/documents")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(len(body), 1)
        self.assertEqual(body[0]["document_id"], "doc1")
        self.assertTrue(body[0]["is_published"])

    def test_list_documents_with_course_filter(self):
        self._insert_document(
            document_id="doc1",
            course_id="CS101",
            title="Week 1 Notes",
            version_id="ver1",
            object_key="documents/doc1/versions/ver1/original.pdf",
            is_published=False,
        )
        self._insert_document(
            document_id="doc2",
            course_id="CS102",
            title="Week 2 Notes",
            version_id="ver2",
            object_key="documents/doc2/versions/ver2/original.pdf",
            is_published=True,
        )

        response = self.client.get("/api/v1/documents", params={"course_id": "CS101"})
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(len(body), 0)

    def test_list_documents_with_private_included(self):
        self._insert_document(
            document_id="doc1",
            course_id="CS101",
            title="Week 1 Notes",
            version_id="ver1",
            object_key="documents/doc1/versions/ver1/original.pdf",
            is_published=False,
        )
        self._insert_document(
            document_id="doc2",
            course_id="CS102",
            title="Week 2 Notes",
            version_id="ver2",
            object_key="documents/doc2/versions/ver2/original.pdf",
            is_published=True,
        )

        response = self.client.get("/api/v1/documents", params={"published_only": "false"})
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(len(body), 2)
        self.assertEqual({item["document_id"] for item in body}, {"doc1", "doc2"})

    def test_download_document(self):
        self._insert_document(
            document_id="doc1",
            course_id="CS101",
            title="Week 1 Notes",
            version_id="ver1",
            object_key="documents/doc1/versions/ver1/original.pdf",
        )

        response = self.client.get("/api/v1/documents/doc1/download")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, b"document-bytes")
        self.assertIn('attachment; filename="Week 1 Notes.pdf"', response.headers["content-disposition"])

    def test_preview_document(self):
        self._insert_document(
            document_id="doc1",
            course_id="CS101",
            title="Week 1 Notes",
            version_id="ver1",
            object_key="documents/doc1/versions/ver1/original.pdf",
        )

        response = self.client.get("/api/v1/documents/doc1/download", params={"preview": True})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, b"document-bytes")
        self.assertIn('inline; filename="Week 1 Notes.pdf"', response.headers["content-disposition"])

    def _create_other_user(self, email="grace@example.com"):
        user = User(
            user_first_name="Grace",
            user_last_name="Hopper",
            user_email=email,
            password_hash="hashed-password",
        )
        self.db.add(user)
        self.db.commit()
        return user

    def _authenticate_as(self, user):
        self.client.cookies.set(
            "studysync_session", create_session_token(user.user_id, password_hash=user.password_hash)
        )

    def _insert_access_test_document(self, is_published=False):
        self._insert_document(
            document_id="doc1",
            course_id="CS101",
            title="Lecture Notes",
            version_id="ver1",
            object_key="documents/doc1/original.pdf",
            is_published=is_published,
        )

    def test_download_requires_authentication(self):
        self._insert_access_test_document()
        self.client.cookies.clear()

        response = self.client.get("/api/v1/documents/doc1/download")

        self.assertEqual(response.status_code, 401)
        self.assertEqual(self.storage.downloaded_keys, [])

    def test_private_document_denies_non_owner(self):
        self._insert_access_test_document()
        self._authenticate_as(self._create_other_user())

        for preview in (False, True):
            with self.subTest(preview=preview):
                response = self.client.get(
                    "/api/v1/documents/doc1/download",
                    params={"preview": preview},
                )

                self.assertEqual(response.status_code, 404)
                self.assertEqual(response.json()["detail"], "Document was not found.")

        self.assertEqual(self.storage.downloaded_keys, [])

        missing = self.client.get("/api/v1/documents/missing/download")
        self.assertEqual(missing.status_code, 404)
        self.assertEqual(missing.json()["detail"], "Document was not found.")

    def test_published_document_allows_non_owner(self):
        self._insert_access_test_document(is_published=True)
        self._authenticate_as(self._create_other_user())

        response = self.client.get("/api/v1/documents/doc1/download")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, b"document-bytes")

        self.client.cookies.clear()

        response = self.client.get("/api/v1/documents/doc1/download")
        self.assertEqual(response.status_code, 401)

    def test_publication_record_allows_non_owner(self):
        self._insert_access_test_document()

        self.db.add(
            DocumentPublicationRecord(
                document_id="doc1",
                user_id=self.user.user_id,
            )
        )
        self.db.commit()

        self._authenticate_as(self._create_other_user())

        response = self.client.get("/api/v1/documents/doc1/download")

        self.assertEqual(response.status_code, 200)

    def test_unpublishing_revokes_non_owner_access(self):
        self._insert_access_test_document()
        other = self._create_other_user()

        published = self.client.patch(
            "/api/v1/documents/doc1/publish",
            json={"is_published": True},
        )
        self.assertEqual(published.status_code, 200)

        self._authenticate_as(other)

        self.assertEqual(
            self.client.get("/api/v1/documents/doc1/download").status_code,
            200,
        )

        self._authenticate_as(self.user)

        unpublished = self.client.patch(
            "/api/v1/documents/doc1/publish",
            json={"is_published": False},
        )

        self.assertEqual(unpublished.status_code, 200)
        self.assertFalse(unpublished.json()["is_published"])

        self._authenticate_as(other)
        self.storage.downloaded_keys.clear()

        self.assertEqual(
            self.client.get("/api/v1/documents/doc1/download").status_code,
            404,
        )
        self.assertEqual(self.storage.downloaded_keys, [])

    def test_removing_last_publisher_revokes_public_access(self):
        self._insert_access_test_document()
        other = self._create_other_user()

        self.db.add(
            DocumentOwnerRecord(
                document_id="doc1",
                user_id=other.user_id,
            )
        )
        self.db.commit()

        response = self.client.patch(
            "/api/v1/documents/doc1/publish",
            json={"is_published": True},
        )

        self.assertEqual(response.status_code, 200)

        response = self.client.delete("/api/v1/documents/doc1")

        self.assertEqual(response.status_code, 200)
        self.assertFalse(self.db.get(DocumentRecord, "doc1").is_published)
        self.assertEqual(self.storage.deleted_keys, [])

        self.assertEqual(
            self.client.get("/api/v1/documents/doc1/download").status_code,
            404,
        )

        self._authenticate_as(other)

        self.assertEqual(
            self.client.get("/api/v1/documents/doc1/download").status_code,
            200,
        )

    def test_other_publisher_retains_publication(self):
        self._insert_access_test_document()
        other = self._create_other_user()
        visitor = self._create_other_user("visitor@example.com")

        self.db.add(
            DocumentOwnerRecord(
                document_id="doc1",
                user_id=other.user_id,
            )
        )
        self.db.commit()

        self.assertEqual(
            self.client.patch(
                "/api/v1/documents/doc1/publish",
                json={"is_published": True},
            ).status_code,
            200,
        )

        self._authenticate_as(other)

        self.assertEqual(
            self.client.patch(
                "/api/v1/documents/doc1/publish",
                json={"is_published": True},
            ).status_code,
            200,
        )

        self._authenticate_as(self.user)

        self.assertEqual(
            self.client.delete("/api/v1/documents/doc1").status_code,
            200,
        )
        self.assertTrue(self.db.get(DocumentRecord, "doc1").is_published)

        self._authenticate_as(visitor)

        self.assertEqual(
            self.client.get("/api/v1/documents/doc1/download").status_code,
            200,
        )

    def test_publish_document(self):
        self._insert_document(
            document_id="doc1",
            course_id="CS101",
            title="Week 1 Notes",
            version_id="ver1",
            object_key="documents/doc1/versions/ver1/original.pdf",
        )

        response = self.client.patch(
            "/api/v1/documents/doc1/publish",
            json={"is_published": True},
        )
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["document_id"], "doc1")
        self.assertTrue(body["is_published"])
        publication = self.db.scalar(
            select(DocumentPublicationRecord).where(
                DocumentPublicationRecord.document_id == "doc1",
                DocumentPublicationRecord.user_id == self.user.user_id,
            )
        )
        self.assertIsNotNone(publication)
        self.assertTrue(body["is_published_by_current_user"])

    def test_publish_document_not_found(self):
        response = self.client.patch(
            "/api/v1/documents/missing/publish",
            json={"is_published": True},
        )
        self.assertEqual(response.status_code, 404)

    def test_delete_document(self):
        self._insert_document(
            document_id="doc1",
            course_id="CS101",
            title="Week 1 Notes",
            version_id="ver1",
            object_key="documents/doc1/versions/ver1/original.pdf",
        )

        response = self.client.delete("/api/v1/documents/doc1")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertTrue(body["deleted"])
        self.assertEqual(body["storage_cleanup_status"], "complete")

        self.assertIsNone(self.db.get(DocumentRecord, "doc1"))
        self.assertEqual(self.storage.deleted_keys, ["documents/doc1/versions/ver1/original.pdf"])

    def test_delete_document_partial_cleanup(self):
        self.storage = _FakeStorage(failing_keys={"documents/doc1/versions/ver1/original.pdf"})
        app.dependency_overrides[get_object_storage] = lambda: self.storage
        self._insert_document(
            document_id="doc1",
            course_id="CS101",
            title="Week 1 Notes",
            version_id="ver1",
            object_key="documents/doc1/versions/ver1/original.pdf",
        )

        response = self.client.delete("/api/v1/documents/doc1")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["storage_cleanup_status"], "partial")
        self.assertEqual(body["storage_cleanup_failed_keys"], ["documents/doc1/versions/ver1/original.pdf"])
        self.assertIsNone(self.db.get(DocumentRecord, "doc1"))

    def test_delete_document_not_found(self):
        response = self.client.delete("/api/v1/documents/missing")
        self.assertEqual(response.status_code, 404)

    def test_get_document_ingestion_status(self):
        self._insert_document(
            document_id="doc1",
            course_id="CS537",
            title="Lecture Notes",
            version_id="ver1",
            object_key="documents/doc1/versions/ver1/original.pdf",
        )

        self.db.add(
            IngestionJobRecord(
                job_id="job1",
                version_id="ver1",
                status="queued",
                current_stage="uploaded",
                pipeline_version="1",
            )
        )
        self.db.commit()

        response = self.client.get("/api/v1/documents/doc1/ingestion")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["job_id"], "job1")
        self.assertEqual(response.json()["status"], "queued")
        self.assertEqual(response.json()["current_stage"], "uploaded")

        self.client.cookies.clear()
        unauthorized = self.client.get("/api/v1/documents/doc1/ingestion")
        self.assertEqual(unauthorized.status_code, 401)
