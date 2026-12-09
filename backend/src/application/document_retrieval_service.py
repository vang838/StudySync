from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.application.document_access_service import DocumentAccessService
from src.db.models import (
    DocumentChunkRecord,
    DocumentRecord,
    DocumentVersionRecord,
    IngestionJobRecord,
)
from src.ports.embedding import EmbeddingPort
from src.ports.vector_store import VectorMetadataValue, VectorStorePort
from src.schemas.retrieval import ChunkRetrievalMetadata


class DocumentRetrievalError(Exception):
    """Base exception for document retrieval failures."""


@dataclass(frozen=True)
class RetrievedChunk:
    chunk_id: str
    text: str
    score: float
    metadata: dict[str, VectorMetadataValue]


class DocumentRetrievalService:
    """Retrieve authorized document chunks relevant to a student's question."""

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
            normalized_document_ids = list(
                dict.fromkeys(document_id.strip() for document_id in document_ids if document_id.strip())
            )

            if not normalized_document_ids:
                raise DocumentRetrievalError("document_ids must contain at least one non-empty document ID")

        statement = select(DocumentRecord.document_id).where(
            DocumentRecord.course_id == course_id,
            DocumentAccessService.readable_condition(self._user_id),
        )

        if normalized_document_ids is not None:
            statement = statement.where(DocumentRecord.document_id.in_(normalized_document_ids))

        allowed_document_ids = list(self._db.scalars(statement.order_by(DocumentRecord.document_id)))

        if not allowed_document_ids:
            return []

        query_vector = self._embedding_port.embed_query(query)

        metadata_filter: dict[str, object] = {
            "$and": [
                {"course_id": {"$eq": course_id}},
                {"document_id": {"$in": allowed_document_ids}},
            ]
        }

        matches = self._vector_store.search(
            query_vector=query_vector,
            top_k=top_k,
            metadata_filter=metadata_filter,
        )

        if not matches:
            return []

        chunk_ids = list(dict.fromkeys(match.record_id for match in matches))

        statement = (
            select(DocumentChunkRecord, DocumentVersionRecord, DocumentRecord)
            .select_from(DocumentChunkRecord)
            .join(IngestionJobRecord, DocumentChunkRecord.job_id == IngestionJobRecord.job_id)
            .join(DocumentVersionRecord, IngestionJobRecord.version_id == DocumentVersionRecord.version_id)
            .join(DocumentRecord, DocumentVersionRecord.document_id == DocumentRecord.document_id)
            .where(
                DocumentChunkRecord.chunk_id.in_(chunk_ids),
                DocumentRecord.course_id == course_id,
                DocumentRecord.document_id.in_(allowed_document_ids),
                DocumentAccessService.readable_condition(self._user_id),
            )
            .execution_options(populate_existing=True)
        )

        chunks_by_id = {
            chunk.chunk_id: (chunk, version, document) for chunk, version, document in self._db.execute(statement)
        }

        results: list[RetrievedChunk] = []
        returned_chunk_ids: set[str] = set()

        for match in matches:
            row = chunks_by_id.get(match.record_id)

            if row is None or match.record_id in returned_chunk_ids:
                continue

            chunk, version, document = row

            expected_metadata = {
                "chunk_id": chunk.chunk_id,
                "version_id": version.version_id,
                "document_id": document.document_id,
                "course_id": document.course_id,
            }

            if any(match.metadata.get(key) != value for key, value in expected_metadata.items()):
                continue

            metadata = ChunkRetrievalMetadata(
                document_id=document.document_id,
                version_id=version.version_id,
                chunk_id=chunk.chunk_id,
                course_id=document.course_id,
                owner_ref=document.owner_ref,
                chunk_index=chunk.chunk_index,
                source_start_index=chunk.source_start_index,
                source_end_index=chunk.source_end_index,
                source_start_label=chunk.source_start_label,
                source_end_label=chunk.source_end_label,
                page_start=chunk.page_start,
                page_end=chunk.page_end,
                section_title=chunk.section_title,
            )

            results.append(
                RetrievedChunk(
                    chunk_id=chunk.chunk_id,
                    text=chunk.text,
                    score=match.score,
                    metadata=metadata.to_vector_metadata(),
                )
            )

            returned_chunk_ids.add(chunk.chunk_id)

            if len(results) >= top_k:
                break

        return results
