from hashlib import sha256
from unittest import TestCase
from unittest.mock import Mock

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from src.api.dependencies import get_object_storage
from src.api.v1.document_versions import router
from src.core.security import create_session_token
from src.db.base import Base
from src.db.models import DocumentOwnerRecord, DocumentPublicationRecord, DocumentRecord, DocumentVersionRecord, User
from src.db.session import get_db
from src.ports.object_storage import ObjectNotFoundError, ObjectStoragePort, ObjectStorageUnavailableError


class TestDocumentVersionsAPI(TestCase):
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
            db.flush()

            db.add_all(
                [
                    DocumentRecord(
                        document_id="mine",
                        course_id="CS101",
                        title="Homework 3",
                        is_published=False,
                    ),
                    DocumentRecord(
                        document_id="private",
                        course_id="CS101",
                        title="Private notes",
                        is_published=False,
                    ),
                    DocumentRecord(
                        document_id="published",
                        course_id="CS101",
                        title="Published notes",
                        is_published=True,
                    ),
                ]
            )
            db.flush()

            db.add_all(
                [
                    DocumentOwnerRecord(document_id="mine", user_id=1),
                    DocumentOwnerRecord(document_id="private", user_id=2),
                    DocumentOwnerRecord(document_id="published", user_id=2),
                ]
            )

            self._add_version(db, "mine", 1, "HW3.pdf")
            self._add_version(db, "mine", 2, "HW3-revised.pdf")
            self._add_version(db, "private", 1, "private.pdf")
            self._add_version(db, "published", 1, "published.pdf")

            db.commit()

        self.storage = Mock(spec=ObjectStoragePort)

        def download(*, key, fileobj):
            fileobj.write(key.encode())

        self.storage.download.side_effect = download

        app = FastAPI()
        app.include_router(router, prefix="/api/v1")
        app.dependency_overrides[get_db] = self._get_db
        app.dependency_overrides[get_object_storage] = lambda: self.storage

        self.client = TestClient(app)
        self.client.cookies.set("studysync_session", create_session_token(1))

    def tearDown(self):
        self.client.close()
        self.engine.dispose()

    def _get_db(self):
        with self.session_factory() as db:
            yield db

    def _add_version(self, db, document_id, number, filename):
        version_id = f"{document_id}-v{number}"

        db.add(
            DocumentVersionRecord(
                version_id=version_id,
                document_id=document_id,
                version_number=number,
                original_filename=filename,
                detected_media_type="application/pdf",
                file_size_bytes=100,
                file_hash=sha256(version_id.encode()).hexdigest(),
                object_key=f"documents/{document_id}/{version_id}/original.pdf",
            )
        )

    def _url(self, document_id="mine", version_id="mine-v1"):
        return f"/api/v1/documents/{document_id}/versions/{version_id}"

    def test_metadata_resolves_exact_historical_version(self):
        response = self.client.get(self._url())

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertEqual(
            response.json(),
            {
                "document_id": "mine",
                "version_id": "mine-v1",
                "version_number": 1,
                "course_id": "CS101",
                "title": "Homework 3",
                "original_filename": "HW3.pdf",
                "media_type": "application/pdf",
            },
        )
        self.storage.download.assert_not_called()

    def test_download_uses_cited_version_instead_of_latest_version(self):
        for number in (1, 2):
            with self.subTest(version=number):
                version_id = f"mine-v{number}"
                response = self.client.get(f"{self._url('mine', version_id)}/download")

                self.assertEqual(response.status_code, 200)
                self.assertEqual(
                    response.content,
                    f"documents/mine/{version_id}/original.pdf".encode(),
                )
                self.assertEqual(response.headers["content-type"], "application/pdf")
                self.assertEqual(response.headers["cache-control"], "no-store")
                self.assertEqual(response.headers["x-content-type-options"], "nosniff")
                self.assertTrue(response.headers["content-disposition"].startswith("attachment;"))

    def test_missing_or_mismatched_version_never_falls_back(self):
        for version_id in ("missing", "private-v1", "published-v1"):
            for suffix in ("", "/download"):
                with self.subTest(version=version_id, suffix=suffix):
                    response = self.client.get(f"{self._url('mine', version_id)}{suffix}")
                    self.assertEqual(response.status_code, 404)

        self.storage.download.assert_not_called()

    def test_private_document_is_not_accessible_to_non_owner(self):
        for suffix in ("", "/download"):
            response = self.client.get(f"{self._url('private', 'private-v1')}{suffix}")

            self.assertEqual(response.status_code, 404)
            self.assertEqual(response.json()["detail"], "Document version is unavailable.")

        self.storage.download.assert_not_called()

    def test_published_document_is_accessible(self):
        url = self._url("published", "published-v1")

        metadata = self.client.get(url)
        download = self.client.get(f"{url}/download")

        self.assertEqual(metadata.status_code, 200)
        self.assertEqual(metadata.json()["title"], "Published notes")
        self.assertEqual(download.status_code, 200)

    def test_publication_record_grants_access(self):
        with self.session_factory() as db:
            db.add(DocumentPublicationRecord(document_id="private", user_id=2))
            db.commit()

        response = self.client.get(self._url("private", "private-v1"))

        self.assertEqual(response.status_code, 200)

    def test_download_rechecks_revoked_publication(self):
        url = self._url("published", "published-v1")
        self.assertEqual(self.client.get(url).status_code, 200)

        with self.session_factory() as db:
            document = db.get(DocumentRecord, "published")
            document.is_published = False
            db.commit()

        self.assertEqual(self.client.get(f"{url}/download").status_code, 404)
        self.storage.download.assert_not_called()

    def test_authentication_is_required(self):
        self.client.cookies.clear()

        for suffix in ("", "/download"):
            self.assertEqual(self.client.get(f"{self._url()}{suffix}").status_code, 401)

        self.storage.download.assert_not_called()

    def test_storage_failures_are_handled(self):
        for error, expected_status in (
            (ObjectNotFoundError("Missing object"), 404),
            (ObjectStorageUnavailableError("Storage unavailable"), 502),
        ):
            with self.subTest(error=type(error).__name__):
                self.storage.download.side_effect = error

                response = self.client.get(f"{self._url()}/download")

                self.assertEqual(response.status_code, expected_status)

    def test_download_encodes_unicode_filename(self):
        with self.session_factory() as db:
            version = db.get(DocumentVersionRecord, "mine-v1")
            version.original_filename = "Résumé 3.pdf"
            db.commit()

        response = self.client.get(f"{self._url()}/download")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.headers["content-disposition"],
            "attachment; filename*=UTF-8''R%C3%A9sum%C3%A9%203.pdf",
        )
