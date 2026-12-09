from urllib.parse import urlencode, urlsplit, urlunsplit

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.core.security import (
    create_password_reset_token,
    get_password_reset_user_id,
    hash_password,
    verify_password_reset_token,
)
from src.db.models import User
from src.ports.password_reset_email import PasswordResetEmailError, PasswordResetEmailPort


class InvalidPasswordResetTokenError(Exception):
    """Raised when a password reset token is invalid or expired."""


class PasswordRecoveryService:
    def __init__(
        self,
        db: Session,
        email_sender: PasswordResetEmailPort,
        reset_url: str,
        allow_local_http: bool = False,
    ) -> None:
        self._db = db
        self._email_sender = email_sender
        self._reset_url = reset_url
        self._allow_local_http = allow_local_http

    def request_reset(self, email: str) -> None:
        user = self._db.scalar(
            select(User).where(User.user_email == email.strip().lower())
        )
        if user is None: return

        reset_url = self._build_reset_url(create_password_reset_token(user))
        self._email_sender.send_reset_link(
            recipient=user.user_email,
            reset_url=reset_url,
        )

    def reset_password(self, token: str, password: str) -> None:
        user_id = get_password_reset_user_id(token)
        if user_id is None:
            raise InvalidPasswordResetTokenError("Invalid or expired reset link.")

        user = self._db.scalar(
            select(User).where(User.user_id == user_id).with_for_update()
        )
        if user is None or not verify_password_reset_token(token, user):
            raise InvalidPasswordResetTokenError("Invalid or expired reset link.")

        user.password_hash = hash_password(password)
        user.password_needs_update = False
        self._db.commit()

    def _build_reset_url(self, token: str) -> str:
        try:
            parsed = urlsplit(self._reset_url)
            secure = parsed.scheme == "https" and bool(parsed.hostname)
            local = (
                self._allow_local_http
                and parsed.scheme == "http"
                and parsed.hostname in ("localhost", "127.0.0.1")
            )

            if not (secure or local) or parsed.query or parsed.fragment:
                raise ValueError("Invalid reset URL configuration.")

            return urlunsplit((
                parsed.scheme,
                parsed.netloc,
                parsed.path,
                urlencode({"token": token}),
                "",
            ))
        except ValueError as exc:
            raise PasswordResetEmailError("Password reset URL is not configured securely.") from exc