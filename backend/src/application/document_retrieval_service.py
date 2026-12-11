from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.application.document_access import ready_document_scope
from src.db.models import DocumentChunkRecord
from src.ports.embedding import EmbeddingPort
from src.ports.vector_store import VectorMetadataValue, VectorStorePort


class DocumentRetrievalError(Exception):
    """Base exception for document retrieval failures."""


@dataclass(frozen=True)
class RetrievedChunk:
    chunk_id: str
    text: str
    score: float
    metadata: dict[str, VectorMetadataValue]


class DocumentRetrievalService:
    """Retrieve document chunks relevant to a student's question."""

    def __init__(
        self,
        db: Session,
        embedding_port: EmbeddingPort,
        vector_store: VectorStorePort,
        user_id: int | None = None,
    ) -> None:
        self._db = db
        self._embedding_port = embedding_port
        self._vector_store = vector_store
        # None is reserved for trusted internal callers, such as diagnostic scripts.
        self._user_id = user_id

    def retrieve(
        self, *, query: str, course_id: str, document_ids: list[str] | None = None, top_k: int = 5
    ) -> list[RetrievedChunk]:
        query = query.strip()
        course_id = course_id.strip()

        if not query:
            raise DocumentRetrievalError("Retrieval query must not be empty")

        if not course_id:
            raise DocumentRetrievalError("course_id must not be empty")

        if top_k <= 0:
            raise DocumentRetrievalError("top_k must be greater than zero")

        normalized_document_ids: list[str] | None = None

        if document_ids is not None:
            normalized_document_ids = [document_id.strip() for document_id in document_ids if document_id.strip()]

            if not normalized_document_ids:
                raise DocumentRetrievalError("document_ids must contain at least one non-empty document ID")

            normalized_document_ids = list(dict.fromkeys(normalized_document_ids))

        authorized_scope = None
        authorized_version_ids: list[str] | None = None

        if self._user_id is not None:
            authorized_scope = ready_document_scope(
                user_id=self._user_id,
                course_id=course_id,
                document_ids=normalized_document_ids,
            )

            allowed = self._db.execute(authorized_scope).all()

            if not allowed:
                return []

            normalized_document_ids = sorted({row.document_id for row in allowed})
            authorized_version_ids = sorted({row.version_id for row in allowed})

        query_vector = self._embedding_port.embed_query(query)

        filters: list[dict[str, object]] = [
            {"course_id": {"$eq": course_id}},
        ]

        if normalized_document_ids is not None:
            filters.append(
                {
                    "document_id": {"$in": normalized_document_ids},
                }
            )

        if authorized_version_ids is not None:
            filters.append(
                {
                    "version_id": {"$in": authorized_version_ids},
                }
            )

        metadata_filter: dict[str, object] = filters[0] if len(filters) == 1 else {"$and": filters}

        matches = self._vector_store.search(
            query_vector=query_vector,
            top_k=top_k,
            metadata_filter=metadata_filter,
        )

        if not matches:
            return []

        chunk_ids = [match.record_id for match in matches]

        authorized_metadata: dict[str, tuple[str, str]] = {}

        if authorized_scope is not None:
            scope = authorized_scope.subquery()

            rows = self._db.execute(
                select(
                    DocumentChunkRecord,
                    scope.c.document_id,
                    scope.c.version_id,
                )
                .join(scope, scope.c.job_id == DocumentChunkRecord.job_id)
                .where(
                    DocumentChunkRecord.chunk_id.in_(chunk_ids),
                    scope.c.document_id.in_(normalized_document_ids),
                    scope.c.version_id.in_(authorized_version_ids),
                )
            ).all()

            chunks = [row[0] for row in rows]

            authorized_metadata = {row[0].chunk_id: (row.document_id, row.version_id) for row in rows}
        else:
            chunks = list(
                self._db.scalars(select(DocumentChunkRecord).where(DocumentChunkRecord.chunk_id.in_(chunk_ids)))
            )

        chunks_by_id = {chunk.chunk_id: chunk for chunk in chunks}

        results: list[RetrievedChunk] = []

        for match in matches:
            chunk = chunks_by_id.get(match.record_id)

            if chunk is None:
                continue

            if match.metadata.get("course_id") != course_id:
                continue

            if normalized_document_ids is not None and match.metadata.get("document_id") not in normalized_document_ids:
                continue

            if authorized_scope is not None:
                identity = authorized_metadata.get(chunk.chunk_id)

                if identity is None:
                    continue

                document_id, version_id = identity

                if (
                    match.metadata.get("document_id") != document_id
                    or match.metadata.get("version_id") != version_id
                    or match.metadata.get("chunk_id") != chunk.chunk_id
                ):
                    continue

            results.append(
                RetrievedChunk(
                    chunk_id=chunk.chunk_id,
                    text=chunk.text,
                    score=match.score,
                    metadata=match.metadata,
                )
            )

        return results
