import smtplib
from email.message import EmailMessage

from .config import settings


def mail_configured() -> bool:
    return bool(settings.smtp_host)


def send_mail(to: str, subject: str, body: str) -> bool:
    if not mail_configured():
        return False
    msg = EmailMessage()
    msg["From"] = settings.smtp_from
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(body)
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as smtp:
        if settings.smtp_use_tls:
            smtp.starttls()
        if settings.smtp_user:
            smtp.login(settings.smtp_user, settings.smtp_password)
        smtp.send_message(msg)
    return True
