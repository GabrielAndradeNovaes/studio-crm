from __future__ import annotations

import uuid
from datetime import date, timedelta
from urllib.parse import parse_qs, urlparse

import pytest
import sqlalchemy as sa
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.cli import ensure_superadmin
from app.core.enums import StudioRole, WhatsAppProviderCode
from app.core.security import hash_password
from app.core.timezone import today_in_studio_timezone, utcnow
from app.domains.core.clients.models import Client
from app.domains.core.studios.models import Studio
from app.domains.core.users.models import StudioMembership, User
from app.domains.marketing.providers import get_whatsapp_provider


async def _setup_studio_with_marketing(
    client: AsyncClient,
    db_session: AsyncSession,
    *,
    slug: str = "aurora-piercing",
    studio_name: str = "Aurora Body Piercing",
    owner_email: str = "owner@aurora.com",
    enable_marketing: bool = True,
) -> tuple[str, dict[str, str], str]:
    onboard = await client.post(
        "/api/v1/studios/onboarding",
        json={
            "studio_name": studio_name,
            "slug": slug,
            "timezone": "America/Sao_Paulo",
            "owner_name": "Helena Proprietária",
            "owner_email": owner_email,
            "owner_password": "OwnerPassword!123",
        },
    )
    assert onboard.status_code == 201
    studio_id = onboard.json()["id"]

    modules = ["piercing", "whatsapp_marketing"] if enable_marketing else ["piercing"]
    await db_session.execute(
        sa.update(Studio)
        .where(Studio.id == uuid.UUID(studio_id))
        .values(enabled_modules=modules)
    )
    await db_session.commit()

    client.cookies.clear()
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": owner_email, "password": "OwnerPassword!123"},
    )
    assert login.status_code == 200
    token = login.json()["access_token"]
    owner_id = login.json()["user"]["id"]
    return studio_id, {"Authorization": f"Bearer {token}"}, owner_id


async def _add_staff_member(
    client: AsyncClient,
    db_session: AsyncSession,
    *,
    studio_id: str,
    email: str,
    name: str,
    role: StudioRole,
) -> dict[str, str]:
    user = User(
        name=name,
        email=email,
        password_hash=hash_password("StaffPassword!123"),
        is_superadmin=False,
        is_active=True,
    )
    db_session.add(user)
    await db_session.flush()

    db_session.add(
        StudioMembership(
            studio_id=uuid.UUID(studio_id),
            user_id=user.id,
            role=role,
            is_active=True,
        )
    )
    await db_session.commit()

    client.cookies.clear()
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "StaffPassword!123"},
    )
    assert login.status_code == 200
    return {"Authorization": f"Bearer {login.json()['access_token']}"}


