from typing import Literal

from fastapi import APIRouter, Body, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from src.api.dependencies import get_current_user
from src.application.document_access import accessible_document_scope
from src.db.models import (
    DocumentOwnerRecord,
    DocumentRecord,
    DocumentVersionRecord,
    IngestionJobRecord,
    User,
    utcnow,
)
from src.db.session import get_db
from src.schemas.contracts import DocumentIngestionStatusResponse

router = APIRouter(prefix="/documents", tags=["documents"])


class DocumentContextOption(BaseModel):
    document_id: str
    version_id: str
    course_id: str
    title: str
    original_filename: str
    status: Literal["queued", "processing", "ready", "failed", "unavailable"]


@router.get("/context/options", response_model=list[DocumentContextOption])
def list_document_context_options(
    course_id: str = Query(min_length=1, max_length=128),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[DocumentContextOption]:
    course_id = course_id.strip()

    if not course_id:
        raise HTTPException(status_code=422, detail="Course ID is required.")

    scope = accessible_document_scope(
        user_id=current_user.user_id,
        course_id=course_id,
    ).subquery()

    statement = (
        select(
            DocumentRecord.document_id,
            DocumentVersionRecord.version_id,
            DocumentRecord.title,
            DocumentVersionRecord.original_filename,
            IngestionJobRecord.status,
            IngestionJobRecord.current_stage,
        )
        .select_from(scope)
        .join(DocumentRecord, DocumentRecord.document_id == scope.c.document_id)
        .join(DocumentVersionRecord, DocumentVersionRecord.version_id == scope.c.version_id)
        .outerjoin(IngestionJobRecord, IngestionJobRecord.job_id == scope.c.job_id)
        .order_by(DocumentRecord.title, DocumentRecord.document_id)
    )

    options = []

    for document_id, version_id, title, filename, job_status, stage in db.execute(statement):
        if job_status == "ready" and stage == "indexed":
            option_status = "ready"
        elif job_status in ("queued", "processing", "failed"):
            option_status = job_status
        else:
            option_status = "unavailable"

        options.append(
            DocumentContextOption(
                document_id=document_id,
                version_id=version_id,
                course_id=course_id,
                title=title,
                original_filename=filename,
                status=option_status,
            )
        )

    return options


@router.post(
    "/{document_id}/ingestion/retry",
    response_model=DocumentIngestionStatusResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
def retry_document_ingestion(
    document_id: str,
    job_id: str = Body(..., embed=True, min_length=1, max_length=32),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> DocumentIngestionStatusResponse:
    ownership = select(DocumentOwnerRecord.document_id).where(
        DocumentOwnerRecord.document_id == document_id,
        DocumentOwnerRecord.user_id == current_user.user_id,
    )

    if db.scalar(ownership) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document was not found.")

    latest_job = (
        select(IngestionJobRecord.job_id)
        .join(DocumentVersionRecord, IngestionJobRecord.version_id == DocumentVersionRecord.version_id)
        .where(DocumentVersionRecord.document_id == document_id)
        .order_by(
            DocumentVersionRecord.version_number.desc(),
            IngestionJobRecord.created_at.desc(),
            IngestionJobRecord.job_id.desc(),
        )
        .limit(1)
    )

    latest_job_id = db.scalar(latest_job)

    if latest_job_id is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document ingestion job was not found.",
        )

    if latest_job_id != job_id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The ingestion job has changed. Refresh your documents.",
        )

    result = db.execute(
        update(IngestionJobRecord)
        .where(
            IngestionJobRecord.job_id == job_id,
            IngestionJobRecord.job_id == latest_job.scalar_subquery(),
            IngestionJobRecord.status == "failed",
            ownership.exists(),
        )
        .values(
            status="queued",
            retry_count=0,
            failure_code=None,
            failure_message=None,
            started_at=None,
            completed_at=None,
            updated_at=utcnow(),
        )
        .returning(IngestionJobRecord.current_stage)
        .execution_options(synchronize_session=False)
    ).one_or_none()

    if result is None:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only failed ingestion jobs can be retried. Refresh your documents.",
        )

    response = DocumentIngestionStatusResponse(
        document_id=document_id,
        job_id=job_id,
        status="queued",
        current_stage=result[0],
        retry_count=0,
        failure_code=None,
        completed_at=None,
    )

    db.commit()

    return response
