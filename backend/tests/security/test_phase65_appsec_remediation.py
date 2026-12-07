from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from urllib.parse import parse_qs, urlparse

import pytest
import sqlalchemy as sa
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.cli import ensure_superadmin
from app.core.config import Settings, get_settings
from app.core.enums import (
    CashFlowDirection,
    FinancialTransactionCategory,
    FinancialTransactionType,
)
from app.core.exceptions import RateLimitExceededError
from app.core.mailer import clear_console_outbox, get_console_outbox
from app.core.rate_limit import SlidingWindowRateLimiter, rate_limiter
from app.core.timezone import today_in_studio_timezone, utcnow
from app.domains.core.anamnesis.defaults import DEFAULT_PIERCING_FIELDS_SCHEMA
from app.domains.core.auth.models import RateLimitHit, RefreshToken
from app.domains.core.clients.models import Client
from app.domains.core.finance.models import FinancialTransaction
from app.main import create_app


def _default_answers() -> dict[str, object]:
    return {
        "allergies": {"value": False, "details": ""},
        "diabetes": False,
        "blood_pressure": False,
        "coagulation_disorders": False,
        "keloid_history": False,
        "medications": "Nenhum",
        "pregnant_or_nursing": False,
        "infectious_diseases": False,
        "fed_recently": True,
        "additional_notes": "Sem intercorrências",
    }


def _extract_invite_token(text_body: str) -> str:
    for line in text_body.splitlines():
        if "/aceitar-convite?" in line:
            return parse_qs(urlparse(line.strip()).query)["token"][0]
    raise AssertionError("Link de convite não localizado no e-mail.")


@pytest.mark.asyncio
async def test_alto01_medio02_ledger_reversal_guards_and_paid_deposit_delete_block(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    rate_limiter.reset()
    onboard = await client.post(
        "/api/v1/studios/onboarding",
        json={
            "studio_name": "Audit Ledger Studio",
            "owner_name": "Lívia Owner",
            "owner_email": "livia@auditledger.com",
            "owner_password": "StrongPassword!123",
        },
    )
    assert onboard.status_code == 201
    studio_id = uuid.UUID(onboard.json()["id"])

    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "livia@auditledger.com", "password": "StrongPassword!123"},
    )
    owner_h = {"Authorization": f"Bearer {login.json()['access_token']}"}
    owner_user_id = login.json()["user"]["id"]

    c_res = await client.post(
        "/api/v1/clients",
        headers=owner_h,
        json={
            "full_name": "Camila Cliente",
            "whatsapp": "(11) 98888-1001",
            "birth_date": "1998-05-10",
        },
    )
    client_id = c_res.json()["id"]

    svc_res = await client.post(
        "/api/v1/piercing/services",
        headers=owner_h,
        json={
            "name": "Perfuração Helix",
            "service_category": "PIERCING",
            "anatomical_site": "Auricular",
            "base_price": "150.00",
        },
    )
    service_id = svc_res.json()["id"]

    start_dt = (utcnow() + timedelta(days=1)).replace(microsecond=0)
    appt_res = await client.post(
        "/api/v1/appointments",
        headers=owner_h,
        json={
            "client_id": client_id,
            "professional_id": owner_user_id,
            "service_id": service_id,
            "start_at": start_dt.isoformat(),
        },
    )
    assert appt_res.status_code == 201
    appt_id = appt_res.json()["id"]

    # Registra sinal pago
    dep_res = await client.post(
        f"/api/v1/appointments/{appt_id}/deposit",
        headers=owner_h,
        json={"amount": "50.00", "payment_method": "PIX"},
    )
    assert dep_res.status_code == 200

    # MÉDIO-02: Bloqueia soft delete de agendamento enquanto deposit_status == PAID
    del_blocked = await client.delete(
        f"/api/v1/appointments/{appt_id}", headers=owner_h
    )
    assert del_blocked.status_code == 409
    assert del_blocked.json()["code"] == "CANNOT_DELETE_APPOINTMENT_WITH_PAID_DEPOSIT"

    # ALTO-01: Bloqueia estorno manual do lançamento APPOINTMENT_DEPOSIT no livro-caixa
    txs_res = await client.get("/api/v1/finance/transactions", headers=owner_h)
    dep_tx_id = next(
        t["id"]
        for t in txs_res.json()["transactions"]
        if t["category"] == "APPOINTMENT_DEPOSIT"
    )
    manual_rev_dep = await client.post(
        f"/api/v1/finance/transactions/{dep_tx_id}/reverse",
        headers=owner_h,
        json={"reason": "Tentativa de burlar endpoint de sinal"},
    )
    assert manual_rev_dep.status_code == 422
    assert manual_rev_dep.json()["code"] == "USE_DEDICATED_REFUND_ENDPOINT"

    # Se por inconsistência externa o lançamento original já tiver reversão, refund_appointment_deposit lança 409
    fake_rev = FinancialTransaction(
        studio_id=studio_id,
        type=FinancialTransactionType.REVERSAL,
        category=FinancialTransactionCategory.REFUND_OUTFLOW,
        cash_flow_direction=CashFlowDirection.OUTFLOW,
        description="Reversão prévia simulada",
        gross_amount=Decimal("50.00"),
        fee_amount=Decimal("0.00"),
        net_amount=Decimal("50.00"),
        competence_date=today_in_studio_timezone("America/Sao_Paulo"),
        paid_at=utcnow(),
        reversed_transaction_id=uuid.UUID(dep_tx_id),
    )
    db_session.add(fake_rev)
    await db_session.commit()

    dup_refund = await client.post(
        f"/api/v1/appointments/{appt_id}/deposit/refund",
        headers=owner_h,
        json={"reason": "Estorno duplicado"},
    )
    assert dup_refund.status_code == 409
    assert dup_refund.json()["code"] == "DEPOSIT_ALREADY_REVERSED"

    # Remove reversão simulada e executa o estorno dedicado legítimo -> libera exclusão do agendamento
    await db_session.delete(fake_rev)
    await db_session.commit()

    legit_refund = await client.post(
        f"/api/v1/appointments/{appt_id}/deposit/refund",
        headers=owner_h,
        json={"reason": "Cancelamento dentro do prazo"},
    )
    assert legit_refund.status_code == 200

    del_after_refund = await client.delete(
        f"/api/v1/appointments/{appt_id}", headers=owner_h
    )
    assert del_after_refund.status_code == 204


