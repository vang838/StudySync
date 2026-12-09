from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from src.db.models import (
    DocumentOwnerRecord,
    DocumentPublicationRecord,
    DocumentRecord,
)


class DocumentAccessService:
    """Shared authorization policy for document read operations."""

    @staticmethod
    def published_condition():
        return or_(
            DocumentRecord.is_published.is_(True),
            select(DocumentPublicationRecord.id)
            .where(DocumentPublicationRecord.document_id == DocumentRecord.document_id)
            .correlate(DocumentRecord)
            .exists(),
        )

    @classmethod
    def readable_condition(cls, user_id: int | None):
        published = cls.published_condition()

        if user_id is None:
            return published

        owned = (
            select(DocumentOwnerRecord.id)
            .where(
                DocumentOwnerRecord.document_id == DocumentRecord.document_id,
                DocumentOwnerRecord.user_id == user_id,
            )
            .correlate(DocumentRecord)
            .exists()
        )

        return or_(published, owned)

    @classmethod
    def readable_citation_document_ids(cls, db: Session, user_id: int, citations: list[dict]) -> set[str]:
        document_ids = {
            citation["document_id"]
            for citation in citations
            if citation.get("source_type") == "internal" and isinstance(citation.get("document_id"), str)
        }

        if not document_ids:
            return set()

        return set(
            db.scalars(
                select(DocumentRecord.document_id).where(
                    DocumentRecord.document_id.in_(document_ids),
                    cls.readable_condition(user_id),
                )
            )
        )

    @staticmethod
    def citations_are_readable(citations: list[dict], readable_document_ids: set[str]) -> bool:
        for citation in citations:
            source_type = citation.get("source_type")

            if source_type == "external":
                continue

            document_id = citation.get("document_id")

            if (
                source_type != "internal"
                or not isinstance(document_id, str)
                or document_id not in readable_document_ids
            ):
                return False

        return True
