import hashlib
import hmac

from time import time
from typing import Literal

from sqlalchemy import case, delete, or_, select
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from src.core.config import settings
from src.db.models import PasswordRecoveryRateLimitRecord

RecoveryAction = Literal["forgot", "reset"]

_LIMITS = {
    "forgot": ((60, 60), (3, 900)),
    "reset": ((120, 60), (5, 900)),
}


def _subject_key(scope: str, subject: str) -> str:
    secret = settings.jwt_secret

    if not secret:
        if settings.app_env != "development":
            raise RuntimeError("JWT_SECRET must be configured outside development.")

        secret = "studysync-development-recovery-rate-limit"

    return hmac.new(
        secret.encode(),
        f"password-recovery:{scope}:{subject}".encode(),
        hashlib.sha256,
    ).hexdigest()


def _consume(
    db: Session,
    *,
    scope: str,
    subject_key: str,
    limit: int,
    window: int,
    now: int,
) -> int | None:
    table = PasswordRecoveryRateLimitRecord.__table__
    dialect = db.get_bind().dialect.name

    if dialect == "postgresql":
        insert = postgresql_insert
    elif dialect == "sqlite":
        insert = sqlite_insert
    else:
        raise RuntimeError(f"Unsupported rate-limit database: {dialect}")

    expired = table.c.expires_at <= now

    statement = insert(table).values(
        scope=scope,
        subject_key=subject_key,
        request_count=1,
        expires_at=now + window,
    )

    statement = statement.on_conflict_do_update(
        index_elements=[table.c.scope, table.c.subject_key],
        set_={
            "request_count": case(
                (expired, 1),
                else_=table.c.request_count + 1,
            ),
            "expires_at": case(
                (expired, now + window),
                else_=table.c.expires_at,
            ),
        },
        where=or_(expired, table.c.request_count < limit),
    ).returning(table.c.expires_at)

    if db.execute(statement).scalar_one_or_none() is not None:
        return None

    expires_at = db.execute(
        select(table.c.expires_at).where(
            table.c.scope == scope,
            table.c.subject_key == subject_key,
        )
    ).scalar_one()

    return max(1, expires_at - now)


def check_password_recovery_limit(
    db: Session,
    *,
    action: RecoveryAction,
    subject: str,
) -> int | None:
    """Consume an allowed recovery attempt or return retry seconds."""
    if action not in _LIMITS:
        raise ValueError("Unsupported password recovery action.")

    global_limit, subject_limit = _LIMITS[action]
    global_scope = f"{action}:global"
    subject_scope = f"{action}:subject"
    now = int(time())

    normalized_subject = subject.strip().lower() if action == "forgot" else subject
    subject_key = _subject_key(subject_scope, normalized_subject)

    try:
        retry_after = _consume(
            db,
            scope=global_scope,
            subject_key="-",
            limit=global_limit[0],
            window=global_limit[1],
            now=now,
        )

        if retry_after is not None:
            db.rollback()
            return retry_after

        table = PasswordRecoveryRateLimitRecord.__table__

        db.execute(
            delete(table).where(
                table.c.scope == subject_scope,
                table.c.expires_at <= now,
            )
        )

        retry_after = _consume(
            db,
            scope=subject_scope,
            subject_key=subject_key,
            limit=subject_limit[0],
            window=subject_limit[1],
            now=now,
        )

        if retry_after is not None:
            db.rollback()
            return retry_after

        # Persist the attempt before SMTP or password updates.
        db.commit()
        return None

    except Exception:
        db.rollback()
        raise