@pytest.mark.asyncio
async def test_alto03_medio03_medio04_exclusive_items_negative_commissions_fee_split_and_bounds(
    client: AsyncClient,
) -> None:
    rate_limiter.reset()
    await client.post(
        "/api/v1/studios/onboarding",
        json={
            "studio_name": "Precision Finance Studio",
            "owner_name": "Pedro Owner",
            "owner_email": "pedro@precision.com",
            "owner_password": "StrongPassword!123",
        },
    )
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "pedro@precision.com", "password": "StrongPassword!123"},
    )
    owner_h = {"Authorization": f"Bearer {login.json()['access_token']}"}

    # Ativa desconto de taxa de cartão na base de comissão
    await client.patch(
        "/api/v1/studios/current",
        headers=owner_h,
        json={"commission_deducts_payment_fee": True},
    )

    # Cadastra piercer com 50% de comissão em serviço
    prof_res = await client.post(
        "/api/v1/team",
        headers=owner_h,
        json={
            "name": "Nina Piercer",
            "email": "nina@precision.com",
            "password": "NinaPassword!123",
            "role": "PROFESSIONAL",
            "commission_service_pct": "50.00",
            "commission_product_pct": "10.00",
        },
    )
    assert prof_res.status_code == 201
    prof_id = prof_res.json()["user_id"]

    svc_res = await client.post(
        "/api/v1/piercing/services",
        headers=owner_h,
        json={
            "name": "Perfuração Tragus",
            "service_category": "PIERCING",
            "anatomical_site": "Auricular",
            "base_price": "100.00",
        },
    )
    svc_id = svc_res.json()["id"]

    prod_res = await client.post(
        "/api/v1/piercing/products",
        headers=owner_h,
        json={
            "name": "Labret Titânio",
            "item_type": "JEWELRY",
            "cost_price": "20.00",
            "sale_price": "80.00",
            "initial_stock": 10,
        },
    )
    prod_id = prod_res.json()["id"]

    # ALTO-03: PIERCING_SERVICE com product_id simultâneo deve ser bloqueado (422)
    mixed_fk_res = await client.post(
        "/api/v1/finance/sales",
        headers=owner_h,
        json={
            "professional_id": prof_id,
            "items": [
                {
                    "item_kind": "PIERCING_SERVICE",
                    "service_id": svc_id,
                    "product_id": prod_id,
                    "quantity": 1,
                }
            ],
            "payments": [{"method": "PIX", "amount": "100.00"}],
        },
    )
    assert mixed_fk_res.status_code == 422

    # MÉDIO-04: Valores monetários astronômicos (> 99_999_999.99) ou quantidades > 10_000 bloqueados
    huge_amt = await client.post(
        "/api/v1/finance/transactions",
        headers=owner_h,
        json={
            "category": "OTHER_INCOME",
            "description": "Valor fora do limite",
            "amount": "999999999999.99",
        },
    )
    assert huge_amt.status_code == 422

    huge_qty = await client.post(
        "/api/v1/finance/sales",
        headers=owner_h,
        json={
            "items": [
                {
                    "item_kind": "PIERCING_SERVICE",
                    "service_id": svc_id,
                    "quantity": 50000,
                }
            ],
            "payments": [{"method": "PIX", "amount": "100.00"}],
        },
    )
    assert huge_qty.status_code == 422

    # MÉDIO-03 (4): Rateio de taxa com ajuste do centavo residual no último item (3 itens somando R$ 100,00 no cartão 3,99% -> taxa R$ 3,99 -> soma das bases líquidas == R$ 96,01 exatos!)
    sale_odd = await client.post(
        "/api/v1/finance/sales",
        headers=owner_h,
        json={
            "professional_id": prof_id,
            "items": [
                {
                    "item_kind": "PIERCING_SERVICE",
                    "service_id": svc_id,
                    "unit_price": "33.33",
                    "quantity": 1,
                },
                {
                    "item_kind": "PIERCING_SERVICE",
                    "service_id": svc_id,
                    "unit_price": "33.33",
                    "quantity": 1,
                },
                {
                    "item_kind": "PIERCING_SERVICE",
                    "service_id": svc_id,
                    "unit_price": "33.34",
                    "quantity": 1,
                },
            ],
            "payments": [{"method": "CREDIT_CARD", "amount": "100.00"}],
        },
    )
    assert sale_odd.status_code == 201
    sale_odd_id = sale_odd.json()["id"]

    comms_1 = (
        await client.get(
            f"/api/v1/finance/commissions?professional_id={prof_id}", headers=owner_h
        )
    ).json()
    assert len(comms_1) == 3
    sum_bases = sum(Decimal(c["base_amount"]) for c in comms_1)
    assert sum_bases == Decimal("96.01")

    # Paga as comissões da venda 1 e depois estorna a venda 1 -> gera comissões compensatórias negativas PENDING
    payout_1 = await client.post(
        "/api/v1/finance/commissions/payout",
        headers=owner_h,
        json={
            "professional_id": prof_id,
            "commission_ids": [c["id"] for c in comms_1],
            "payment_method": "PIX",
        },
    )
    assert payout_1.status_code == 200

    # ALTO-01: Repasse de comissão também não pode ser estornado manualmente no livro-caixa
    payout_tx_id = payout_1.json()["payout_transaction_id"]
    rev_payout = await client.post(
        f"/api/v1/finance/transactions/{payout_tx_id}/reverse",
        headers=owner_h,
        json={"reason": "Tentativa inválida"},
    )
    assert rev_payout.status_code == 422
    assert rev_payout.json()["code"] == "CANNOT_REVERSE_SYSTEM_TRANSACTION"

    refund_sale = await client.post(
        f"/api/v1/finance/sales/{sale_odd_id}/refund",
        headers=owner_h,
        json={"reason": "Estorno para testar comissão negativa"},
    )
    assert refund_sale.status_code == 200

    # Nova venda positiva de R$ 200,00 no PIX (comissão +R$ 100,00)
    sale_2 = await client.post(
        "/api/v1/finance/sales",
        headers=owner_h,
        json={
            "professional_id": prof_id,
            "items": [
                {
                    "item_kind": "PIERCING_SERVICE",
                    "service_id": svc_id,
                    "unit_price": "200.00",
                    "quantity": 1,
                }
            ],
            "payments": [{"method": "PIX", "amount": "200.00"}],
        },
    )
    assert sale_2.status_code == 201

    pending_comms = (
        await client.get(
            f"/api/v1/finance/commissions?professional_id={prof_id}&status=PENDING",
            headers=owner_h,
        )
    ).json()
    pos_ids = [c["id"] for c in pending_comms if Decimal(c["commission_amount"]) > 0]
    neg_ids = [c["id"] for c in pending_comms if Decimal(c["commission_amount"]) < 0]
    assert len(pos_ids) == 1
    assert len(neg_ids) == 3

    # MÉDIO-03 (3): Tentativa de pagar apenas a comissão positiva ignorando os ajustes negativos -> 422!
    cherry_pick = await client.post(
        "/api/v1/finance/commissions/payout",
        headers=owner_h,
        json={
            "professional_id": prof_id,
            "commission_ids": pos_ids,
            "payment_method": "PIX",
        },
    )
    assert cherry_pick.status_code == 422
    assert cherry_pick.json()["code"] == "NEGATIVE_COMMISSIONS_MUST_BE_INCLUDED"

    # Incluindo os ajustes negativos junto com o positivo -> liquida pelo valor líquido compensado!
    valid_payout = await client.post(
        "/api/v1/finance/commissions/payout",
        headers=owner_h,
        json={
            "professional_id": prof_id,
            "commission_ids": pos_ids + neg_ids,
            "payment_method": "PIX",
        },
    )
    assert valid_payout.status_code == 200
    assert Decimal(valid_payout.json()["total_paid_amount"]) < Decimal("100.00")

    # Confere Caixa do Dia SQL (MÉDIO-03 item 2) e resumo da profissional (MÉDIO-03 item 1)
    daily_reg = await client.get("/api/v1/finance/daily-register", headers=owner_h)
    assert daily_reg.status_code == 200
    assert daily_reg.json()["completed_sales_count"] == 1

    client.cookies.clear()
    nina_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "nina@precision.com", "password": "NinaPassword!123"},
    )
    nina_h = {"Authorization": f"Bearer {nina_login.json()['access_token']}"}
    my_summary = await client.get("/api/v1/finance/my-commissions", headers=nina_h)
    assert my_summary.status_code == 200
    assert Decimal(my_summary.json()["pending_total"]) == Decimal("0.00")


