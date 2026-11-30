from __future__ import annotations

import base64
import hashlib
import re
from pathlib import Path

import pytest

from app.core.config import Settings

REPO_ROOT = Path(__file__).resolve().parents[3]


def test_production_settings_validation_and_rejection_rules() -> None:
    # 1. Configuração completa de produção válida -> carrega sem erros
    valid_prod = Settings(
        APP_ENV="production",
        COOKIE_SECURE=True,
        JWT_SECRET_KEY="9f8e7d6c5b4a39281716151413121110fedcba9876543210fedcba9876543210",
        CORS_ORIGINS="https://app.studioflow.com.br",
        FRONTEND_BASE_URL="https://app.studioflow.com.br",
        MAIL_PROVIDER="smtp",
        SMTP_HOST="smtp.resend.com",
        SMTP_PORT=587,
        SMTP_USE_TLS=True,
        TRUSTED_PROXY_IPS="172.28.0.0/24",
    )
    assert valid_prod.APP_ENV == "production"
    assert valid_prod.COOKIE_SECURE is True
    assert len(valid_prod.trusted_proxy_networks) == 1
    assert str(valid_prod.trusted_proxy_networks[0]) == "172.28.0.0/24"

    # 2. Rejeita COOKIE_SECURE=False em produção
    with pytest.raises(ValueError, match="COOKIE_SECURE"):
        Settings(
            APP_ENV="production",
            COOKIE_SECURE=False,
            JWT_SECRET_KEY="a" * 64,
            CORS_ORIGINS="https://app.studioflow.com.br",
        )

    # 3. Rejeita segredos curtos ou placeholders ('changeme' / 'dev_only_...') em produção
    for insecure_secret in (
        "short_key",
        "changeme",
        "dev_only_replace_with_64_char_random_hex_secret_key_0123456789abcdef",
    ):
        with pytest.raises(ValueError, match="JWT_SECRET_KEY"):
            Settings(
                APP_ENV="production",
                COOKIE_SECURE=True,
                JWT_SECRET_KEY=insecure_secret,
                CORS_ORIGINS="https://app.studioflow.com.br",
            )

    # 4. Rejeita CORS_ORIGINS='*' em produção com allow_credentials=True
    with pytest.raises(ValueError, match="CORS_ORIGINS"):
        Settings(
            APP_ENV="production",
            COOKIE_SECURE=True,
            JWT_SECRET_KEY="b" * 64,
            CORS_ORIGINS="https://app.studioflow.com.br,*",
        )


def test_production_infra_artifacts_hardening_invariants() -> None:
    backend_dockerfile = (REPO_ROOT / "backend" / "Dockerfile.prod").read_text(
        encoding="utf-8"
    )
    frontend_dockerfile = (REPO_ROOT / "frontend" / "Dockerfile.prod").read_text(
        encoding="utf-8"
    )
    compose_prod = (REPO_ROOT / "docker-compose.prod.yml").read_text(encoding="utf-8")
    caddyfile = (REPO_ROOT / "infra" / "caddy" / "Caddyfile").read_text(
        encoding="utf-8"
    )
    env_prod_example = (REPO_ROOT / ".env.prod.example").read_text(encoding="utf-8")

    # Backend roda como usuário não-root, sem --reload e com HEALTHCHECK em /health/ready
    assert "USER appuser" in backend_dockerfile
    assert "--reload" not in backend_dockerfile
    assert "/health/ready" in backend_dockerfile

    # Frontend usa URL relativa /api/v1 no build de produção
    assert "VITE_API_BASE_URL=/api/v1" in frontend_dockerfile
    assert "npm ci" in frontend_dockerfile

    # Compose de produção não expõe 5432 nem 8000 no host e possui rotação de logs
    assert "5432:5432" not in compose_prod
    assert "8000:8000" not in compose_prod
    assert "internal: true" in compose_prod
    assert 'max-size: "10m"' in compose_prod
    assert 'max-file: "5"' in compose_prod

    # Caddyfile provê fallback SPA, compressão, CSP compatível com data: (assinatura canvas) e hash do script anti-FOUC
    index_html = (REPO_ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    inline_script_match = re.search(r"<script>([^<]+)</script>", index_html)
    assert inline_script_match is not None
    expected_csp_hash = "sha256-" + base64.b64encode(
        hashlib.sha256(inline_script_match.group(1).encode("utf-8")).digest()
    ).decode("ascii")
    assert expected_csp_hash in caddyfile
    assert "try_files {path} /index.html" in caddyfile
    assert "reverse_proxy backend:8000" in caddyfile
    assert "Content-Security-Policy" in caddyfile
    assert "img-src 'self' data:" in caddyfile

    # Template .env.prod.example traz flags seguras de produção
    assert "APP_ENV=production" in env_prod_example
    assert "COOKIE_SECURE=true" in env_prod_example
    assert "TRUSTED_PROXY_IPS=172.28.0.0/24" in env_prod_example

    # Scripts operacionais presentes
    for script_name in (
        "backup_postgres.sh",
        "restore_postgres.sh",
        "deploy.sh",
        "smoke_test_prod.sh",
    ):
        script_path = REPO_ROOT / "infra" / "scripts" / script_name
        assert script_path.is_file(), f"Script ausente: {script_name}"
