import base64
import hashlib
import hmac
import json
import secrets
import time

from pwdlib import PasswordHash

from src.core.config import settings
from src.db.models import User

password_hash = PasswordHash.recommended()

_PASSWORD_RESET_TTL_SECONDS = 30 * 60


def hash_password(password: str) -> str:
    return password_hash.hash(password)


def verify_password(password: str, hashed_password: str) -> bool:
    return password_hash.verify(password, hashed_password)


def create_session_token(user_id: int) -> str:
    payload = json.dumps(
        {"user_id": user_id, "expires_at": int(time.time()) + 60 * 60 * 24 * 7},
        separators=(",", ":"),
    ).encode()
    encoded_payload = base64.urlsafe_b64encode(payload).decode().rstrip("=")
    signature = hmac.new(
        _session_secret(),
        encoded_payload.encode(),
        hashlib.sha256,
    ).hexdigest()
    return f"{encoded_payload}.{signature}"


def get_session_user_id(token: str | None) -> int | None:
    if not token or "." not in token:
        return None
    encoded_payload, provided_signature = token.split(".", 1)
    expected_signature = hmac.new(
        _session_secret(),
        encoded_payload.encode(),
        hashlib.sha256,
    ).hexdigest()
    if not hmac.compare_digest(provided_signature, expected_signature):
        return None
    try:
        padding = "=" * (-len(encoded_payload) % 4)
        payload = json.loads(base64.urlsafe_b64decode(encoded_payload + padding))
        if int(payload["expires_at"]) < int(time.time()):
            return None
        return int(payload["user_id"])
    except (ValueError, KeyError, TypeError, json.JSONDecodeError):
        return None


def create_password_reset_token(user: User) -> str:
    payload = {
        "user_id": user.user_id,
        "expires_at": int(time.time()) + _PASSWORD_RESET_TTL_SECONDS,
        "nonce": secrets.token_hex(16),
    }
    encoded = base64.urlsafe_b64encode(
        json.dumps(payload, separators=(",", ":")).encode()
    ).decode().rstrip("=")
    return f"{encoded}.{_password_reset_signature(encoded, user.password_hash)}"


def get_password_reset_user_id(token: str) -> int | None:
    payload = _decode_password_reset_payload(token)
    return payload["user_id"] if payload is not None else None


def verify_password_reset_token(token: str, user: User) -> bool:
    payload = _decode_password_reset_payload(token)
    if payload is None: return False
    if payload["user_id"] != user.user_id: return False
    if payload["expires_at"] <= int(time.time()): return False

    encoded, provided_signature = token.split(".", 1)
    expected_signature = _password_reset_signature(encoded, user.password_hash)
    return hmac.compare_digest(provided_signature, expected_signature)


def _decode_password_reset_payload(token: str) -> dict | None:
    if not token or len(token) > 2048 or token.count(".") != 1: return None

    try:
        encoded, signature = token.split(".", 1)
        if len(signature) != 64: return None

        padding = "=" * (-len(encoded) % 4)
        payload = json.loads(base64.urlsafe_b64decode(encoded + padding))

        if not isinstance(payload, dict): return None
        if type(payload.get("user_id")) is not int: return None
        if type(payload.get("expires_at")) is not int: return None
        if not isinstance(payload.get("nonce"), str): return None
        if len(payload["nonce"]) != 32: return None
        if payload["user_id"] <= 0: return None

        return payload
    except (ValueError, TypeError, UnicodeDecodeError, json.JSONDecodeError):
        return None


def _password_reset_signature(encoded: str, hashed_password: str) -> str:
    message = f"password-reset:{encoded}:{hashed_password}".encode()
    return hmac.new(_session_secret(), message, hashlib.sha256).hexdigest()


def _session_secret() -> bytes:
    configured_secret = settings.jwt_secret
    if configured_secret:
        return configured_secret.encode()
    if settings.app_env == "development":
        return b"studysync-development-session-secret"
    raise RuntimeError("JWT_SECRET must be configured outside development.")