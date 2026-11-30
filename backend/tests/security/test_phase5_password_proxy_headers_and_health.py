from __future__ import annotations

from datetime import timedelta
from urllib.parse import parse_qs, urlparse

import pytest
import sqlalchemy as sa
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.requests import Request

from app.core.audit import AuditLog
from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.core.enums import AuditAction
from app.core.mailer import clear_console_outbox, get_console_outbox
from app.core.rate_limit import get_client_ip, rate_limiter
from app.core.security import hash_refresh_token
from app.core.timezone import utcnow
from app.domains.core.auth.models import PasswordResetToken
from app.main import create_app


def _make_mock_request(peer_ip: str, headers: list[tuple[bytes, bytes]]) -> Request:
    scope = {
        "type": "http",
        "method": "GET",
        "path": "/",
        "headers": headers,
        "client": (peer_ip, 51234),
    }
    return Request(scope)


@pytest.mark.asyncio
async def test_forgot_reset_and_change_password_full_security_lifecycle(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    clear_console_outbox()
    rate_limiter.reset()

    # 1. Cria estúdio e proprietária
    onboard_res = await client.post(
        "/api/v1/studios/onboarding",
        json={
            "studio_name": "Obsidian Piercing Studio",
            "owner_name": "Helena Duarte",
            "owner_email": "helena@obsidian.com.br",
            "owner_password": "InitialPass!2026",
        },
    )
    assert onboard_res.status_code == 201
    studio_id = onboard_res.json()["id"]

    # Faz login em duas sessões independentes para validar revogação de refresh_tokens
    settings = get_settings()
    login_1 = await client.post(
        "/api/v1/auth/login",
        json={"email": "helena@obsidian.com.br", "password": "InitialPass!2026"},
    )
    assert login_1.status_code == 200
    cookie_session_1 = login_1.cookies.get(settings.REFRESH_COOKIE_NAME)
    assert cookie_session_1 is not None

    client.cookies.clear()
    login_2 = await client.post(
        "/api/v1/auth/login",
        json={"email": "helena@obsidian.com.br", "password": "InitialPass!2026"},
    )
    assert login_2.status_code == 200
    cookie_session_2 = login_2.cookies.get(settings.REFRESH_COOKIE_NAME)
    assert cookie_session_2 is not None

    # 2. Forgot-password com e-mail inexistente -> mesma mensagem 200 OK (anti-enumeração), 0 e-mails enviados
    unknown_res = await client.post(
        "/api/v1/auth/forgot-password",
        json={"email": "inexistente@obsidian.com.br"},
    )
    assert unknown_res.status_code == 200
    generic_msg = unknown_res.json()["message"]
    assert len(get_console_outbox()) == 0

    # 3. Primeira solicitação legítima -> gera token 1; segunda solicitação -> invalida token 1 e emite token 2
    valid_res_1 = await client.post(
        "/api/v1/auth/forgot-password",
        json={"email": "helena@obsidian.com.br"},
    )
    assert valid_res_1.status_code == 200
    assert valid_res_1.json()["message"] == generic_msg
    assert len(get_console_outbox()) == 1
    first_email = get_console_outbox()[0]

    valid_res_2 = await client.post(
        "/api/v1/auth/forgot-password",
        json={"email": "helena@obsidian.com.br"},
    )
    assert valid_res_2.status_code == 200
    assert len(get_console_outbox()) == 2
    second_email = get_console_outbox()[1]

    def _extract_token(text_body: str) -> str:
        for line in text_body.splitlines():
            if "/redefinir-senha?" in line:
                parsed = urlparse(line.strip())
                return parse_qs(parsed.query)["token"][0]
        raise AssertionError("Link de reset não encontrado no e-mail.")

    superseded_token = _extract_token(first_email.text_body)
    active_token = _extract_token(second_email.text_body)
    assert superseded_token != active_token

    # Garante que o banco só guardou SHA-256 (nunca o token em texto puro)
    stored_hashes = (
        await db_session.execute(sa.select(PasswordResetToken.token_hash))
    ).scalars().all()
    assert active_token not in stored_hashes
    assert hash_refresh_token(active_token) in stored_hashes

    # Token anterior invalidado deve falhar
    old_tok_res = await client.post(
        "/api/v1/auth/reset-password",
        json={"token": superseded_token, "new_password": "NewStrongPass!99"},
    )
    assert old_tok_res.status_code == 422
    assert old_tok_res.json()["code"] == "INVALID_OR_EXPIRED_RESET_TOKEN"

    # Senha fraca sem números deve ser rejeitada
    weak_res = await client.post(
        "/api/v1/auth/reset-password",
        json={"token": active_token, "new_password": "apenasletraslonga"},
    )
    assert weak_res.status_code == 422

    # 4. Reset válido com active_token -> atualiza senha, marca uso único e revoga TODAS as sessões anteriores
    reset_ok = await client.post(
        "/api/v1/auth/reset-password",
        json={"token": active_token, "new_password": "NewStrongPass!99"},
    )
    assert reset_ok.status_code == 200

    # Tentativa de reutilizar o mesmo token -> bloqueado
    reuse_res = await client.post(
        "/api/v1/auth/reset-password",
        json={"token": active_token, "new_password": "AnotherPass!88"},
    )
    assert reuse_res.status_code == 422
    assert reuse_res.json()["code"] == "INVALID_OR_EXPIRED_RESET_TOKEN"

    # Verifica que ambas as sessões anteriores (refresh cookies 1 e 2) foram revogadas
    for stale_cookie in (cookie_session_1, cookie_session_2):
        client.cookies.clear()
        client.cookies.set(settings.REFRESH_COOKIE_NAME, stale_cookie)
        ref_res = await client.post("/api/v1/auth/refresh")
        assert ref_res.status_code == 401

    # Verifica teste explícito de expiração por TTL (30 min)
    await client.post(
        "/api/v1/auth/forgot-password",
        json={"email": "helena@obsidian.com.br"},
    )
    expired_raw_token = _extract_token(get_console_outbox()[-1].text_body)
    await db_session.execute(
        sa.update(PasswordResetToken)
        .where(PasswordResetToken.token_hash == hash_refresh_token(expired_raw_token))
        .values(expires_at=utcnow() - timedelta(minutes=1))
    )
    await db_session.commit()

    exp_res = await client.post(
        "/api/v1/auth/reset-password",
        json={"token": expired_raw_token, "new_password": "ExpiredAttempt!22"},
    )
    assert exp_res.status_code == 422
    assert exp_res.json()["code"] == "INVALID_OR_EXPIRED_RESET_TOKEN"

    # 5. Faz login com a nova senha em 2 dispositivos e testa change-password logado
    client.cookies.clear()
    dev_a_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "helena@obsidian.com.br", "password": "NewStrongPass!99"},
    )
    assert dev_a_login.status_code == 200
    dev_a_cookie = dev_a_login.cookies.get(settings.REFRESH_COOKIE_NAME)
    assert dev_a_cookie is not None

    client.cookies.clear()
    dev_b_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "helena@obsidian.com.br", "password": "NewStrongPass!99"},
    )
    assert dev_b_login.status_code == 200
    dev_b_token = dev_b_login.json()["access_token"]
    dev_b_cookie = dev_b_login.cookies.get(settings.REFRESH_COOKIE_NAME)
    assert dev_b_cookie is not None

    # Senha atual errada -> 401
    rate_limiter.reset()
    wrong_cur = await client.post(
        "/api/v1/auth/change-password",
        headers={"Authorization": f"Bearer {dev_b_token}"},
        json={
            "current_password": "WrongOldPassword!1",
            "new_password": "ChangedPass!2027",
        },
    )
    assert wrong_cur.status_code == 401
    assert wrong_cur.json()["code"] == "INVALID_CURRENT_PASSWORD"

    # Troca válida no Dispositivo B (enviando cookie do Dispositivo B) -> revoga Dispositivo A e preserva B
    client.cookies.set(settings.REFRESH_COOKIE_NAME, dev_b_cookie)
    change_ok = await client.post(
        "/api/v1/auth/change-password",
        headers={"Authorization": f"Bearer {dev_b_token}"},
        json={
            "current_password": "NewStrongPass!99",
            "new_password": "ChangedPass!2027",
        },
    )
    assert change_ok.status_code == 200

    # Dispositivo A foi desconectado
    client.cookies.clear()
    client.cookies.set(settings.REFRESH_COOKIE_NAME, dev_a_cookie)
    assert (await client.post("/api/v1/auth/refresh")).status_code == 401

    # Dispositivo B continua válido
    client.cookies.clear()
    client.cookies.set(settings.REFRESH_COOKIE_NAME, dev_b_cookie)
    assert (await client.post("/api/v1/auth/refresh")).status_code == 200

    # Confirma registros PASSWORD_RESET e PASSWORD_CHANGED em audit_logs do estúdio
    audit_actions = (
        await db_session.execute(
            sa.select(AuditLog.action).where(AuditLog.studio_id == sa.Uuid().python_type(studio_id))
        )
    ).scalars().all()
    assert AuditAction.PASSWORD_RESET in audit_actions
    assert AuditAction.PASSWORD_CHANGED in audit_actions


