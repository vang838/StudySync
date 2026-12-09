from concurrent.futures import ThreadPoolExecutor
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from src.application.password_recovery_rate_limit import check_password_recovery_limit
from src.db.models import PasswordRecoveryRateLimitRecord


class TestPasswordRecoveryRateLimit(TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)

        self.engine = create_engine(f"sqlite+pysqlite:///{self.directory.name}/rate-limit.sqlite")
        self.addCleanup(self.engine.dispose)

        PasswordRecoveryRateLimitRecord.__table__.create(self.engine)

        self.clock_patch = patch(
            "src.application.password_recovery_rate_limit.time",
            return_value=1000,
        )
        self.clock = self.clock_patch.start()
        self.addCleanup(self.clock_patch.stop)

    def _attempt(self, action, subject):
        with Session(self.engine) as db:
            return check_password_recovery_limit(db, action=action, subject=subject)

    def test_subject_expiration_normalization_and_cleanup(self):
        for email in (
            "ada@example.com",
            "ADA@example.com",
            " ada@example.com ",
        ):
            self.assertIsNone(self._attempt("forgot", email))

        self.assertEqual(
            self._attempt("forgot", "ada@example.com"),
            900,
        )

        with Session(self.engine) as db:
            records = list(
                db.scalars(
                    select(PasswordRecoveryRateLimitRecord).where(
                        PasswordRecoveryRateLimitRecord.scope == "forgot:subject"
                    )
                )
            )

            self.assertEqual(len(records), 1)
            self.assertEqual(len(records[0].subject_key), 64)
            self.assertNotEqual(records[0].subject_key, "ada@example.com")
            old_key = records[0].subject_key

        self.clock.return_value = 1900

        self.assertIsNone(self._attempt("forgot", "grace@example.com"))

        with Session(self.engine) as db:
            self.assertIsNone(
                db.scalar(
                    select(PasswordRecoveryRateLimitRecord.subject_key).where(
                        PasswordRecoveryRateLimitRecord.scope == "forgot:subject",
                        PasswordRecoveryRateLimitRecord.subject_key == old_key,
                    )
                )
            )

        self.assertIsNone(self._attempt("forgot", "ada@example.com"))

    def test_global_forgot_limit_expires(self):
        for index in range(60):
            self.assertIsNone(self._attempt("forgot", f"student{index}@example.com"))

        self.assertEqual(
            self._attempt("forgot", "another@example.com"),
            60,
        )

        self.clock.return_value = 1060

        self.assertIsNone(self._attempt("forgot", "another@example.com"))

    def test_global_reset_limit_and_scope_isolation(self):
        for index in range(120):
            self.assertIsNone(self._attempt("reset", f"invalid-token-{index}"))

        self.assertEqual(
            self._attempt("reset", "another-invalid-token"),
            60,
        )

        self.assertIsNone(self._attempt("forgot", "ada@example.com"))

    def test_rejected_subject_does_not_consume_global_budget(self):
        for _ in range(3):
            self.assertIsNone(self._attempt("forgot", "ada@example.com"))

        for _ in range(65):
            self.assertEqual(
                self._attempt("forgot", "ada@example.com"),
                900,
            )

        self.assertIsNone(self._attempt("forgot", "grace@example.com"))

        with Session(self.engine) as db:
            count = db.scalar(
                select(PasswordRecoveryRateLimitRecord.request_count).where(
                    PasswordRecoveryRateLimitRecord.scope == "forgot:global"
                )
            )

        self.assertEqual(count, 4)

    def test_concurrent_requests_cannot_bypass_subject_limit(self):
        def attempt(_):
            return self._attempt("forgot", "ada@example.com")

        with ThreadPoolExecutor(max_workers=8) as executor:
            results = list(executor.map(attempt, range(12)))

        self.assertEqual(results.count(None), 3)
        self.assertEqual(results.count(900), 9)