@pytest.mark.asyncio
async def test_alto02_medio01_medio07_session_version_switch_cookie_origin_csrf_and_smtp_safety(
    client: AsyncClient,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rate_limiter.reset()
    clear_console_outbox()
    settings = get_settings()

    # Cria 2 estúdios para a mesma proprietária via onboarding (mesma senha)
    r1 = await client.post(
        "/api/v1/studios/onboarding",
        json={
            "studio_name": "Branch One Studio",
            "owner_name": "Clara Multi",
            "owner_email": "clara@multibranch.com",
            "owner_password": "ClaraPassword!123",
        },
    )
    s1_id = r1.json()["id"]

    r2 = await client.post(
        "/api/v1/studios/onboarding",
        json={
            "studio_name": "Branch Two Studio",
            "owner_name": "Clara Multi",
            "owner_email": "clara@multibranch.com",
            "owner_password": "ClaraPassword!123",
        },
    )
    s2_id = r2.json()["id"]

    client.cookies.clear()
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "clara@multibranch.com", "password": "ClaraPassword!123"},
    )
    sel_tok = login.json()["selection_token"]
    sel_res = await client.post(
        "/api/v1/auth/select-studio",
        json={"selection_token": sel_tok, "studio_id": s1_id},
    )
    old_jwt = sel_res.json()["access_token"]
    valid_cookie = sel_res.cookies.get(settings.REFRESH_COOKIE_NAME)
    assert valid_cookie is not None

    # ALTO-02: /auth/switch-studio SEM cookie de refresh deve ser rejeitado (impede minting eterno só com Bearer!)
    client.cookies.clear()
    bare_switch = await client.post(
        "/api/v1/auth/switch-studio",
        headers={"Authorization": f"Bearer {old_jwt}"},
        json={"studio_id": s2_id},
    )
    assert bare_switch.status_code == 401
    assert bare_switch.json()["code"] == "REFRESH_TOKEN_MISSING"

    # Com cookie válido -> rotaciona preservando a MESMA family_id!
    client.cookies.set(settings.REFRESH_COOKIE_NAME, valid_cookie)
    ok_switch = await client.post(
        "/api/v1/auth/switch-studio",
        headers={"Authorization": f"Bearer {old_jwt}"},
        json={"studio_id": s2_id},
    )
    assert ok_switch.status_code == 200
    switched_jwt = ok_switch.json()["access_token"]
    switched_cookie = ok_switch.cookies.get(settings.REFRESH_COOKIE_NAME)
    assert switched_cookie is not None

    families = (
        await db_session.execute(sa.select(RefreshToken.family_id).distinct())
    ).scalars().all()
    assert len(families) == 1

    # MÉDIO-07: /auth/refresh e /auth/logout bloqueiam Origin externo malicioso (CSRF)
    client.cookies.set(settings.REFRESH_COOKIE_NAME, switched_cookie)
    csrf_refresh = await client.post(
        "/api/v1/auth/refresh",
        headers={"Origin": "https://evil-phishing.example"},
    )
    assert csrf_refresh.status_code == 403
    assert csrf_refresh.json()["code"] == "INVALID_ORIGIN"

    csrf_logout = await client.post(
        "/api/v1/auth/logout",
        headers={"Origin": "https://evil-phishing.example"},
    )
    assert csrf_logout.status_code == 403
    assert csrf_logout.json()["code"] == "INVALID_ORIGIN"

    # Origin permitido funciona normalmente
    allowed_refresh = await client.post(
        "/api/v1/auth/refresh",
        headers={"Origin": "http://localhost:5173"},
    )
    assert allowed_refresh.status_code == 200
    latest_jwt = allowed_refresh.json()["access_token"]
    latest_cookie = allowed_refresh.cookies.get(settings.REFRESH_COOKIE_NAME)
    assert latest_cookie is not None

    # ALTO-02: Troca de senha incrementa session_version -> invalida JWT antigo imediatamente!
    client.cookies.set(settings.REFRESH_COOKIE_NAME, latest_cookie)
    chg_res = await client.post(
        "/api/v1/auth/change-password",
        headers={"Authorization": f"Bearer {latest_jwt}"},
        json={
            "current_password": "ClaraPassword!123",
            "new_password": "ClaraNewPassword!456",
        },
    )
    assert chg_res.status_code == 200
    fresh_jwt = chg_res.json()["access_token"]
    assert fresh_jwt is not None

    # JWT emitido ANTES da troca de senha falha imediatamente com 401 SESSION_REVOKED
    stale_me = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {latest_jwt}"},
    )
    assert stale_me.status_code == 401
    assert stale_me.json()["code"] == "SESSION_REVOKED"

    # Novo JWT retornado na própria troca de senha segue válido
    fresh_me = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {fresh_jwt}"},
    )
    assert fresh_me.status_code == 200

    # MÉDIO-07: Falha de SMTP em forgot-password em BackgroundTasks NÃO vaza 500
    async def _boom_send_email(**_kwargs):
        raise RuntimeError("SMTP connection refused")

    monkeypatch.setattr("app.core.mailer.send_email", _boom_send_email)
    safe_forgot = await client.post(
        "/api/v1/auth/forgot-password",
        json={"email": "clara@multibranch.com"},
    )
    assert safe_forgot.status_code == 200


