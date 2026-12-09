import logging

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from src.adapters.email.smtp_password_reset import SMTPPasswordResetEmailAdapter
from src.api.dependencies import get_current_user
from src.api.password_recovery_limits import enforce_password_recovery_limit
from src.application.password_recovery_service import (
    InvalidPasswordResetTokenError,
    PasswordRecoveryService,
)
from src.core.config import settings
from src.core.security import create_session_token, hash_password, verify_password
from src.db.models import User
from src.db.session import get_db
from src.ports.password_reset_email import PasswordResetEmailError, PasswordResetEmailPort
from src.schemas.contracts import (
    AuthLoginRequest,
    AuthRegisterRequest,
    ForgotPasswordRequest,
    PasswordResetRequest,
)

router = APIRouter(prefix="/auth", tags=["auth"])
logger = logging.getLogger(__name__)

_RESET_REQUEST_MESSAGE = "If an account exists for this email, a password reset link has been sent."


def get_password_reset_sender() -> PasswordResetEmailPort:
    return SMTPPasswordResetEmailAdapter(
        host=settings.smtp_host,
        port=settings.smtp_port,
        username=settings.smtp_username,
        password=settings.smtp_password,
        sender=settings.smtp_from,
    )


@router.post("/forgotpassword")
def forgotpassword(
    payload: ForgotPasswordRequest,
    db: Session = Depends(get_db),
    sender: PasswordResetEmailPort = Depends(get_password_reset_sender),
) -> dict:
    enforce_password_recovery_limit(db, action="forgot", subject=str(payload.email))

    service = PasswordRecoveryService(
        db=db,
        email_sender=sender,
        reset_url=settings.password_reset_url,
        allow_local_http=settings.app_env == "development",
    )

    try:
        service.request_reset(str(payload.email))
    except PasswordResetEmailError:
        logger.exception("Password recovery email could not be delivered.")

    return {"message": _RESET_REQUEST_MESSAGE}


@router.post("/resetpassword")
def resetpassword(payload: PasswordResetRequest, response: Response, db: Session = Depends(get_db)) -> dict:
    enforce_password_recovery_limit(db, action="reset", subject=payload.token)

    service = PasswordRecoveryService(
        db=db,
        email_sender=get_password_reset_sender(),
        reset_url=settings.password_reset_url,
    )

    try:
        service.reset_password(payload.token, payload.password)
    except InvalidPasswordResetTokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired reset link.",
        ) from exc

    response.delete_cookie(key="studysync_session", path="/")
    response.headers["Cache-Control"] = "no-store"

    return {"message": "Password reset successfully."}


@router.post("/login")
def login(payload: AuthLoginRequest, db: Session = Depends(get_db)):
    email = str(payload.email).strip().lower()
    existing_user = db.scalar(select(User).where(User.user_email == email))

    if not existing_user or not verify_password(payload.password, existing_user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

    return {
        "message": "Login successful.",
        "access_token": create_session_token(existing_user.user_id, password_hash=existing_user.password_hash),
        "user": {
            "user_id": existing_user.user_id,
            "public_id": existing_user.public_id,
            "first_name": existing_user.user_first_name,
            "last_name": existing_user.user_last_name,
            "email": existing_user.user_email,
            "password_needs_update": existing_user.password_needs_update,
        },
    }


@router.post("/signup", status_code=status.HTTP_201_CREATED)
def signup(payload: AuthRegisterRequest, db: Session = Depends(get_db)):
    existing_user = db.scalar(select(User).where(User.user_email == payload.email))

    if existing_user:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    hashed_password = hash_password(payload.password)

    new_user = User(
        user_first_name=payload.first_name,
        user_last_name=payload.last_name,
        user_email=payload.email,
        password_hash=hashed_password,
        password_needs_update=False,
    )

    db.add(new_user)
    db.commit()
    db.refresh(new_user)

    return {
        "message": "Account created successfully.",
        "access_token": create_session_token(new_user.user_id, password_hash=new_user.password_hash),
        "user": {
            "user_id": new_user.user_id,
            "public_id": new_user.public_id,
            "first_name": new_user.user_first_name,
            "last_name": new_user.user_last_name,
            "email": new_user.user_email,
            "password_needs_update": new_user.password_needs_update,
        },
    }


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(response: Response) -> None:
    response.delete_cookie(key="studysync_session", path="/")
    response.headers["Cache-Control"] = "no-store"
    response.delete_cookie(key="access_token", path="/")
    response.delete_cookie(key="refresh_token", path="/")


@router.get("/me")
def get_authenticated_user(current_user: User = Depends(get_current_user)) -> dict:
    return {"user_id": current_user.user_id}