@pytest.mark.asyncio
async def test_ear_piercing_last_90_days_segmentation_semantic_fallback_and_lgpd_eca_funnel(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    """
    Cenário 1: "Fizeram perfuração na Orelha nos últimos 90 dias"
    - Cliente A: adulta, opt-in True, procedimento EAR há 30 dias -> INCLUÍDA.
    - Cliente B: adulta, opt-in True, procedimento legado body_region=None ("Helix superior") há 60 dias -> INCLUÍDA via fallback semântico.
    - Cliente C: adulta, opt-in True, procedimento EAR há 150 dias -> EXCLUÍDA pela janela de 90 dias.
    - Cliente D: adulta, opt-in False, procedimento EAR há 10 dias -> EXCLUÍDA em excluded_no_opt_in_count.
    - Cliente E: 16 anos, mesmo com marketing_opt_in=True forçado via SQL, procedimento EAR há 10 dias -> EXCLUÍDA em excluded_minors_count.
    - Também valida herança automática de body_region e opt-in opcional na anamnese pública.
    """
    _, owner_h, _ = await _setup_studio_with_marketing(client, db_session)
    now = utcnow()
    today_sp = today_in_studio_timezone("America/Sao_Paulo")

    # Serviço com body_region=EAR e serviço legado genérico (body_region=None)
    svc_ear_res = await client.post(
        "/api/v1/piercing/services",
        headers=owner_h,
        json={
            "name": "Perfuração Conch Titânio",
            "service_category": "PIERCING",
            "anatomical_site": "Conch",
            "body_region": "EAR",
            "base_price": "160.00",
        },
    )
    assert svc_ear_res.status_code == 201
    svc_ear_id = svc_ear_res.json()["id"]
    assert svc_ear_res.json()["body_region"] == "EAR"

    svc_legacy_res = await client.post(
        "/api/v1/piercing/services",
        headers=owner_h,
        json={
            "name": "Aplicação Especial",
            "service_category": "PIERCING",
            "anatomical_site": "Cartilagem",
            "body_region": None,
            "base_price": "140.00",
        },
    )
    assert svc_legacy_res.status_code == 201
    svc_legacy_id = svc_legacy_res.json()["id"]

    # Clientes A, B, C, D (adultas)
    async def _create_adult(
        name: str, phone: str, opt_in: bool, bday: str = "1996-04-15"
    ) -> str:
        res = await client.post(
            "/api/v1/clients",
            headers=owner_h,
            json={
                "full_name": name,
                "whatsapp": phone,
                "birth_date": bday,
                "marketing_opt_in": opt_in,
            },
        )
        assert res.status_code == 201
        return res.json()["id"]

    cid_a = await _create_adult("amanda costa", "11991110001", True)
    cid_b = await _create_adult("Beatriz Prado", "11991110002", True)
    cid_c = await _create_adult("Camila Antiga", "11991110003", True)
    cid_d = await _create_adult("Daniela SemOptIn", "11991110004", False)

    # API deve bloquear opt-in direto para menor de 18 anos (422 MINOR_MARKETING_OPT_IN_FORBIDDEN)
    minor_bday = date(today_sp.year - 16, today_sp.month, min(today_sp.day, 28)).isoformat()
    minor_optin_attempt = await client.post(
        "/api/v1/clients",
        headers=owner_h,
        json={
            "full_name": "Eduarda Menor",
            "whatsapp": "11991110005",
            "birth_date": minor_bday,
            "guardian_name": "Patrícia Mãe",
            "guardian_cpf": "12345678901",
            "guardian_whatsapp": "11988887777",
            "marketing_opt_in": True,
        },
    )
    assert minor_optin_attempt.status_code == 422
    assert minor_optin_attempt.json()["code"] == "MINOR_MARKETING_OPT_IN_FORBIDDEN"

    # Cria Cliente E (16 anos) regularmente e força marketing_opt_in=True direto no SQL
    minor_res = await client.post(
        "/api/v1/clients",
        headers=owner_h,
        json={
            "full_name": "Eduarda Menor",
            "whatsapp": "11991110005",
            "birth_date": minor_bday,
            "guardian_name": "Patrícia Mãe",
            "guardian_cpf": "12345678901",
            "guardian_whatsapp": "11988887777",
            "marketing_opt_in": False,
        },
    )
    assert minor_res.status_code == 201
    cid_e = minor_res.json()["id"]

    await db_session.execute(
        sa.update(Client)
        .where(Client.id == uuid.UUID(cid_e))
        .values(marketing_opt_in=True, marketing_opt_in_at=now)
    )
    await db_session.commit()

    # Registra os procedimentos (A: 30d atrás herdando EAR do serviço; B: 60d atrás legado sem body_region com "Helix superior";
    # C: 150d atrás EAR; D: 10d atrás EAR; E: 10d atrás EAR)
    proc_a = await client.post(
        "/api/v1/piercing/procedures",
        headers=owner_h,
        json={
            "client_id": cid_a,
            "service_id": svc_ear_id,
            "anatomical_site_detail": "Conch direito",
            "performed_at": (now - timedelta(days=30)).isoformat(),
        },
    )
    assert proc_a.status_code == 201
    assert proc_a.json()["body_region"] == "EAR"  # herdado automaticamente do serviço

    proc_b = await client.post(
        "/api/v1/piercing/procedures",
        headers=owner_h,
        json={
            "client_id": cid_b,
            "service_id": svc_legacy_id,
            "anatomical_site_detail": "Helix superior",
            "performed_at": (now - timedelta(days=60)).isoformat(),
        },
    )
    assert proc_b.status_code == 201
    assert proc_b.json()["body_region"] is None

    for cid, days_ago in ((cid_c, 150), (cid_d, 10), (cid_e, 10)):
        pr = await client.post(
            "/api/v1/piercing/procedures",
            headers=owner_h,
            json={
                "client_id": cid,
                "service_id": svc_ear_id,
                "anatomical_site_detail": "Tragus esquerdo",
                "performed_at": (now - timedelta(days=days_ago)).isoformat(),
            },
        )
        assert pr.status_code == 201

    # Consulta prévia da audiência: body_regions=["EAR"], performed_within_days=90
    msg_tpl = (
        "Oi {primeiro_nome}! Aqui é do {nome_estudio}. "
        "Promoção para sua {regiao} ({ultimo_servico})!"
    )
    preview = await client.post(
        "/api/v1/marketing/audience/preview",
        headers=owner_h,
        json={
            "body_regions": ["EAR"],
            "performed_within_days": 90,
            "message_template": msg_tpl,
        },
    )
    assert preview.status_code == 200
    pdata = preview.json()

    # A, B, D, E estão nos 90 dias (4); C (150 dias) ficou fora do filtro base!
    assert pdata["matched_before_compliance_count"] == 4
    assert pdata["excluded_no_opt_in_count"] == 1  # Cliente D
    assert pdata["excluded_minors_count"] == 1  # Cliente E (mesmo com opt-in forçado no banco!)
    assert pdata["excluded_cooldown_count"] == 0
    assert pdata["eligible_count"] == 2

    eligible_by_id = {item["client_id"]: item for item in pdata["eligible_clients"]}
    assert set(eligible_by_id.keys()) == {cid_a, cid_b}

    # Verifica interpolação e ausência de CPF/dados clínicos no payload de prévia
    item_a = eligible_by_id[cid_a]
    assert "cpf" not in item_a
    assert item_a["phone_e164"] == "5511991110001"
    assert (
        item_a["rendered_preview"]
        == "Oi Amanda! Aqui é do Aurora Body Piercing. Promoção para sua orelha (Perfuração Conch Titânio)!"
    )

    item_b = eligible_by_id[cid_b]
    assert (
        item_b["rendered_preview"]
        == "Oi Beatriz! Aqui é do Aurora Body Piercing. Promoção para sua orelha (Aplicação Especial)!"
    )

    # Testa opt-in opcional via Anamnese Pública: funciona para adulta (D), ignorado para menor (E)
    for target_cid, is_minor_flag in ((cid_d, False), (cid_e, True)):
        # Reverte E para False no banco antes do teste de anamnese pública
        if is_minor_flag:
            await db_session.execute(
                sa.update(Client)
                .where(Client.id == uuid.UUID(cid_e))
                .values(marketing_opt_in=False)
            )
            await db_session.commit()

        link_res = await client.post(
            "/api/v1/anamnesis/public-links",
            headers=owner_h,
            json={"client_id": target_cid, "module": "piercing"},
        )
        assert link_res.status_code == 201
        raw_tok = link_res.json()["raw_token"]

        form_view = await client.get(f"/api/v1/public/anamnesis/{raw_tok}")
        assert form_view.status_code == 200
        default_answers = {
            f["key"]: (
                {"value": False, "details": ""}
                if f["type"] == "boolean_with_details"
                else (False if f["type"] == "boolean" else "")
            )
            for f in form_view.json()["fields_schema"]
        }
        submit_res = await client.post(
            f"/api/v1/public/anamnesis/{raw_tok}",
            json={
                "answers": default_answers,
                "guardian_signed_name": "Patrícia Mãe" if is_minor_flag else None,
                "consent_accepted": True,
                "signature_payload": "ASSINATURA NOMINAL: Confirmado",
                "marketing_opt_in": True,
            },
        )
        assert submit_res.status_code == 200

    chk_d = await client.get(f"/api/v1/clients/{cid_d}", headers=owner_h)
    assert chk_d.json()["marketing_opt_in"] is True
    assert chk_d.json()["marketing_opt_in_at"] is not None

    chk_e = await client.get(f"/api/v1/clients/{cid_e}", headers=owner_h)
    assert chk_e.json()["marketing_opt_in"] is False


@pytest.mark.asyncio
async def test_inactive_reactivation_birthday_month_min_spent_and_antispam_cooldown(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    """
    Cenário 2: Inativos (+90 dias), Aniversariantes do Mês, Ticket Mínimo / Produto e Cooldown Anti-Spam (15 dias).
    """
    _, owner_h, owner_id = await _setup_studio_with_marketing(client, db_session)
    now = utcnow()

    svc = await client.post(
        "/api/v1/piercing/services",
        headers=owner_h,
        json={
            "name": "Perfuração Nostril",
            "service_category": "PIERCING",
            "anatomical_site": "Nostril",
            "body_region": "NOSE",
            "base_price": "150.00",
        },
    )
    svc_id = svc.json()["id"]

    prod = await client.post(
        "/api/v1/piercing/products",
        headers=owner_h,
        json={
            "name": "Argola Ouro 18k",
            "item_type": "JEWELRY",
            "cost_price": "100.00",
            "sale_price": "350.00",
            "initial_stock": 5,
        },
    )
    prod_id = prod.json()["id"]

    # Cliente Inativa (atendimento há 120 dias, aniversário em Julho = 7)
    c_inactive = (
        await client.post(
            "/api/v1/clients",
            headers=owner_h,
            json={
                "full_name": "Fernanda Inativa",
                "whatsapp": "11992220001",
                "birth_date": "1993-07-20",
                "marketing_opt_in": True,
            },
        )
    ).json()["id"]

    # Cliente Recente VIP (atendimento há 10 dias + comprou Argola Ouro 18k R$ 350, aniversário em Outubro = 10)
    c_recent = (
        await client.post(
            "/api/v1/clients",
            headers=owner_h,
            json={
                "full_name": "Gabriela VIP",
                "whatsapp": "11992220002",
                "birth_date": "1995-10-08",
                "marketing_opt_in": True,
            },
        )
    ).json()["id"]

    await client.post(
        "/api/v1/piercing/procedures",
        headers=owner_h,
        json={
            "client_id": c_inactive,
            "service_id": svc_id,
            "anatomical_site_detail": "Nostril direito",
            "performed_at": (now - timedelta(days=120)).isoformat(),
        },
    )
    await client.post(
        "/api/v1/piercing/procedures",
        headers=owner_h,
        json={
            "client_id": c_recent,
            "service_id": svc_id,
            "anatomical_site_detail": "Nostril esquerdo",
            "performed_at": (now - timedelta(days=10)).isoformat(),
        },
    )

    sale_res = await client.post(
        "/api/v1/finance/sales",
        headers=owner_h,
        json={
            "client_id": c_recent,
            "professional_id": owner_id,
            "items": [
                {
                    "item_kind": "PIERCING_PRODUCT",
                    "product_id": prod_id,
                    "quantity": 1,
                }
            ],
            "payments": [{"method": "PIX", "amount": "350.00"}],
        },
    )
    assert sale_res.status_code == 201

    # 1. Filtro inactive_for_days=90 -> apenas Fernanda Inativa
    prev_inactive = await client.post(
        "/api/v1/marketing/audience/preview",
        headers=owner_h,
        json={"inactive_for_days": 90},
    )
    assert prev_inactive.status_code == 200
    assert [c["client_id"] for c in prev_inactive.json()["eligible_clients"]] == [
        c_inactive
    ]

    # 2. Filtro birthday_month=10 -> apenas Gabriela VIP
    prev_bday = await client.post(
        "/api/v1/marketing/audience/preview",
        headers=owner_h,
        json={"birthday_month": 10},
    )
    assert [c["client_id"] for c in prev_bday.json()["eligible_clients"]] == [c_recent]

    # 3. Filtro product_ids + min_total_spent=300 -> apenas Gabriela VIP
    prev_vip = await client.post(
        "/api/v1/marketing/audience/preview",
        headers=owner_h,
        json={"product_ids": [prod_id], "min_total_spent": "300.00"},
    )
    assert [c["client_id"] for c in prev_vip.json()["eligible_clients"]] == [c_recent]

    # 4. Cria campanha para Gabriela VIP, marca SENT e verifica Cooldown Anti-Spam de 15 dias
    camp = await client.post(
        "/api/v1/marketing/campaigns",
        headers=owner_h,
        json={
            "name": "Mimo Aniversariantes Outubro",
            "message_template": "Parabéns, {primeiro_nome}!",
            "audience_filters": {"birthday_month": 10},
        },
    )
    assert camp.status_code == 201
    camp_id = camp.json()["id"]
    rec_id = camp.json()["recipients"][0]["id"]

    sent_patch = await client.patch(
        f"/api/v1/marketing/campaigns/{camp_id}/recipients/{rec_id}",
        headers=owner_h,
        json={"status": "SENT"},
    )
    assert sent_patch.status_code == 200
    assert sent_patch.json()["status"] == "SENT"

    # Nova prévia com exclude_contacted_within_days=15 deve excluir Gabriela no cooldown!
    prev_cooldown = await client.post(
        "/api/v1/marketing/audience/preview",
        headers=owner_h,
        json={"birthday_month": 10, "exclude_contacted_within_days": 15},
    )
    assert prev_cooldown.json()["eligible_count"] == 0
    assert prev_cooldown.json()["excluded_cooldown_count"] == 1

    # Com exclude_contacted_within_days=0 ela volta a ficar elegível
    prev_no_cooldown = await client.post(
        "/api/v1/marketing/audience/preview",
        headers=owner_h,
        json={"birthday_month": 10, "exclude_contacted_within_days": 0},
    )
    assert prev_no_cooldown.json()["eligible_count"] == 1


@pytest.mark.asyncio
async def test_assisted_queue_wa_me_auto_completion_and_one_click_lgpd_opt_out_cascade(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    """
    Cenário 3: Templates CRUD, sanitização da URL wa.me, auto-conclusão da campanha ao zerar pendentes
    e cascata completa do Opt-out em 1 clique (cliente + outras campanhas ativas + audit_logs).
    """
    _, owner_h, _ = await _setup_studio_with_marketing(client, db_session)

    # CRUD de Templates
    tpl_create = await client.post(
        "/api/v1/marketing/templates",
        headers=owner_h,
        json={
            "name": "Promoção Joias",
            "category": "PROMOTION",
            "message_body": "Olá {primeiro_nome}, novidades no {nome_estudio}!",
        },
    )
    assert tpl_create.status_code == 201
    tpl_id = tpl_create.json()["id"]

    tpl_patch = await client.patch(
        f"/api/v1/marketing/templates/{tpl_id}",
        headers=owner_h,
        json={"message_body": "Oi {primeiro_nome}! Oferta no {nome_estudio} & 10% OFF!"},
    )
    assert tpl_patch.status_code == 200

    tpl_list = await client.get("/api/v1/marketing/templates", headers=owner_h)
    assert len(tpl_list.json()) == 1

    c1 = (
        await client.post(
            "/api/v1/clients",
            headers=owner_h,
            json={
                "full_name": "Larissa Nunes",
                "whatsapp": "(11) 99333-0001",
                "birth_date": "1992-03-10",
                "marketing_opt_in": True,
            },
        )
    ).json()["id"]
    c2 = (
        await client.post(
            "/api/v1/clients",
            headers=owner_h,
            json={
                "full_name": "Mariana PediuSair",
                "whatsapp": "(21) 98444-0002",
                "birth_date": "1994-05-22",
                "marketing_opt_in": True,
            },
        )
    ).json()["id"]

    # Cria Campanha 1 (com c1 e c2) e Campanha 2 (apenas com c2, usando excluded_client_ids=[c1])
    camp1_res = await client.post(
        "/api/v1/marketing/campaigns",
        headers=owner_h,
        json={
            "name": "Campanha 1",
            "template_id": tpl_id,
            "message_template": tpl_patch.json()["message_body"],
            "audience_filters": {"exclude_contacted_within_days": 0},
        },
    )
    assert camp1_res.status_code == 201
    camp1 = camp1_res.json()
    assert camp1["total_recipients"] == 2
    assert camp1["pending_count"] == 2
    assert camp1["status"] == "ACTIVE"

    camp2_res = await client.post(
        "/api/v1/marketing/campaigns",
        headers=owner_h,
        json={
            "name": "Campanha 2 Paralela",
            "message_template": "Segunda campanha para {primeiro_nome}",
            "audience_filters": {
                "exclude_contacted_within_days": 0,
                "excluded_client_ids": [c1],
            },
        },
    )
    assert camp2_res.status_code == 201
    camp2_id = camp2_res.json()["id"]
    assert camp2_res.json()["total_recipients"] == 1

    rec_by_client = {r["client_id"]: r for r in camp1["recipients"]}
    rec_c1 = rec_by_client[c1]
    rec_c2 = rec_by_client[c2]

    # Valida URL wa.me sanitizada (DDI 55 + query string codificada com '&' -> '%26')
    parsed_url = urlparse(rec_c1["wa_me_url"])
    assert parsed_url.scheme == "https"
    assert parsed_url.netloc == "wa.me"
    assert parsed_url.path == "/5511993330001"
    assert "%26" in rec_c1["wa_me_url"]
    assert (
        parse_qs(parsed_url.query)["text"][0]
        == "Oi Larissa! Oferta no Aurora Body Piercing & 10% OFF!"
    )

    # Marca c1 como SENT -> Campanha 1 continua ACTIVE (resta c2 pendente)
    await client.patch(
        f"/api/v1/marketing/campaigns/{camp1['id']}/recipients/{rec_c1['id']}",
        headers=owner_h,
        json={"status": "SENT"},
    )
    mid_state = (
        await client.get(
            f"/api/v1/marketing/campaigns/{camp1['id']}", headers=owner_h
        )
    ).json()
    assert mid_state["status"] == "ACTIVE"
    assert mid_state["sent_count"] == 1
    assert mid_state["pending_count"] == 1

    # Marca c2 como OPTED_OUT na Campanha 1 ->
    # 1) Campanha 1 conclui automaticamente;
    # 2) Cliente c2 fica com marketing_opt_in=False;
    # 3) Campanha 2 também tem c2 migrada para OPTED_OUT e conclui automaticamente;
    # 4) AuditLog registra MARKETING_OPT_OUT.
    opt_out_res = await client.patch(
        f"/api/v1/marketing/campaigns/{camp1['id']}/recipients/{rec_c2['id']}",
        headers=owner_h,
        json={"status": "OPTED_OUT"},
    )
    assert opt_out_res.status_code == 200
    assert opt_out_res.json()["status"] == "OPTED_OUT"

    final_camp1 = (
        await client.get(
            f"/api/v1/marketing/campaigns/{camp1['id']}", headers=owner_h
        )
    ).json()
    assert final_camp1["status"] == "COMPLETED"
    assert final_camp1["completed_at"] is not None
    assert final_camp1["pending_count"] == 0
    assert final_camp1["sent_count"] == 1
    assert final_camp1["opted_out_count"] == 1

    final_camp2 = (
        await client.get(f"/api/v1/marketing/campaigns/{camp2_id}", headers=owner_h)
    ).json()
    assert final_camp2["opted_out_count"] == 1
    assert final_camp2["pending_count"] == 0
    assert final_camp2["status"] == "COMPLETED"

    c2_after = (await client.get(f"/api/v1/clients/{c2}", headers=owner_h)).json()
    assert c2_after["marketing_opt_in"] is False
    assert c2_after["marketing_opt_out_at"] is not None

    audits = await client.get(
        "/api/v1/audit-logs?action=MARKETING_OPT_OUT", headers=owner_h
    )
    assert audits.status_code == 200
    assert audits.json()["total"] >= 1

    # Testa endpoint direto POST /clients/{id}/marketing-opt-out e DELETE template
    crm_opt_out = await client.post(
        f"/api/v1/clients/{c1}/marketing-opt-out", headers=owner_h
    )
    assert crm_opt_out.status_code == 200
    assert crm_opt_out.json()["marketing_opt_in"] is False

    del_tpl = await client.delete(
        f"/api/v1/marketing/templates/{tpl_id}", headers=owner_h
    )
    assert del_tpl.status_code == 204
    assert (await client.get("/api/v1/marketing/templates", headers=owner_h)).json() == []


@pytest.mark.asyncio
async def test_marketing_rbac_anti_poaching_template_injection_anti_idor_and_module_guard(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    """
    Cenário 4:
    - PROFESSIONAL recebe 403 em todas as rotas /api/v1/marketing/* (anti-poaching).
    - RECEPTION recebe 403 ao criar template/campanha/prévia/cancelamento, mas opera fila (GET + PATCH).
    - Variáveis maliciosas ({studio.__class__}, {desconhecida}, '{' solta) bloqueadas com 422.
    - IDs cross-tenant (service_id, excluded_client_id, campaign_id) retornam 404 anti-IDOR.
    - Módulo whatsapp_marketing desabilitado retorna 403 MODULE_DISABLED.
    - Provedores futuros META_CLOUD_API e EVOLUTION_API retornam 422 WHATSAPP_PROVIDER_NOT_CONFIGURED.
    """
    studio_a_id, owner_a_h, _ = await _setup_studio_with_marketing(
        client,
        db_session,
        slug="studio-alpha-mkt",
        owner_email="owner@alpha-mkt.com",
    )
    studio_b_id, owner_b_h, _ = await _setup_studio_with_marketing(
        client,
        db_session,
        slug="studio-beta-mkt",
        studio_name="Beta Piercing",
        owner_email="owner@beta-mkt.com",
    )

    reception_a_h = await _add_staff_member(
        client,
        db_session,
        studio_id=studio_a_id,
        email="rec@alpha-mkt.com",
        name="Recepção Alpha",
        role=StudioRole.RECEPTION,
    )
    prof_a_h = await _add_staff_member(
        client,
        db_session,
        studio_id=studio_a_id,
        email="prof@alpha-mkt.com",
        name="Piercer Alpha",
        role=StudioRole.PROFESSIONAL,
    )

    # Recursos de Studio B para testes anti-IDOR
    svc_b = (
        await client.post(
            "/api/v1/piercing/services",
            headers=owner_b_h,
            json={
                "name": "Serviço Beta",
                "anatomical_site": "Helix",
                "body_region": "EAR",
                "base_price": "120.00",
            },
        )
    ).json()["id"]
    cli_b = (
        await client.post(
            "/api/v1/clients",
            headers=owner_b_h,
            json={
                "full_name": "Cliente Beta",
                "whatsapp": "11995550009",
                "birth_date": "1991-01-15",
                "marketing_opt_in": True,
            },
        )
    ).json()["id"]

    # Cliente elegível no Studio A (criado pela RECEPTION com opt-in=True)
    cli_a_res = await client.post(
        "/api/v1/clients",
        headers=reception_a_h,
        json={
            "full_name": "Cliente Alpha",
            "whatsapp": "11995550001",
            "birth_date": "1990-06-10",
            "marketing_opt_in": True,
        },
    )
    assert cli_a_res.status_code == 201

    # PROFESSIONAL não pode cadastrar cliente já forçando marketing_opt_in=True -> 403
    prof_optin_attempt = await client.post(
        "/api/v1/clients",
        headers=prof_a_h,
        json={
            "full_name": "Cliente Prof",
            "whatsapp": "11995550002",
            "birth_date": "1990-06-10",
            "marketing_opt_in": True,
        },
    )
    assert prof_optin_attempt.status_code == 403

    # 1. Template Injection / Variáveis desconhecidas -> 422 UNKNOWN_TEMPLATE_VARIABLES
    for bad_msg in (
        "Oi {studio.__class__}!",
        "Oi {desconhecida}!",
        "Oi {primeiro_nome",
    ):
        bad_tpl = await client.post(
            "/api/v1/marketing/templates",
            headers=owner_a_h,
            json={"name": "Malicioso", "message_body": bad_msg},
        )
        assert bad_tpl.status_code == 422
        assert bad_tpl.json()["code"] == "UNKNOWN_TEMPLATE_VARIABLES"

        bad_prev = await client.post(
            "/api/v1/marketing/audience/preview",
            headers=owner_a_h,
            json={"message_template": bad_msg},
        )
        assert bad_prev.status_code == 422
        assert bad_prev.json()["code"] == "UNKNOWN_TEMPLATE_VARIABLES"

    # 2. Provedores futuros META_CLOUD_API e EVOLUTION_API -> 422 WHATSAPP_PROVIDER_NOT_CONFIGURED
    for future_provider in ("META_CLOUD_API", "EVOLUTION_API"):
        prov_obj = get_whatsapp_provider(WhatsAppProviderCode(future_provider))
        assert prov_obj.build_dispatch_payload("11995550001", "Teste").wa_me_url is None

        unconfigured_res = await client.post(
            "/api/v1/marketing/campaigns",
            headers=owner_a_h,
            json={
                "name": "Tentativa API Oficial",
                "channel_provider": future_provider,
                "message_template": "Oi {primeiro_nome}!",
            },
        )
        assert unconfigured_res.status_code == 422
        assert unconfigured_res.json()["code"] == "WHATSAPP_PROVIDER_NOT_CONFIGURED"

    # OWNER de Alpha cria campanha válida
    camp_a = (
        await client.post(
            "/api/v1/marketing/campaigns",
            headers=owner_a_h,
            json={
                "name": "Campanha Alpha",
                "message_template": "Oi {primeiro_nome}!",
            },
        )
    ).json()
    camp_a_id = camp_a["id"]
    rec_a_id = camp_a["recipients"][0]["id"]

    # 3. Anti-IDOR cross-tenant: Studio A tentando usar service_id / excluded_client_id de B, e B tentando ler campanha de A -> 404
    idor_svc = await client.post(
        "/api/v1/marketing/audience/preview",
        headers=owner_a_h,
        json={"service_ids": [svc_b]},
    )
    assert idor_svc.status_code == 404

    idor_cli = await client.post(
        "/api/v1/marketing/audience/preview",
        headers=owner_a_h,
        json={"excluded_client_ids": [cli_b]},
    )
    assert idor_cli.status_code == 404

    idor_camp = await client.get(
        f"/api/v1/marketing/campaigns/{camp_a_id}",
        headers=owner_b_h,
    )
    assert idor_camp.status_code == 404

    # 4. RBAC Anti-Poaching: PROFESSIONAL recebe 403 em TODAS as rotas de marketing
    assert (await client.get("/api/v1/marketing/templates", headers=prof_a_h)).status_code == 403
    assert (
        await client.post(
            "/api/v1/marketing/templates",
            headers=prof_a_h,
            json={"name": "T", "message_body": "Oi"},
        )
    ).status_code == 403
    assert (
        await client.post("/api/v1/marketing/audience/preview", headers=prof_a_h, json={})
    ).status_code == 403
    assert (await client.get("/api/v1/marketing/campaigns", headers=prof_a_h)).status_code == 403
    assert (
        await client.post(
            "/api/v1/marketing/campaigns",
            headers=prof_a_h,
            json={"name": "C", "message_template": "Oi"},
        )
    ).status_code == 403
    assert (
        await client.get(f"/api/v1/marketing/campaigns/{camp_a_id}", headers=prof_a_h)
    ).status_code == 403
    assert (
        await client.post(
            f"/api/v1/marketing/campaigns/{camp_a_id}/cancel", headers=prof_a_h
        )
    ).status_code == 403
    assert (
        await client.patch(
            f"/api/v1/marketing/campaigns/{camp_a_id}/recipients/{rec_a_id}",
            headers=prof_a_h,
            json={"status": "SENT"},
        )
    ).status_code == 403

    # 5. RBAC RECEPTION: 403 em templates/preview/create/cancel, mas 200 ao listar e operar fila!
    assert (
        await client.get("/api/v1/marketing/templates", headers=reception_a_h)
    ).status_code == 403
    assert (
        await client.post(
            "/api/v1/marketing/audience/preview", headers=reception_a_h, json={}
        )
    ).status_code == 403
    assert (
        await client.post(
            "/api/v1/marketing/campaigns",
            headers=reception_a_h,
            json={"name": "C", "message_template": "Oi"},
        )
    ).status_code == 403
    assert (
        await client.post(
            f"/api/v1/marketing/campaigns/{camp_a_id}/cancel", headers=reception_a_h
        )
    ).status_code == 403

    rec_list = await client.get("/api/v1/marketing/campaigns", headers=reception_a_h)
    assert rec_list.status_code == 200
    assert len(rec_list.json()) == 1

    rec_detail = await client.get(
        f"/api/v1/marketing/campaigns/{camp_a_id}", headers=reception_a_h
    )
    assert rec_detail.status_code == 200

    rec_operate = await client.patch(
        f"/api/v1/marketing/campaigns/{camp_a_id}/recipients/{rec_a_id}",
        headers=reception_a_h,
        json={"status": "SKIPPED"},
    )
    assert rec_operate.status_code == 200
    assert rec_operate.json()["status"] == "SKIPPED"

    # Cria uma 2ª campanha para testar cancelamento pelo OWNER + bloqueio pós-cancelamento
    camp_cancel_target = (
        await client.post(
            "/api/v1/marketing/campaigns",
            headers=owner_a_h,
            json={
                "name": "Campanha Para Cancelar",
                "message_template": "Oi {primeiro_nome}!",
            },
        )
    ).json()
    cancel_res = await client.post(
        f"/api/v1/marketing/campaigns/{camp_cancel_target['id']}/cancel",
        headers=owner_a_h,
    )
    assert cancel_res.status_code == 200
    assert cancel_res.json()["status"] == "CANCELLED"

    patch_cancelled = await client.patch(
        f"/api/v1/marketing/campaigns/{camp_cancel_target['id']}/recipients/{camp_cancel_target['recipients'][0]['id']}",
        headers=reception_a_h,
        json={"status": "SENT"},
    )
    assert patch_cancelled.status_code == 409

    # 6. Governança SaaS: SuperAdmin desativa módulo whatsapp_marketing -> 403 MODULE_DISABLED
    await ensure_superadmin(
        db_session,
        email="super-mkt@saas.com",
        password="SuperPassword!123",
        name="Super Admin",
    )
    client.cookies.clear()
    sa_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "super-mkt@saas.com", "password": "SuperPassword!123"},
    )
    sa_h = {"Authorization": f"Bearer {sa_login.json()['access_token']}"}

    disable_mod = await client.patch(
        f"/api/v1/admin/studios/{studio_a_id}",
        headers=sa_h,
        json={"enabled_modules": ["piercing"]},
    )
    assert disable_mod.status_code == 200

    blocked_res = await client.get("/api/v1/marketing/campaigns", headers=owner_a_h)
    assert blocked_res.status_code == 403
    assert blocked_res.json()["code"] == "MODULE_DISABLED"