@pytest.mark.asyncio
async def test_alto05_studio_invitations_anti_enumeration_anti_idor_and_new_user_accept(
    client: AsyncClient,
) -> None:
    rate_limiter.reset()
    clear_console_outbox()

    # Estúdio A (Vítima global existente: Julia) e Estúdio B (Atacante curioso: Marcos)
    await client.post(
        "/api/v1/studios/onboarding",
        json={
            "studio_name": "Julia Secret Studio",
            "owner_name": "Julia Real Secret Name",
            "owner_email": "julia@secret.com",
            "owner_password": "JuliaPassword!123",
        },
    )
    await client.post(
        "/api/v1/studios/onboarding",
        json={
            "studio_name": "Marcos Studio B",
            "owner_name": "Marcos Owner",
            "owner_email": "marcos@studiob.com",
            "owner_password": "MarcosPassword!123",
        },
    )

    client.cookies.clear()
    login_a = await client.post(
        "/api/v1/auth/login",
        json={"email": "julia@secret.com", "password": "JuliaPassword!123"},
    )
    julia_h = {"Authorization": f"Bearer {login_a.json()['access_token']}"}

    client.cookies.clear()
    login_b = await client.post(
        "/api/v1/auth/login",
        json={"email": "marcos@studiob.com", "password": "MarcosPassword!123"},
    )
    marcos_h = {"Authorization": f"Bearer {login_b.json()['access_token']}"}

    # Marcos tenta cadastrar o e-mail existente da Julia (mesmo passando senha!) -> recebe 202 INVITED sem vazar o nome real da Julia!
    inv_existing = await client.post(
        "/api/v1/team",
        headers=marcos_h,
        json={
            "name": "Nome Digitado Por Marcos",
            "email": "julia@secret.com",
            "password": "AttemptPassword!123",
            "role": "PROFESSIONAL",
            "commission_service_pct": "40.00",
        },
    )
    assert inv_existing.status_code == 202
    body_existing = inv_existing.json()
    assert body_existing["status"] == "INVITED"
    assert body_existing["invited_name"] == "Nome Digitado Por Marcos"
    assert "Julia Real Secret Name" not in inv_existing.text
    assert "user_id" not in body_existing

    # Julia NÃO foi vinculada sem consentimento ao Estúdio B
    julia_studios = await client.get("/api/v1/auth/my-studios", headers=julia_h)
    assert len(julia_studios.json()) == 1

    # Anti-IDOR: Julia (Estúdio A) não consegue revogar convite do Estúdio B -> 404
    inv_id_b = body_existing["invitation_id"]
    idor_del = await client.delete(
        f"/api/v1/team/invitations/{inv_id_b}", headers=julia_h
    )
    assert idor_del.status_code == 404

    # Marcos convida um profissional totalmente NOVO sem definir senha -> mesmo 202 INVITED
    clear_console_outbox()
    inv_new = await client.post(
        "/api/v1/team",
        headers=marcos_h,
        json={
            "name": "Thiago Novo Piercer",
            "email": "thiago.novo@piercer.com",
            "role": "PROFESSIONAL",
            "commission_service_pct": "55.00",
            "commission_product_pct": "15.00",
        },
    )
    assert inv_new.status_code == 202
    new_token = _extract_invite_token(get_console_outbox()[0].text_body)

    # Visualização pública mascara o e-mail
    pub_view = await client.get(f"/api/v1/public/invitations/{new_token}")
    assert pub_view.status_code == 200
    assert pub_view.json()["studio_name"] == "Marcos Studio B"
    assert pub_view.json()["masked_email"].startswith("t")
    assert "thiago.novo@" not in pub_view.json()["masked_email"]

    # Aceite criando conta nova exige senha forte; após aceitar, segundo uso retorna 410 Gone
    weak_accept = await client.post(
        f"/api/v1/public/invitations/{new_token}/accept",
        json={"name": "Thiago Novo Piercer", "new_password": "semnumeros"},
    )
    assert weak_accept.status_code == 422

    ok_accept = await client.post(
        f"/api/v1/public/invitations/{new_token}/accept",
        json={"name": "Thiago Novo Piercer", "new_password": "ThiagoStrong!123"},
    )
    assert ok_accept.status_code == 200

    replay_accept = await client.post(
        f"/api/v1/public/invitations/{new_token}/accept",
        json={"name": "Thiago Novo Piercer", "new_password": "ThiagoStrong!123"},
    )
    assert replay_accept.status_code == 410
    assert replay_accept.json()["code"] == "INVITATION_EXPIRED_OR_USED"