def test_trusted_proxy_ip_extraction_blocks_header_spoofing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Caso 1: TRUSTED_PROXY_IPS vazio (padrão seguro) -> ignora X-Forwarded-For forjado
    monkeypatch.setenv("TRUSTED_PROXY_IPS", "")
    get_settings.cache_clear()
    spoofed_req = _make_mock_request(
        "198.51.100.44",
        [
            (b"x-forwarded-for", b"203.0.113.9, 10.0.0.1"),
            (b"x-real-ip", b"203.0.113.9"),
        ],
    )
    assert get_client_ip(spoofed_req) == "198.51.100.44"

    # Caso 2: TRUSTED_PROXY_IPS configurado -> aceita de proxy confiável, ignora de IP externo direto
    monkeypatch.setenv("TRUSTED_PROXY_IPS", "127.0.0.1,10.10.0.0/16")
    get_settings.cache_clear()

    trusted_req = _make_mock_request(
        "10.10.1.5",
        [(b"x-forwarded-for", b"177.88.20.15, 10.10.0.2")],
    )
    assert get_client_ip(trusted_req) == "177.88.20.15"

    untrusted_peer_forging = _make_mock_request(
        "189.40.10.99",
        [(b"x-forwarded-for", b"1.1.1.1")],
    )
    assert get_client_ip(untrusted_peer_forging) == "189.40.10.99"

    monkeypatch.delenv("TRUSTED_PROXY_IPS", raising=False)
    get_settings.cache_clear()


