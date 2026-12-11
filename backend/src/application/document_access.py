from sqlalchemy import or_, select
from sqlalchemy.orm import aliased

from src.db.models import (
    DocumentOwnerRecord,
    DocumentPublicationRecord,
    DocumentRecord,
    DocumentVersionRecord,
    IngestionJobRecord,
)


def document_access_condition(user_id: int):
    """Allow document access through ownership or publication."""
    ownership = (
        select(DocumentOwnerRecord.id)
        .where(
            DocumentOwnerRecord.document_id == DocumentRecord.document_id,
            DocumentOwnerRecord.user_id == user_id,
        )
        .correlate(DocumentRecord)
        .exists()
    )

    publication = (
        select(DocumentPublicationRecord.id)
        .where(DocumentPublicationRecord.document_id == DocumentRecord.document_id)
        .correlate(DocumentRecord)
        .exists()
    )

    return or_(ownership, publication, DocumentRecord.is_published.is_(True))


def accessible_document_scope(*, user_id: int, course_id: str, document_ids: list[str] | None = None):
    """Select the latest document versions accessible to a student."""
    version_candidate = aliased(DocumentVersionRecord)
    job_candidate = aliased(IngestionJobRecord)

    latest_version = (
        select(version_candidate.version_id)
        .where(version_candidate.document_id == DocumentRecord.document_id)
        .order_by(version_candidate.version_number.desc())
        .limit(1)
        .correlate(DocumentRecord)
        .scalar_subquery()
    )

    latest_job = (
        select(job_candidate.job_id)
        .where(job_candidate.version_id == DocumentVersionRecord.version_id)
        .order_by(job_candidate.created_at.desc(), job_candidate.job_id.desc())
        .limit(1)
        .correlate(DocumentVersionRecord)
        .scalar_subquery()
    )

    statement = (
        select(
            DocumentRecord.document_id,
            DocumentVersionRecord.version_id,
            IngestionJobRecord.job_id,
        )
        .join(
            DocumentVersionRecord,
            DocumentVersionRecord.document_id == DocumentRecord.document_id,
        )
        .outerjoin(
            IngestionJobRecord,
            IngestionJobRecord.job_id == latest_job,
        )
        .where(
            DocumentRecord.course_id == course_id,
            DocumentVersionRecord.version_id == latest_version,
            document_access_condition(user_id),
        )
    )

    if document_ids is not None:
        statement = statement.where(DocumentRecord.document_id.in_(document_ids))

    return statement


def ready_document_scope(*, user_id: int, course_id: str, document_ids: list[str] | None = None):
    """Select the latest ready document versions accessible to a student."""
    return accessible_document_scope(
        user_id=user_id,
        course_id=course_id,
        document_ids=document_ids,
    ).where(
        IngestionJobRecord.status == "ready",
        IngestionJobRecord.current_stage == "indexed",
    )
