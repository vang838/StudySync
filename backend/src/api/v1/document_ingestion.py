from fastapi import APIRouter, Body, Depends, HTTPException, status
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from src.api.dependencies import get_current_user
from src.db.models import DocumentOwnerRecord, DocumentVersionRecord, IngestionJobRecord, User, utcnow
from src.db.session import get_db
from src.schemas.contracts import DocumentIngestionStatusResponse

router = APIRouter(prefix="/documents", tags=["documents"])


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
