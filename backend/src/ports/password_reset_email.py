from typing import Protocol


class PasswordResetEmailError(Exception):
    """Raised when a password recovery email cannot be delivered."""


class PasswordResetEmailPort(Protocol):
    def send_reset_link(self, *, recipient: str, reset_url: str) -> None:
        """Deliver a password recovery link to the account owner."""