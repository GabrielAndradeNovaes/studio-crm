from __future__ import annotations

import asyncio
import html
import logging
import smtplib
import ssl
from collections import deque
from dataclasses import dataclass
from datetime import datetime
from email.message import EmailMessage
from urllib.parse import urlencode

from app.core.config import get_settings
from app.core.timezone import utcnow

logger = logging.getLogger("app.mailer")


@dataclass(frozen=True)
class EmailMessagePayload:
    to_email: str
    subject: str
    text_body: str
    html_body: str
    sent_at: datetime


_console_outbox: deque[EmailMessagePayload] = deque(maxlen=100)


def get_console_outbox() -> list[EmailMessagePayload]:
    return list(_console_outbox)


def clear_console_outbox() -> None:
    _console_outbox.clear()


def _send_smtp_sync(payload: EmailMessagePayload) -> None:
    settings = get_settings()
    msg = EmailMessage()
    msg["Subject"] = payload.subject
    msg["From"] = settings.SMTP_FROM
    msg["To"] = payload.to_email
    msg.set_content(payload.text_body)
    msg.add_alternative(payload.html_body, subtype="html")

    with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=15) as smtp:
        smtp.ehlo()
        if settings.SMTP_USE_TLS:
            context = ssl.create_default_context()
            smtp.starttls(context=context)
            smtp.ehlo()
        if settings.SMTP_USER and settings.SMTP_PASSWORD:
            smtp.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
        smtp.send_message(msg)


async def send_email(
    *,
    to_email: str,
    subject: str,
    text_body: str,
    html_body: str,
) -> EmailMessagePayload:
    settings = get_settings()
    payload = EmailMessagePayload(
        to_email=to_email.strip().lower(),
        subject=subject,
        text_body=text_body,
        html_body=html_body,
        sent_at=utcnow(),
    )

    if settings.MAIL_PROVIDER == "smtp":
        await asyncio.to_thread(_send_smtp_sync, payload)
        logger.info(
            "E-mail transacional enviado via SMTP",
            extra={"to_email": payload.to_email, "subject": payload.subject},
        )
    else:
        _console_outbox.append(payload)
        logger.info(
            "[MAIL_PROVIDER=console] Para=%s | Assunto=%s\n%s",
            payload.to_email,
            payload.subject,
            payload.text_body,
        )

    return payload


async def send_password_reset_email(
    *,
    to_email: str,
    user_name: str,
    raw_token: str,
) -> str:
    settings = get_settings()
    base_url = settings.FRONTEND_BASE_URL.rstrip("/")
    query = urlencode({"token": raw_token})
    reset_url = f"{base_url}/redefinir-senha?{query}"
    ttl = settings.PASSWORD_RESET_EXPIRE_MINUTES
    safe_name = html.escape(user_name.strip() or "usuário")
    safe_url = html.escape(reset_url, quote=True)

    subject = "Redefinição de senha — Studio Flow SaaS"
    text_body = (
        f"Olá, {user_name}!\n\n"
        f"Recebemos uma solicitação para redefinir a senha da sua conta.\n"
        f"Acesse o link seguro abaixo (válido por {ttl} minutos e de uso único):\n\n"
        f"{reset_url}\n\n"
        f"Se você não solicitou esta alteração, ignore este e-mail com segurança."
    )
    html_body = (
        f"<div style='font-family:sans-serif;max-width:560px;color:#0f172a'>"
        f"<h2>Redefinição de senha</h2>"
        f"<p>Olá, <strong>{safe_name}</strong>!</p>"
        f"<p>Recebemos uma solicitação para redefinir a senha da sua conta no Studio Flow.</p>"
        f"<p><a href='{safe_url}' style='display:inline-block;padding:12px 20px;"
        f"background:#0f172a;color:#ffffff;text-decoration:none;border-radius:6px;font-weight:600'>"
        f"Criar nova senha</a></p>"
        f"<p style='font-size:12px;color:#475569'>Este link é de uso único e expira em {ttl} minutos.</p>"
        f"</div>"
    )
    await send_email(
        to_email=to_email,
        subject=subject,
        text_body=text_body,
        html_body=html_body,
    )
    return reset_url


async def safe_send_password_reset_email(
    *,
    to_email: str,
    user_name: str,
    raw_token: str,
) -> None:
    try:
        await send_password_reset_email(
            to_email=to_email,
            user_name=user_name,
            raw_token=raw_token,
        )
    except Exception:
        logger.exception(
            "Falha ao enviar e-mail de redefinição de senha em background",
            extra={"to_email": to_email},
        )


async def send_studio_invitation_email(
    *,
    to_email: str,
    invited_name: str,
    studio_name: str,
    role_label: str,
    raw_token: str,
    expires_days: int = 7,
) -> str:
    settings = get_settings()
    base_url = settings.FRONTEND_BASE_URL.rstrip("/")
    query = urlencode({"token": raw_token})
    accept_url = f"{base_url}/aceitar-convite?{query}"
    safe_name = html.escape(invited_name.strip() or "profissional")
    safe_studio = html.escape(studio_name.strip())
    safe_role = html.escape(role_label.strip())
    safe_url = html.escape(accept_url, quote=True)

    subject = f"Convite para integrar a equipe — {studio_name}"
    text_body = (
        f"Olá, {invited_name}!\n\n"
        f"O estúdio '{studio_name}' convidou você para atuar com o perfil {role_label} no Studio Flow.\n"
        f"Para revisar e aceitar o convite (válido por {expires_days} dias), acesse:\n\n"
        f"{accept_url}\n\n"
        f"Caso não reconheça este convite, basta ignorar esta mensagem."
    )
    html_body = (
        f"<div style='font-family:sans-serif;max-width:560px;color:#0f172a'>"
        f"<h2>Convite de equipe — {safe_studio}</h2>"
        f"<p>Olá, <strong>{safe_name}</strong>!</p>"
        f"<p>Você foi convidado(a) para integrar o estúdio <strong>{safe_studio}</strong> "
        f"com perfil <strong>{safe_role}</strong>.</p>"
        f"<p><a href='{safe_url}' style='display:inline-block;padding:12px 20px;"
        f"background:#0f172a;color:#ffffff;text-decoration:none;border-radius:6px;font-weight:600'>"
        f"Revisar e aceitar convite</a></p>"
        f"<p style='font-size:12px;color:#475569'>Este convite é individual e expira em {expires_days} dias.</p>"
        f"</div>"
    )
    await send_email(
        to_email=to_email,
        subject=subject,
        text_body=text_body,
        html_body=html_body,
    )
    return accept_url


async def safe_send_studio_invitation_email(
    *,
    to_email: str,
    invited_name: str,
    studio_name: str,
    role_label: str,
    raw_token: str,
    expires_days: int = 7,
) -> None:
    try:
        await send_studio_invitation_email(
            to_email=to_email,
            invited_name=invited_name,
            studio_name=studio_name,
            role_label=role_label,
            raw_token=raw_token,
            expires_days=expires_days,
        )
    except Exception:
        logger.exception(
            "Falha ao enviar e-mail de convite de equipe em background",
            extra={"to_email": to_email, "studio_name": studio_name},
        )
