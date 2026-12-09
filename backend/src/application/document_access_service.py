from sqlalchemy import or_, select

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
