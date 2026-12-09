from fastapi import HTTPException, status
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from src.application.password_recovery_rate_limit import (
    RecoveryAction,
    check_password_recovery_limit,
)


def enforce_password_recovery_limit(
    db: Session,
    *,
    action: RecoveryAction,
    subject: str,
) -> None:
    try:
        retry_after = check_password_recovery_limit(db, action=action, subject=subject)
    except SQLAlchemyError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Password recovery is temporarily unavailable.",
            headers={"Cache-Control": "no-store"},
        ) from exc

    if retry_after is not None:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many password recovery attempts. Please try again later.",
            headers={
                "Retry-After": str(retry_after),
                "Cache-Control": "no-store",
            },
        )
