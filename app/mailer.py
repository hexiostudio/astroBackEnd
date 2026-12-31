from __future__ import annotations

import logging
import os
import smtplib
import subprocess
from email.message import EmailMessage

from .config import settings

log = logging.getLogger(__name__)


def mail_ready() -> bool:
    cfg = settings()
    return bool(cfg.mail_from and (cfg.smtp_host or os.access(cfg.sendmail_path, os.X_OK)))


def send_mail(to: str, subject: str, text: str) -> None:
    """Runs after the response is sent, so a failure is logged rather than raised."""
    cfg = settings()
    message = EmailMessage()
    message['From'] = f'AstroShuklaJi <{cfg.mail_from}>'
    message['To'] = to
    message['Subject'] = subject
    message.set_content(text)
    try:
        if cfg.smtp_host:
            smtp = smtplib.SMTP_SSL if cfg.smtp_port == 465 else smtplib.SMTP
            with smtp(cfg.smtp_host, cfg.smtp_port, timeout=20) as client:
                if cfg.smtp_port != 465:
                    client.starttls()
                if cfg.smtp_username:
                    client.login(cfg.smtp_username, cfg.smtp_password)
                client.send_message(message)
        else:
            subprocess.run(
                [cfg.sendmail_path, '-t', '-i', '-f', cfg.mail_from],
                input=message.as_bytes(), check=True, timeout=20, capture_output=True,
            )
    except (OSError, smtplib.SMTPException, subprocess.SubprocessError) as exc:
        log.error('Mail not sent: %s', type(exc).__name__)
