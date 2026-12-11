from datetime import timedelta
from hashlib import sha256
from unittest import TestCase
from unittest.mock import Mock

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from src.api.dependencies import get_document_retrieval_service
from src.application.document_retrieval_service import DocumentRetrievalService
from src.db.base import Base
from src.db.models import (
    DocumentChunkRecord,
    DocumentOwnerRecord,
    DocumentPublicationRecord,
    DocumentRecord,
    DocumentVersionRecord,
    IngestionJobRecord,
    User,
    utcnow,
)
from src.ports.embedding import EmbeddingPort
from src.ports.vector_store import VectorSearchResult, VectorStorePort


class TestDocumentRetrievalAccess(TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite+pysqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(self.engine)

        self.db = Session(self.engine)
        self.embedding = Mock(spec=EmbeddingPort)
        self.vector_store = Mock(spec=VectorStorePort)
        self.embedding.embed_query.return_value = [0.1, 0.2, 0.3]

        self.db.add_all(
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
        self.db.flush()

        self.matches = []

        self._add_document("mine", owner_id=1)
        self._add_document("private", owner_id=2)
        self._add_document("published", owner_id=2, published=True)
        self._add_document("publication", owner_id=2)
        self._add_document("pending", owner_id=1, job_status="processing")
        self._add_document("failed", owner_id=1, job_status="failed")
        self._add_document("other-course", owner_id=1, course_id="CS202")

        self.db.add(
            DocumentPublicationRecord(
                document_id="publication",
                user_id=2,
            )
        )

        self.db.commit()

        self.vector_store.search.return_value = list(self.matches)

        self.service = DocumentRetrievalService(
            db=self.db,
            embedding_port=self.embedding,
            vector_store=self.vector_store,
            user_id=1,
        )

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def _add_document(
        self,
        document_id,
        *,
        owner_id,
        course_id="CS101",
        published=False,
        job_status="ready",
    ):
        self.db.add(
            DocumentRecord(
                document_id=document_id,
                course_id=course_id,
                owner_ref=str(owner_id),
                title=document_id,
                is_published=published,
            )
        )
        self.db.flush()

        self.db.add(
            DocumentOwnerRecord(
                document_id=document_id,
                user_id=owner_id,
            )
        )

        self._add_version(
            document_id,
            course_id=course_id,
            version_number=1,
            job_status=job_status,
        )

    def _add_version(
        self,
        document_id,
        *,
        course_id="CS101",
        version_number=1,
        job_status="ready",
    ):
        version_id = f"{document_id}-v{version_number}"
        job_id = f"{version_id}-job"
        chunk_id = f"{version_id}-chunk"

        self.db.add(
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
        self.db.flush()

        self.db.add(
            IngestionJobRecord(
                job_id=job_id,
                version_id=version_id,
                status=job_status,
                current_stage="indexed" if job_status == "ready" else "chunked",
                pipeline_version="1",
            )
        )
        self.db.flush()

        self.db.add(
            DocumentChunkRecord(
                chunk_id=chunk_id,
                job_id=job_id,
                chunk_index=0,
                text=f"Content from {document_id}, version {version_number}.",
            )
        )

        self.matches.append(
            VectorSearchResult(
                record_id=chunk_id,
                score=0.9,
                metadata={
                    "document_id": document_id,
                    "version_id": version_id,
                    "chunk_id": chunk_id,
                    "course_id": course_id,
                    "chunk_index": 0,
                },
            )
        )

    def _retrieve(self, document_ids=None):
        return self.service.retrieve(
            query="Explain the course material.",
            course_id="CS101",
            document_ids=document_ids,
            top_k=20,
        )

    def test_course_retrieval_includes_only_authorized_ready_documents(self):
        results = self._retrieve()

        self.assertEqual(
            {result.metadata["document_id"] for result in results},
            {"mine", "published", "publication"},
        )

        self.vector_store.search.assert_called_once_with(
            query_vector=[0.1, 0.2, 0.3],
            top_k=20,
            metadata_filter={
                "$and": [
                    {"course_id": {"$eq": "CS101"}},
                    {
                        "document_id": {
                            "$in": ["mine", "publication", "published"],
                        }
                    },
                    {
                        "version_id": {
                            "$in": [
                                "mine-v1",
                                "publication-v1",
                                "published-v1",
                            ],
                        }
                    },
                ],
            },
        )

    def test_explicit_selection_cannot_expand_authorized_scope(self):
        results = self._retrieve(
            document_ids=["mine", "private", "failed"],
        )

        self.assertEqual(
            [result.metadata["document_id"] for result in results],
            ["mine"],
        )

        metadata_filter = self.vector_store.search.call_args.kwargs["metadata_filter"]

        self.assertIn(
            {"document_id": {"$in": ["mine"]}},
            metadata_filter["$and"],
        )

    def test_unauthorized_or_unready_selection_skips_provider_requests(self):
        results = self._retrieve(
            document_ids=["private", "pending", "failed", "other-course"],
        )

        self.assertEqual(results, [])
        self.embedding.embed_query.assert_not_called()
        self.vector_store.search.assert_not_called()

    def test_shared_ownership_grants_document_access(self):
        self.db.add(
            DocumentOwnerRecord(
                document_id="private",
                user_id=1,
            )
        )
        self.db.commit()

        results = self._retrieve(document_ids=["private"])

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].metadata["document_id"], "private")

    def test_superseded_document_versions_are_excluded(self):
        self._add_version("mine", version_number=2)
        self.db.commit()

        self.vector_store.search.return_value = list(self.matches)

        results = self._retrieve(document_ids=["mine"])

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].metadata["version_id"], "mine-v2")

    def test_pending_latest_version_does_not_fall_back_to_older_version(self):
        self._add_version(
            "mine",
            version_number=2,
            job_status="queued",
        )
        self.db.commit()

        results = self._retrieve(document_ids=["mine"])

        self.assertEqual(results, [])
        self.embedding.embed_query.assert_not_called()
        self.vector_store.search.assert_not_called()

    def test_failed_latest_job_does_not_fall_back_to_older_job(self):
        self.db.add(
            IngestionJobRecord(
                job_id="mine-reprocessing-job",
                version_id="mine-v1",
                status="failed",
                current_stage="chunked",
                pipeline_version="1",
                created_at=utcnow() + timedelta(seconds=1),
            )
        )
        self.db.commit()

        results = self._retrieve(document_ids=["mine"])

        self.assertEqual(results, [])
        self.vector_store.search.assert_not_called()

    def test_rejects_private_chunk_with_forged_vector_metadata(self):
        self.vector_store.search.return_value = [
            VectorSearchResult(
                record_id="private-v1-chunk",
                score=0.99,
                metadata={
                    "document_id": "mine",
                    "version_id": "mine-v1",
                    "chunk_id": "private-v1-chunk",
                    "course_id": "CS101",
                    "chunk_index": 0,
                },
            ),
        ]

        self.assertEqual(
            self._retrieve(document_ids=["mine"]),
            [],
        )

    def test_rechecks_ownership_after_vector_search(self):
        def search(**kwargs):
            owner = self.db.scalar(
                select(DocumentOwnerRecord).where(
                    DocumentOwnerRecord.document_id == "mine",
                    DocumentOwnerRecord.user_id == 1,
                )
            )

            self.db.delete(owner)
            self.db.commit()

            return list(self.matches)

        self.vector_store.search.side_effect = search

        results = self._retrieve(document_ids=["mine"])

        self.assertEqual(results, [])

    def test_api_dependency_applies_authenticated_user_scope(self):
        service = get_document_retrieval_service(
            db=self.db,
            current_user=self.db.get(User, 2),
            embedding_port=self.embedding,
            vector_store=self.vector_store,
        )

        results = service.retrieve(
            query="Explain the course material.",
            course_id="CS101",
            top_k=20,
        )

        self.assertEqual(
            {result.metadata["document_id"] for result in results},
            {"private", "published", "publication"},
        )
