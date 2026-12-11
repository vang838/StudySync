import io

from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from src.api.dependencies import get_current_user, get_object_storage
from src.application.document_access import document_access_condition
from src.db.models import DocumentRecord, DocumentVersionRecord, User
from src.db.session import get_db
from src.ports.object_storage import (
    ObjectNotFoundError,
    ObjectStorageError,
    ObjectStoragePort,
)

router = APIRouter(prefix="/documents", tags=["documents"])


class DocumentVersionResponse(BaseModel):
    document_id: str
    version_id: str
    version_number: int
    course_id: str
    title: str
    original_filename: str
    media_type: str


def _get_accessible_version(
    *,
    db: Session,
    user_id: int,
    document_id: str,
    version_id: str,
) -> tuple[DocumentRecord, DocumentVersionRecord]:
    statement = (
        select(DocumentRecord, DocumentVersionRecord)
        .join(
            DocumentVersionRecord,
            DocumentVersionRecord.document_id == DocumentRecord.document_id,
        )
        .where(
            DocumentRecord.document_id == document_id,
            DocumentVersionRecord.version_id == version_id,
            document_access_condition(user_id),
        )
    )

    row = db.execute(statement).one_or_none()

    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document version is unavailable.",
        )

    return row[0], row[1]


def _media_type(version: DocumentVersionRecord) -> str:
    return version.detected_media_type or version.declared_media_type or "application/octet-stream"


@router.get("/{document_id}/versions/{version_id}", response_model=DocumentVersionResponse)
def get_document_version(
    document_id: str,
    version_id: str,
    response: Response,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> DocumentVersionResponse:
    document, version = _get_accessible_version(
        db=db,
        user_id=current_user.user_id,
        document_id=document_id,
        version_id=version_id,
    )

    response.headers["Cache-Control"] = "no-store"

    return DocumentVersionResponse(
        document_id=document.document_id,
        version_id=version.version_id,
        version_number=version.version_number,
        course_id=document.course_id,
        title=document.title,
        original_filename=version.original_filename,
        media_type=_media_type(version),
    )


@router.get("/{document_id}/versions/{version_id}/download")
def download_document_version(
    document_id: str,
    version_id: str,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    storage: ObjectStoragePort = Depends(get_object_storage),
) -> Response:
    _, version = _get_accessible_version(
        db=db,
        user_id=current_user.user_id,
        document_id=document_id,
        version_id=version_id,
    )

    buffer = io.BytesIO()

    try:
        storage.download(key=version.object_key, fileobj=buffer)
    except ObjectNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document version content is unavailable.",
        ) from exc
    except ObjectStorageError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Document storage could not be reached.",
        ) from exc

    filename = quote(version.original_filename, safe="")

    return Response(
        content=buffer.getvalue(),
        media_type=_media_type(version),
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{filename}",
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )
