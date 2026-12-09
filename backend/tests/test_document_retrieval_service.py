from unittest import TestCase
from unittest.mock import Mock

from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from src.api.dependencies import get_document_retrieval_service
from src.application.document_retrieval_service import (
    DocumentRetrievalError,
    DocumentRetrievalService,
)
from src.db.base import Base
from src.db.models import (
    DocumentChunkRecord,
    DocumentOwnerRecord,
    DocumentPublicationRecord,
    DocumentRecord,
    DocumentVersionRecord,
    IngestionJobRecord,
    User,
)
from src.ports.embedding import EmbeddingPort
from src.ports.vector_store import VectorSearchResult, VectorStorePort


class TestDocumentRetrievalService(TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite+pysqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )

        Base.metadata.create_all(self.engine)
        self.db = Session(self.engine)
        self.embedding_port = Mock(spec=EmbeddingPort)
        self.vector_store = Mock(spec=VectorStorePort)

        self.embedding_port.embed_query.return_value = [0.1, 0.2, 0.3]
        self.vector_store.search.return_value = []

        self.user = User(
            user_first_name="Ada",
            user_last_name="Lovelace",
            user_email="ada@example.com",
            password_hash="hashed-password",
        )

        self.other_user = User(
            user_first_name="Grace",
            user_last_name="Hopper",
            user_email="grace@example.com",
            password_hash="hashed-password",
        )

        self.db.add_all([self.user, self.other_user])
        self.db.commit()

        self.service = DocumentRetrievalService(
            db=self.db,
            embedding_port=self.embedding_port,
            vector_store=self.vector_store,
            user_id=self.user.user_id,
        )

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def _insert_document(
        self,
        document_id,
        *,
        course_id="cs101",
        owner_id=None,
        published=False,
        publication=False,
    ):
        document = DocumentRecord(
            document_id=document_id,
            course_id=course_id,
            title="Course Notes",
            owner_ref=str(owner_id) if owner_id is not None else None,
            is_published=published,
        )

        version = DocumentVersionRecord(
            version_id=f"version-{document_id}",
            document_id=document_id,
            version_number=1,
            original_filename="notes.pdf",
            declared_media_type="application/pdf",
            detected_media_type="application/pdf",
            file_size_bytes=128,
            file_hash=f"{document_id:0<64}"[:64],
            object_key=f"documents/{document_id}/notes.pdf",
        )

        job = IngestionJobRecord(
            job_id=f"job-{document_id}",
            version_id=version.version_id,
            status="ready",
            current_stage="indexed",
        )

        chunk = DocumentChunkRecord(
            chunk_id=f"chunk-{document_id}",
            job_id=job.job_id,
            chunk_index=0,
            text=f"Verified content for {document_id}.",
            page_start=2,
            section_title="Verified Section",
        )

        self.db.add_all([document, version, job, chunk])
        self.db.flush()

        if owner_id is not None:
            self.db.add(
                DocumentOwnerRecord(
                    document_id=document_id,
                    user_id=owner_id,
                )
            )

        if publication:
            self.db.add(
                DocumentPublicationRecord(
                    document_id=document_id,
                    user_id=owner_id,
                )
            )

        self.db.commit()
        return document

    @staticmethod
    def _match(doc_id, score=0.9, **metadata):
        fields = {
            "document_id": doc_id,
            "version_id": f"version-{doc_id}",
            "chunk_id": f"chunk-{doc_id}",
            "course_id": "cs101",
            "chunk_index": 0,
        }
        fields.update(metadata)

        return VectorSearchResult(
            record_id=f"chunk-{doc_id}",
            score=score,
            metadata=fields,
        )

    def _retrieve(self, **kwargs):
        options = {
            "query": "Explain TCP",
            "course_id": "cs101",
        }
        options.update(kwargs)
        return self.service.retrieve(**options)

    def test_retrieves_ranked_chunks(self):
        self._insert_document("doc1", owner_id=self.user.user_id)
        self._insert_document("doc2", owner_id=self.user.user_id)

        self.vector_store.search.return_value = [
            self._match("doc2", score=0.92),
            self._match("doc1", score=0.84),
        ]

        results = self._retrieve()

        self.assertEqual(
            [result.chunk_id for result in results],
            ["chunk-doc2", "chunk-doc1"],
        )
        self.assertEqual(
            [result.score for result in results],
            [0.92, 0.84],
        )

        self.embedding_port.embed_query.assert_called_once_with("Explain TCP")

        self.vector_store.search.assert_called_once_with(
            query_vector=[0.1, 0.2, 0.3],
            top_k=5,
            metadata_filter={
                "$and": [
                    {"course_id": {"$eq": "cs101"}},
                    {"document_id": {"$in": ["doc1", "doc2"]}},
                ]
            },
        )

    def test_returns_empty_when_no_matches(self):
        self._insert_document("doc1", owner_id=self.user.user_id)

        self.assertEqual(self._retrieve(), [])
        self.vector_store.search.assert_called_once()

    def test_rejects_empty_query(self):
        with self.assertRaises(DocumentRetrievalError):
            self._retrieve(query="   ")

        self.embedding_port.embed_query.assert_not_called()

    def test_rejects_empty_course_id(self):
        with self.assertRaises(DocumentRetrievalError):
            self._retrieve(course_id="   ")

        self.embedding_port.embed_query.assert_not_called()

    def test_rejects_invalid_top_k(self):
        with self.assertRaises(DocumentRetrievalError):
            self._retrieve(top_k=0)

        self.vector_store.search.assert_not_called()

    def test_rejects_empty_document_ids(self):
        with self.assertRaises(DocumentRetrievalError):
            self._retrieve(document_ids=["", "   "])

        self.vector_store.search.assert_not_called()

    def test_filters_by_course_and_document_ids(self):
        self._insert_document("allowed", owner_id=self.user.user_id)
        self._insert_document("private", owner_id=self.other_user.user_id)
        self._insert_document("unselected", owner_id=self.user.user_id)

        self._retrieve(
            document_ids=[
                " allowed ",
                "",
                "private",
                "allowed",
            ]
        )

        self.vector_store.search.assert_called_once_with(
            query_vector=[0.1, 0.2, 0.3],
            top_k=5,
            metadata_filter={
                "$and": [
                    {"course_id": {"$eq": "cs101"}},
                    {"document_id": {"$in": ["allowed"]}},
                ]
            },
        )

    def test_private_other_user_document_is_not_searched(self):
        self._insert_document("private", owner_id=self.other_user.user_id)

        self.assertEqual(self._retrieve(), [])
        self.assertEqual(self._retrieve(document_ids=["private"]), [])

        self.embedding_port.embed_query.assert_not_called()
        self.vector_store.search.assert_not_called()

    def test_private_other_user_document_is_not_returned(self):
        self._insert_document("allowed", owner_id=self.user.user_id)
        self._insert_document("private", owner_id=self.other_user.user_id)

        self.vector_store.search.return_value = [
            self._match("private"),
            self._match("allowed"),
        ]

        results = self._retrieve()

        self.assertEqual(
            [result.chunk_id for result in results],
            ["chunk-allowed"],
        )

    def test_published_document_is_accessible_to_other_user(self):
        self._insert_document(
            "published",
            owner_id=self.other_user.user_id,
            published=True,
        )

        self.vector_store.search.return_value = [self._match("published")]

        self.assertEqual(len(self._retrieve()), 1)

    def test_publication_record_grants_retrieval_access(self):
        self._insert_document(
            "published",
            owner_id=self.other_user.user_id,
            publication=True,
        )

        self.vector_store.search.return_value = [self._match("published")]

        self.assertEqual(len(self._retrieve()), 1)

    def test_excludes_chunks_from_other_courses(self):
        self._insert_document("allowed", owner_id=self.user.user_id)
        self._insert_document(
            "other-course",
            course_id="cs202",
            owner_id=self.user.user_id,
        )

        self.vector_store.search.return_value = [
            self._match("allowed"),
            self._match("other-course"),
        ]

        results = self._retrieve()

        self.assertEqual(
            [result.chunk_id for result in results],
            ["chunk-allowed"],
        )

    def test_rejects_mismatched_vector_metadata(self):
        self._insert_document("allowed", owner_id=self.user.user_id)

        for metadata in (
            {"version_id": "invalid"},
            {"chunk_id": "invalid"},
            {"document_id": "invalid"},
            {"course_id": "cs202"},
        ):
            with self.subTest(metadata=metadata):
                self.vector_store.search.return_value = [
                    self._match("allowed", **metadata),
                ]
                self.assertEqual(self._retrieve(), [])

    def test_returns_persisted_metadata_instead_of_vector_metadata(self):
        self._insert_document("allowed", owner_id=self.user.user_id)

        self.vector_store.search.return_value = [
            self._match(
                "allowed",
                section_title="Unverified Section",
                page_start=99,
            ),
        ]

        results = self._retrieve()

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].metadata["section_title"], "Verified Section")
        self.assertEqual(results[0].metadata["page_start"], 2)
        self.assertEqual(results[0].text, "Verified content for allowed.")

    def test_skips_stale_and_duplicate_chunk_ids(self):
        self._insert_document("allowed", owner_id=self.user.user_id)

        self.vector_store.search.return_value = [
            self._match("deleted"),
            self._match("allowed"),
            self._match("allowed"),
        ]

        results = self._retrieve()

        self.assertEqual(
            [result.chunk_id for result in results],
            ["chunk-allowed"],
        )

    def test_rechecks_authorization_after_vector_search(self):
        document = self._insert_document(
            "published",
            owner_id=self.other_user.user_id,
            published=True,
        )

        def revoke_access(**kwargs):
            document.is_published = False
            self.db.commit()
            return [self._match("published")]

        self.vector_store.search.side_effect = revoke_access

        self.assertEqual(self._retrieve(), [])

    def test_unauthenticated_internal_retrieval_is_public_only(self):
        self._insert_document("private", owner_id=self.user.user_id)
        self._insert_document(
            "published",
            owner_id=self.other_user.user_id,
            published=True,
        )

        self.service = DocumentRetrievalService(
            db=self.db,
            embedding_port=self.embedding_port,
            vector_store=self.vector_store,
        )

        self.vector_store.search.return_value = [
            self._match("private"),
            self._match("published"),
        ]

        results = self._retrieve()

        self.assertEqual(
            [result.chunk_id for result in results],
            ["chunk-published"],
        )

    def test_owner_ref_does_not_grant_authorization(self):
        document = self._insert_document("private")
        document.owner_ref = str(self.user.user_id)
        self.db.commit()

        self.assertEqual(self._retrieve(), [])
        self.vector_store.search.assert_not_called()

    def test_dependency_binds_authenticated_user(self):
        self._insert_document("private", owner_id=self.other_user.user_id)

        self.service = get_document_retrieval_service(
            db=self.db,
            embedding_port=self.embedding_port,
            vector_store=self.vector_store,
            current_user=self.other_user,
        )

        self.vector_store.search.return_value = [self._match("private")]

        self.assertEqual(len(self._retrieve()), 1)
