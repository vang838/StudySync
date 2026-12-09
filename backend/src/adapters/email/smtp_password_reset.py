import smtplib
import ssl

from email.message import EmailMessage

from src.ports.password_reset_email import PasswordResetEmailError


class SMTPPasswordResetEmailAdapter:
    def __init__(
        self,
        *,
        host: str,
        port: int,
        username: str,
        password: str,
        sender: str,
    ) -> None:
        self._host = host
        self._port = port
        self._username = username
        self._password = password
        self._sender = sender

    def send_reset_link(self, *, recipient: str, reset_url: str) -> None:
        if not all((self._host, self._username, self._password, self._sender)):
            raise PasswordResetEmailError("SMTP configuration is incomplete.")

        message = EmailMessage()
        message["From"] = self._sender
        message["To"] = recipient
        message["Subject"] = "Reset your StudySync password"
        message.set_content(
            "A password reset was requested for your StudySync account.\n\n"
            f"Reset your password using this link:\n{reset_url}\n\n"
            "This link expires in 30 minutes.\n\n"
            "If you did not request this change, you can ignore this email."
        )

        try:
            with smtplib.SMTP(self._host, self._port, timeout=10) as smtp:
                smtp.ehlo()
                smtp.starttls(context=ssl.create_default_context())
                smtp.ehlo()
                smtp.login(self._username, self._password)
                smtp.send_message(message)
        except (smtplib.SMTPException, OSError) as exc:
            raise PasswordResetEmailError("Password reset email delivery failed.") from exc