@pytest.mark.asyncio
async def test_medio06_alto06_info01_minor_procedure_guard_anamnesis_snapshot_and_payload_limits(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    rate_limiter.reset()
    await client.post(
        "/api/v1/studios/onboarding",
        json={
            "studio_name": "Clinical Guard Studio",
            "owner_name": "Dra. Sofia",
            "owner_email": "sofia@clinicalguard.com",
            "owner_password": "SofiaPassword!123",
        },
    )
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "sofia@clinicalguard.com", "password": "SofiaPassword!123"},
    )
    owner_h = {"Authorization": f"Bearer {login.json()['access_token']}"}
    owner_id = login.json()["user"]["id"]

    prof_res = await client.post(
        "/api/v1/team",
        headers=owner_h,
        json={
            "name": "Caio Piercer",
            "email": "caio@clinicalguard.com",
            "password": "CaioPassword!123",
            "role": "PROFESSIONAL",
        },
    )
    assert prof_res.status_code == 201

    client.cookies.clear()
    caio_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "caio@clinicalguard.com", "password": "CaioPassword!123"},
    )
    caio_h = {"Authorization": f"Bearer {caio_login.json()['access_token']}"}

    svc_res = await client.post(
        "/api/v1/piercing/services",
        headers=owner_h,
        json={
            "name": "Perfuração Septo",
            "service_category": "PIERCING",
            "anatomical_site": "Nasal",
            "base_price": "160.00",
        },
    )
    svc_id = svc_res.json()["id"]

    # 1. Cadastra cliente inicialmente como maior de idade (22 anos) e assina anamnese adulta
    today_sp = today_in_studio_timezone("America/Sao_Paulo")
    adult_dob = date(today_sp.year - 22, today_sp.month, today_sp.day)
    c_res = await client.post(
        "/api/v1/clients",
        headers=owner_h,
        json={
            "full_name": "Beatriz Jovem",
            "whatsapp": "(11) 97777-9090",
            "birth_date": adult_dob.isoformat(),
        },
    )
    cid = c_res.json()["id"]

    rec_adult = await client.post(
        "/api/v1/anamnesis/records",
        headers=owner_h,
        json={
            "client_id": cid,
            "answers": _default_answers(),
            "consent_accepted": True,
            "signature_payload": "ASSINATURA NOMINAL: Beatriz Jovem",
        },
    )
    assert rec_adult.status_code == 201
    rec_id = rec_adult.json()["id"]
    assert rec_adult.json()["is_minor_snapshot"] is False
    assert rec_adult.json()["requires_new_guardian_consent"] is False

    # 2. Corrige data de nascimento da cliente para menor de 18 anos (16 anos) com dados do responsável
    minor_dob = date(today_sp.year - 16, today_sp.month, today_sp.day)
    upd_minor = await client.patch(
        f"/api/v1/clients/{cid}",
        headers=owner_h,
        json={
            "birth_date": minor_dob.isoformat(),
            "guardian_name": "Sandra Mãe",
            "guardian_cpf": "123.456.789-01",
            "guardian_whatsapp": "(11) 96666-8080",
        },
    )
    assert upd_minor.status_code == 200

    # A ficha antiga preserva is_minor_snapshot=False e passa a sinalizar requires_new_guardian_consent=True!
    rec_check = await client.get(
        f"/api/v1/anamnesis/records/{rec_id}", headers=owner_h
    )
    assert rec_check.status_code == 200
    assert rec_check.json()["is_minor_snapshot"] is False
    assert rec_check.json()["requires_new_guardian_consent"] is True

    # 3. MÉDIO-06: Agendamento pertence à Dra. Sofia (owner_id) -> Caio (PROFESSIONAL) não pode vincular procedimento a ele (403)
    appt_owner = await client.post(
        "/api/v1/appointments",
        headers=owner_h,
        json={
            "client_id": cid,
            "professional_id": owner_id,
            "service_id": svc_id,
            "start_at": (utcnow() + timedelta(days=2)).replace(microsecond=0).isoformat(),
        },
    )
    appt_owner_id = appt_owner.json()["id"]

    forbidden_proc = await client.post(
        "/api/v1/piercing/procedures",
        headers=caio_h,
        json={
            "client_id": cid,
            "appointment_id": appt_owner_id,
            "service_id": svc_id,
            "anatomical_site_detail": "Septo",
        },
    )
    assert forbidden_proc.status_code == 403
    assert forbidden_proc.json()["code"] == "PROFESSIONAL_OWN_SCHEDULE_ONLY"

    # Se um menor estiver sem dados completos do responsável no banco, create_piercing_procedure bloqueia (422)
    await db_session.execute(
        sa.update(Client)
        .where(Client.id == uuid.UUID(cid))
        .values(guardian_cpf=None)
    )
    await db_session.commit()

    blocked_minor_proc = await client.post(
        "/api/v1/piercing/procedures",
        headers=owner_h,
        json={
            "client_id": cid,
            "service_id": svc_id,
            "anatomical_site_detail": "Septo",
        },
    )
    assert blocked_minor_proc.status_code == 422
    assert blocked_minor_proc.json()["code"] == "MINOR_GUARDIAN_REQUIRED"

    # 4. ALTO-06 & INFO-01: Chave extra em answers, texto > 2000 chars e signature_payload inválido -> 422
    bad_sig = await client.post(
        "/api/v1/anamnesis/records",
        headers=owner_h,
        json={
            "client_id": cid,
            "answers": _default_answers(),
            "consent_accepted": True,
            "signature_payload": "<script>alert(1)</script>",
        },
    )
    assert bad_sig.status_code == 422

    undeclared_ans = dict(_default_answers())
    undeclared_ans["injected_huge_blob"] = "x" * 100
    extra_key_res = await client.post(
        "/api/v1/anamnesis/records",
        headers=owner_h,
        json={
            "client_id": cid,
            "answers": undeclared_ans,
            "consent_accepted": True,
            "signature_payload": "ASSINATURA NOMINAL: Sandra Mãe",
        },
    )
    assert extra_key_res.status_code == 422
    assert extra_key_res.json()["code"] == "ANAMNESIS_UNDECLARED_FIELDS"

    long_text_ans = dict(_default_answers())
    long_text_ans["additional_notes"] = "A" * 2005
    too_long_res = await client.post(
        "/api/v1/anamnesis/records",
        headers=owner_h,
        json={
            "client_id": cid,
            "answers": long_text_ans,
            "consent_accepted": True,
            "signature_payload": "ASSINATURA NOMINAL: Sandra Mãe",
        },
    )
    assert too_long_res.status_code == 422
    assert too_long_res.json()["code"] == "ANAMNESIS_FIELD_TOO_LONG"

    # Cria template com 20 campos opcionais para testar limite global de 32 KB em answers
    many_fields = list(DEFAULT_PIERCING_FIELDS_SCHEMA) + [
        {"key": f"extra_note_{i}", "label": f"Nota Extra {i}", "type": "textarea", "required": False}
        for i in range(20)
    ]
    tpl_many = await client.post(
        "/api/v1/anamnesis/templates",
        headers=owner_h,
        json={
            "module": "piercing",
            "title": "Template Extenso",
            "fields_schema": many_fields,
            "consent_text": "Termo completo válido com mais de vinte caracteres.",
        },
    )
    assert tpl_many.status_code == 201
    big_answers = dict(_default_answers())
    for i in range(20):
        big_answers[f"extra_note_{i}"] = "B" * 1900  # 20 * 1900 = 38.000 bytes > 32 KB
    oversized_res = await client.post(
        "/api/v1/anamnesis/records",
        headers=owner_h,
        json={
            "client_id": cid,
            "template_id": tpl_many.json()["id"],
            "answers": big_answers,
            "consent_accepted": True,
            "signature_payload": "ASSINATURA NOMINAL: Sandra Mãe",
        },
    )
    assert oversized_res.status_code == 422
    assert oversized_res.json()["code"] == "ANAMNESIS_ANSWERS_TOO_LARGE"


