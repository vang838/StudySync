import unittest

from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from src.api.v1.auth import get_password_reset_sender
from src.core.config import settings
from src.core.security import hash_password, verify_password
from src.db.base import Base
from src.db.models import User
from src.db.session import get_db
from src.main import app


class _FakePasswordResetSender:
    def __init__(self) -> None:
        self.sent_links: list[tuple[str, str]] = []

    def send_reset_link(self, *, recipient: str, reset_url: str) -> None:
        self.sent_links.append((recipient, reset_url))


class TestAuthAPI(unittest.TestCase):
    def setUp(self):
        self.reset_url_patch = patch.object(
            settings,
            "password_reset_url",
            "https://studysync.example.test/auth/resetpassword",
        )
        self.reset_url_patch.start()

        self.engine = create_engine(
            "sqlite+pysqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )

        Base.metadata.create_all(self.engine)

        self.session_factory = sessionmaker(
            bind=self.engine,
            expire_on_commit=False,
        )
        self.email_sender = _FakePasswordResetSender()

        def override_db():
            with self.session_factory() as db:
                yield db

        app.dependency_overrides[get_db] = override_db
        app.dependency_overrides[get_password_reset_sender] = lambda: self.email_sender
        self.client = TestClient(app)

    def tearDown(self):
        self.client.close()
        app.dependency_overrides.clear()
        self.engine.dispose()
        self.reset_url_patch.stop()

    def _create_user(self) -> None:
        with self.session_factory() as db:
            db.add(
                User(
                    user_first_name="Ada",
                    user_last_name="Lovelace",
                    user_email="ada@example.com",
                    password_hash=hash_password("Old-password-123!"),
                )
            )
            db.commit()

    def _request_reset_token(self) -> str:
        response = self.client.post(
            "/api/v1/auth/forgotpassword",
            json={"email": "ada@example.com"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(self.email_sender.sent_links), 1)

        recipient, url = self.email_sender.sent_links[0]
        self.assertEqual(recipient, "ada@example.com")

        parsed = urlsplit(url)
        self.assertEqual(parsed.scheme, "https")
        self.assertEqual(parsed.netloc, "studysync.example.test")
        self.assertEqual(parsed.path, "/auth/resetpassword")
        self.assertEqual(parsed.fragment, "")

        query = parse_qs(parsed.query)
        self.assertEqual(set(query), {"token"})
        return query["token"][0]

    def test_login_success(self):
        self._create_user()

        response = self.client.post(
            "/api/v1/auth/login",
            json={
                "email": "ada@example.com",
                "password": "Old-password-123!",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["message"], "Login successful.")

    def test_forgotpassword_does_not_disclose_account_existence(self):
        self._create_user()

        existing = self.client.post(
            "/api/v1/auth/forgotpassword",
            json={"email": "ada@example.com"},
        )
        unknown = self.client.post(
            "/api/v1/auth/forgotpassword",
            json={"email": "unknown@example.com"},
        )

        self.assertEqual(existing.status_code, 200)
        self.assertEqual(unknown.status_code, 200)
        self.assertEqual(existing.json(), unknown.json())
        self.assertEqual(len(self.email_sender.sent_links), 1)

    def test_resetpassword_requires_token(self):
        self._create_user()

        response = self.client.post(
            "/api/v1/auth/resetpassword",
            json={
                "email": "ada@example.com",
                "password": "New-password-456!",
            },
        )

        self.assertEqual(response.status_code, 422)

    def test_resetpassword_updates_user_password(self):
        self._create_user()
        token = self._request_reset_token()

        response = self.client.post(
            "/api/v1/auth/resetpassword",
            json={
                "token": token,
                "password": "New-password-456!",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["message"], "Password reset successfully.")

        with self.session_factory() as db:
            user = db.scalar(select(User).where(User.user_email == "ada@example.com"))

        self.assertIsNotNone(user)
        self.assertTrue(verify_password("New-password-456!", user.password_hash))
        self.assertFalse(verify_password("Old-password-123!", user.password_hash))

    def test_reset_token_cannot_be_reused(self):
        self._create_user()
        token = self._request_reset_token()

        first = self.client.post(
            "/api/v1/auth/resetpassword",
            json={"token": token, "password": "New-password-456!"},
        )
        second = self.client.post(
            "/api/v1/auth/resetpassword",
            json={"token": token, "password": "Another-password-789!"},
        )

        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 400)

    def test_reset_token_expires(self):
        self._create_user()

        with patch("src.core.security.time.time", return_value=1000):
            token = self._request_reset_token()

        with patch("src.core.security.time.time", return_value=3000):
            response = self.client.post(
                "/api/v1/auth/resetpassword",
                json={"token": token, "password": "New-password-456!"},
            )

        self.assertEqual(response.status_code, 400)

    def test_modified_reset_token_is_rejected(self):
        self._create_user()
        token = self._request_reset_token()
        replacement = "a" if token[-1] != "a" else "b"
        modified_token = token[:-1] + replacement

        response = self.client.post(
            "/api/v1/auth/resetpassword",
            json={
                "token": modified_token,
                "password": "New-password-456!",
            },
        )

        self.assertEqual(response.status_code, 400)

    def test_invalid_reset_token_is_rejected(self):
        self._create_user()

        response = self.client.post(
            "/api/v1/auth/resetpassword",
            json={
                "token": "invalid-token",
                "password": "New-password-456!",
            },
        )

        self.assertEqual(response.status_code, 400)

    def test_weak_reset_password_is_rejected(self):
        self._create_user()
        token = self._request_reset_token()

        response = self.client.post(
            "/api/v1/auth/resetpassword",
            json={
                "token": token,
                "password": "weakpassword",
            },
        )

        self.assertEqual(response.status_code, 422)

    def test_forgotpassword_enforces_equal_account_limits(self):
        self._create_user()

        with patch(
            "src.application.password_recovery_rate_limit.time",
            return_value=1000,
        ):
            for _ in range(3):
                existing = self.client.post(
                    "/api/v1/auth/forgotpassword",
                    json={"email": "ada@example.com"},
                )
                unknown = self.client.post(
                    "/api/v1/auth/forgotpassword",
                    json={"email": "unknown@example.com"},
                )

                self.assertEqual(existing.status_code, 200)
                self.assertEqual(unknown.status_code, 200)
                self.assertEqual(existing.json(), unknown.json())

            existing = self.client.post(
                "/api/v1/auth/forgotpassword",
                json={"email": "ada@example.com"},
            )
            unknown = self.client.post(
                "/api/v1/auth/forgotpassword",
                json={"email": "unknown@example.com"},
            )

            self.assertEqual(existing.status_code, 429)
            self.assertEqual(unknown.status_code, 429)
            self.assertEqual(existing.json(), unknown.json())
            self.assertEqual(existing.headers["Retry-After"], "900")
            self.assertEqual(unknown.headers["Retry-After"], "900")
            self.assertEqual(len(self.email_sender.sent_links), 3)

    def test_resetpassword_enforces_token_limit(self):
        with patch(
            "src.application.password_recovery_rate_limit.time",
            return_value=1000,
        ):
            payload = {
                "token": "invalid-token",
                "password": "New-password-456!",
            }

            for _ in range(5):
                response = self.client.post("/api/v1/auth/resetpassword", json=payload)
                self.assertEqual(response.status_code, 400)

            response = self.client.post("/api/v1/auth/resetpassword", json=payload)

            self.assertEqual(response.status_code, 429)
            self.assertEqual(response.headers["Retry-After"], "900")

            payload["token"] = "another-invalid-token"

            response = self.client.post("/api/v1/auth/resetpassword", json=payload)
            self.assertEqual(response.status_code, 400)

    def test_rate_limit_database_failure_blocks_recovery(self):
        self._create_user()

        with patch(
            "src.api.password_recovery_limits.check_password_recovery_limit",
            side_effect=SQLAlchemyError("Database unavailable"),
        ):
            response = self.client.post(
                "/api/v1/auth/forgotpassword",
                json={"email": "ada@example.com"},
            )

        self.assertEqual(response.status_code, 503)
        self.assertEqual(self.email_sender.sent_links, [])

    def _login(self, password="Old-password-123!"):
        response = self.client.post(
            "/api/v1/auth/login",
            json={"email": "ada@example.com", "password": password},
        )
        self.assertEqual(response.status_code, 200)
        return response.json()["access_token"]

    def _authenticate(self, token):
        self.client.cookies.clear()
        self.client.cookies.set("studysync_session", token)

    def test_password_reset_invalidates_existing_sessions(self):
        self._create_user()

        sessions = [self._login(), self._login()]
        self.assertNotEqual(*sessions)

        self._authenticate(sessions[0])
        self.assertEqual(self.client.get("/api/v1/auth/me").status_code, 200)

        reset_token = self._request_reset_token()

        response = self.client.post(
            "/api/v1/auth/resetpassword",
            json={"token": reset_token, "password": "New-password-456!"},
        )
        self.assertEqual(response.status_code, 200)

        for index, session in enumerate(sessions):
            with self.subTest(session=index):
                self._authenticate(session)
                self.assertEqual(self.client.get("/api/v1/auth/me").status_code, 401)

        self._authenticate(self._login("New-password-456!"))
        self.assertEqual(self.client.get("/api/v1/auth/me").status_code, 200)

    def test_authenticated_password_change_invalidates_sessions(self):
        self._create_user()
        old_session = self._login()
        self._authenticate(old_session)

        user_id = self.client.get("/api/v1/auth/me").json()["user_id"]

        response = self.client.put(
            f"/api/v1/users/{user_id}",
            json={
                "first_name": "Ada",
                "last_name": "Lovelace",
                "email": "ada@example.com",
                "password": "New-password-456!",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["session_invalidated"])
        self.assertIn("studysync_session=", response.headers["set-cookie"])

        self._authenticate(old_session)
        self.assertEqual(self.client.get("/api/v1/auth/me").status_code, 401)

        self._authenticate(self._login("New-password-456!"))
        self.assertEqual(self.client.get("/api/v1/auth/me").status_code, 200)

    def test_profile_update_preserves_existing_session(self):
        self._create_user()
        self._authenticate(self._login())

        user_id = self.client.get("/api/v1/auth/me").json()["user_id"]

        response = self.client.put(
            f"/api/v1/users/{user_id}",
            json={
                "first_name": "Augusta",
                "last_name": "Lovelace",
                "email": "ada@example.com",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()["session_invalidated"])
        self.assertEqual(self.client.get("/api/v1/auth/me").status_code, 200)

    def test_expired_session_is_rejected(self):
        self._create_user()

        with patch("src.core.security.time.time", return_value=1000):
            session = self._login()

        self._authenticate(session)

        with patch(
            "src.core.security.time.time",
            return_value=1000 + 7 * 24 * 60 * 60,
        ):
            self.assertEqual(self.client.get("/api/v1/auth/me").status_code, 401)

    def test_modified_session_is_rejected(self):
        self._create_user()

        session = self._login()
        replacement = "a" if session[-1] != "a" else "b"

        self._authenticate(session[:-1] + replacement)
        self.assertEqual(self.client.get("/api/v1/auth/me").status_code, 401)

    def test_logout_clears_session_cookie(self):
        self._create_user()
        self._authenticate(self._login())

        response = self.client.post("/api/v1/auth/logout")

        self.assertEqual(response.status_code, 204)
        self.assertEqual(response.content, b"")

        cookies = response.headers.get_list("set-cookie")

        self.assertTrue(any(cookie.startswith("studysync_session=") and "Max-Age=0" in cookie for cookie in cookies))

        self.client.cookies.clear()
        self.assertEqual(self.client.get("/api/v1/auth/me").status_code, 401)

    def test_signup_issues_valid_session(self):
        response = self.client.post(
            "/api/v1/auth/signup",
            json={
                "first_name": "Grace",
                "last_name": "Hopper",
                "email": "grace@example.com",
                "password": "Strong-password-123!",
            },
        )

        self.assertEqual(response.status_code, 201)
        self._authenticate(response.json()["access_token"])

        authenticated = self.client.get("/api/v1/auth/me")
        self.assertEqual(authenticated.status_code, 200)
        self.assertEqual(
            authenticated.json()["user_id"],
            response.json()["user"]["user_id"],
        )


if __name__ == "__main__":
    unittest.main()