@pytest.mark.asyncio
async def test_security_headers_cors_production_guards_and_healthchecks(
    client: AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 1. Healthcheck live & ready + headers de segurança
    live_res = await client.get("/health/live")
    assert live_res.status_code == 200
    assert live_res.json() == {"status": "alive"}
    assert live_res.headers["x-content-type-options"] == "nosniff"
    assert live_res.headers["x-frame-options"] == "DENY"
    assert live_res.headers["referrer-policy"] == "strict-origin-when-cross-origin"
    assert "camera=()" in live_res.headers["permissions-policy"]

    ready_res = await client.get("/health/ready")
    assert ready_res.status_code == 200
    assert ready_res.json() == {"status": "ready", "database": "ok"}

    # 2. Simula falha de banco em /health/ready -> retorna 503 sem vazar credenciais ou stack trace
    broken_app: FastAPI = create_app()

    class _BrokenSession:
        async def execute(self, *_args, **_kwargs):
            raise RuntimeError("FATAL: password authentication failed for user postgres_secret")

    async def _broken_db_dep():
        yield _BrokenSession()

    broken_app.dependency_overrides[get_db] = _broken_db_dep
    async with AsyncClient(
        transport=ASGITransport(app=broken_app), base_url="http://testserver"
    ) as broken_client:
        unhealthy_res = await broken_client.get("/health/ready")
        assert unhealthy_res.status_code == 503
        assert unhealthy_res.json() == {
            "status": "unavailable",
            "database": "unreachable",
        }
        assert "postgres_secret" not in unhealthy_res.text

    # 3. Travas de segurança obrigatórias em produção (JWT padrão e CORS wildcard + HSTS)
    with pytest.raises(ValueError, match="JWT_SECRET_KEY"):
        Settings(
            APP_ENV="production",
            COOKIE_SECURE=True,
            JWT_SECRET_KEY="dev_only_replace_with_64_char_random_hex_secret_key_0123456789abcdef",
            CORS_ORIGINS="https://app.studioflow.com.br",
        )

    with pytest.raises(ValueError, match="CORS_ORIGINS"):
        Settings(
            APP_ENV="production",
            COOKIE_SECURE=True,
            JWT_SECRET_KEY="x" * 64,
            CORS_ORIGINS="*",
        )

    # Verifica header HSTS quando APP_ENV=production
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("COOKIE_SECURE", "true")
    monkeypatch.setenv("JWT_SECRET_KEY", "z" * 64)
    monkeypatch.setenv("CORS_ORIGINS", "https://app.studioflow.com.br")
    get_settings.cache_clear()
    try:
        prod_app = create_app()
        async with AsyncClient(
            transport=ASGITransport(app=prod_app), base_url="https://testserver"
        ) as prod_client:
            hsts_res = await prod_client.get("/health/live")
            assert hsts_res.status_code == 200
            assert "max-age=" in hsts_res.headers["strict-transport-security"]
    finally:
        monkeypatch.setenv("APP_ENV", "test")
        monkeypatch.setenv("COOKIE_SECURE", "false")
        monkeypatch.delenv("JWT_SECRET_KEY", raising=False)
        monkeypatch.delenv("CORS_ORIGINS", raising=False)
        get_settings.cache_clear()
