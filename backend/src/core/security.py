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


def _session_credential(user_id: int, hashed_password: str) -> str:
    message = f"session-credential:{user_id}:{hashed_password}".encode()
    return hmac.new(_session_secret(), message, hashlib.sha256).hexdigest()


def _session_signature(encoded_payload: str) -> str:
    message = f"session-v2:{encoded_payload}".encode()
    return hmac.new(_session_secret(), message, hashlib.sha256).hexdigest()


def create_session_token(user_id: int, *, password_hash: str) -> str:
    payload = {
        "user_id": user_id,
        "expires_at": int(time.time()) + 60 * 60 * 24 * 7,
        "credential": _session_credential(user_id, password_hash),
        "nonce": secrets.token_hex(16),
    }

    encoded_payload = base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":")).encode()).decode().rstrip("=")

    return f"{encoded_payload}.{_session_signature(encoded_payload)}"


def _decode_session_payload(token: str | None) -> dict | None:
    if not token or len(token) > 2048 or token.count(".") != 1:
        return None

    try:
        encoded_payload, signature = token.split(".", 1)

        if not encoded_payload.isascii():
            return None

        if len(signature) != 64 or any(character not in "0123456789abcdef" for character in signature):
            return None

        if not hmac.compare_digest(signature, _session_signature(encoded_payload)):
            return None

        padding = "=" * (-len(encoded_payload) % 4)
        payload = json.loads(base64.urlsafe_b64decode(encoded_payload + padding))

        if not isinstance(payload, dict):
            return None

        user_id = payload.get("user_id")
        expires_at = payload.get("expires_at")
        credential = payload.get("credential")
        nonce = payload.get("nonce")

        if type(user_id) is not int or not 0 < user_id <= 2147483647:
            return None

        if type(expires_at) is not int or expires_at <= int(time.time()):
            return None

        if not isinstance(credential, str) or len(credential) != 64:
            return None

        if any(character not in "0123456789abcdef" for character in credential):
            return None

        if not isinstance(nonce, str) or len(nonce) != 32:
            return None

        return payload

    except (ValueError, TypeError, UnicodeDecodeError):
        return None


def get_session_user_id(token: str | None) -> int | None:
    payload = _decode_session_payload(token)
    return payload["user_id"] if payload is not None else None


def verify_session_token(token: str | None, user: User) -> bool:
    payload = _decode_session_payload(token)

    if payload is None or payload["user_id"] != user.user_id:
        return False

    expected = _session_credential(user.user_id, user.password_hash)
    return hmac.compare_digest(payload["credential"], expected)


def create_password_reset_token(user: User) -> str:
    payload = {
        "user_id": user.user_id,
        "expires_at": int(time.time()) + _PASSWORD_RESET_TTL_SECONDS,
        "nonce": secrets.token_hex(16),
    }
    encoded = base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":")).encode()).decode().rstrip("=")
    return f"{encoded}.{_password_reset_signature(encoded, user.password_hash)}"


def get_password_reset_user_id(token: str) -> int | None:
    payload = _decode_password_reset_payload(token)
    return payload["user_id"] if payload is not None else None


def verify_password_reset_token(token: str, user: User) -> bool:
    payload = _decode_password_reset_payload(token)
    if payload is None:
        return False
    if payload["user_id"] != user.user_id:
        return False
    if payload["expires_at"] <= int(time.time()):
        return False

    encoded, provided_signature = token.split(".", 1)
    expected_signature = _password_reset_signature(encoded, user.password_hash)
    return hmac.compare_digest(provided_signature, expected_signature)


def _decode_password_reset_payload(token: str) -> dict | None:
    if not token or len(token) > 2048 or token.count(".") != 1:
        return None

    try:
        encoded, signature = token.split(".", 1)
        if len(signature) != 64 or any(character not in "0123456789abcdef" for character in signature):
            return None

        padding = "=" * (-len(encoded) % 4)
        payload = json.loads(base64.urlsafe_b64decode(encoded + padding))

        if not isinstance(payload, dict):
            return None
        if type(payload.get("user_id")) is not int:
            return None
        if type(payload.get("expires_at")) is not int:
            return None
        if not isinstance(payload.get("nonce"), str):
            return None
        if len(payload["nonce"]) != 32:
            return None
        if not 0 < payload["user_id"] <= 2147483647:
            return None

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