@pytest.mark.asyncio
async def test_alto06_medio05_rate_limiter_pruning_postgres_backend_and_prod_hardening(
    client: AsyncClient,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 1. Evicção LRU/FIFO de chaves e limpeza de buckets vazios no rate limiter em memória
    bounded = SlidingWindowRateLimiter(max_keys=5)
    for idx in range(12):
        bounded.check(f"login:203.0.113.{idx}", max_requests=3, window_seconds=60)
    assert bounded.tracked_keys_count == 5

    # 2. Backend PostgreSQL compartilhado (rate_limit_hits) bloqueia na N+1 tentativa
    rate_limiter.reset()
    monkeypatch.setenv("RATE_LIMIT_BACKEND", "postgres")
    monkeypatch.setenv("AUTH_RATE_LIMIT_REQUESTS", "3")
    get_settings.cache_clear()
    try:
        for _ in range(3):
            r = await client.post(
                "/api/v1/auth/login",
                json={"email": "nobody@pg-limit.com", "password": "wrong"},
            )
            assert r.status_code == 401

        blocked = await client.post(
            "/api/v1/auth/login",
            json={"email": "nobody@pg-limit.com", "password": "wrong"},
        )
        assert blocked.status_code == 429
        hits_count = (
            await db_session.execute(sa.select(sa.func.count(RateLimitHit.id)))
        ).scalar_one()
        assert int(hits_count) == 3
    finally:
        monkeypatch.delenv("RATE_LIMIT_BACKEND", raising=False)
        monkeypatch.delenv("AUTH_RATE_LIMIT_REQUESTS", raising=False)
        get_settings.cache_clear()
        rate_limiter.reset()

    # 3. MÉDIO-05: ensure_superadmin NUNCA promove silenciosamente uma conta comum existente!
    await client.post(
        "/api/v1/studios/onboarding",
        json={
            "studio_name": "Regular Tenant Studio",
            "owner_name": "Regular Owner",
            "owner_email": "regular@tenant.com",
            "owner_password": "RegularPassword!123",
        },
    )
    with pytest.raises(RuntimeError, match="is_superadmin=False"):
        await ensure_superadmin(
            db_session,
            email="regular@tenant.com",
            password="SuperStrongPassword!123",
        )

    # 4. MÉDIO-05: Produção bloqueia SUPERADMIN_PASSWORD fraca/placeholder quando AUTO_SEED_SUPERADMIN=True
    with pytest.raises(ValueError, match="SUPERADMIN_PASSWORD"):
        Settings(
            APP_ENV="production",
            COOKIE_SECURE=True,
            JWT_SECRET_KEY="k" * 64,
            CORS_ORIGINS="https://app.studioflow.com.br",
            AUTO_SEED_SUPERADMIN=True,
            SUPERADMIN_EMAIL="admin@studioflow.com.br",
            SUPERADMIN_PASSWORD="TROQUE_POR_SENHA_FORTE_SUPERADMIN_2026",
        )

    # 5. MÉDIO-05: APP_ENV=production desabilita /docs, /redoc e /openapi.json (404)
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("COOKIE_SECURE", "true")
    monkeypatch.setenv("JWT_SECRET_KEY", "m" * 64)
    monkeypatch.setenv("CORS_ORIGINS", "https://app.studioflow.com.br")
    monkeypatch.setenv("AUTO_SEED_SUPERADMIN", "false")
    get_settings.cache_clear()
    try:
        prod_app = create_app()
        async with AsyncClient(
            transport=ASGITransport(app=prod_app), base_url="https://testserver"
        ) as prod_client:
            assert (await prod_client.get("/docs")).status_code == 404
            assert (await prod_client.get("/redoc")).status_code == 404
            assert (await prod_client.get("/openapi.json")).status_code == 404
    finally:
        monkeypatch.setenv("APP_ENV", "test")
        monkeypatch.setenv("COOKIE_SECURE", "false")
        monkeypatch.delenv("JWT_SECRET_KEY", raising=False)
        monkeypatch.delenv("CORS_ORIGINS", raising=False)
        monkeypatch.delenv("AUTO_SEED_SUPERADMIN", raising=False)
        get_settings.cache_clear()


@pytest.mark.asyncio
async def test_argon2_semaphore_limits_concurrent_operations(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Garante que _ARGON2_SEMAPHORE limita em no máximo 2 operações Argon2id paralelas por worker."""
    import asyncio
    import threading
    import time

    from app.core import security

    lock = threading.Lock()
    active = 0
    peak = 0

    def _spy_hash(plain: str) -> str:
        nonlocal active, peak
        with lock:
            active += 1
            peak = max(peak, active)
        try:
            time.sleep(0.04)
            return f"hashed:{plain}"
        finally:
            with lock:
                active -= 1

    def _spy_verify(plain: str, hashed: str | None) -> bool:
        nonlocal active, peak
        with lock:
            active += 1
            peak = max(peak, active)
        try:
            time.sleep(0.04)
            return hashed == f"hashed:{plain}"
        finally:
            with lock:
                active -= 1

    monkeypatch.setattr(security, "hash_password", _spy_hash)
    monkeypatch.setattr(security, "verify_password", _spy_verify)

    hashes = await asyncio.gather(
        *(security.hash_password_async(f"Pw!{i}abc123") for i in range(6))
    )
    assert len(hashes) == 6
    assert peak <= 2
    assert peak >= 2

    verifications = await asyncio.gather(
        *(
            security.verify_password_async(f"Pw!{i}abc123", hashes[i])
            for i in range(6)
        )
    )
    assert all(verifications)
    assert peak <= 2

