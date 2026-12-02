from __future__ import annotations

from httpx import AsyncClient
import pytest


@pytest.mark.asyncio
async def test_sale_receipt_aftercare_cost_omission_and_audit_logs_rbac_anti_idor(
    client: AsyncClient,
) -> None:
    # 1. Estúdio A: cria OWNER, RECEPTION e PROFESSIONAL
    onboard_a = await client.post(
        "/api/v1/studios/onboarding",
        json={
            "studio_name": "Aurora Body Piercing",
            "phone": "11988887777",
            "document": "12.345.678/0001-99",
            "owner_name": "Paula Owner",
            "owner_email": "paula@aurora.com.br",
            "owner_password": "PaulaPassword!123",
        },
    )
    assert onboard_a.status_code == 201

    owner_a_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "paula@aurora.com.br", "password": "PaulaPassword!123"},
    )
    owner_a_token = owner_a_login.json()["access_token"]
    owner_a_headers = {"Authorization": f"Bearer {owner_a_token}"}

    rec_res = await client.post(
        "/api/v1/team",
        headers=owner_a_headers,
        json={
            "name": "Clara Recepção",
            "email": "clara@aurora.com.br",
            "password": "ClaraPassword!123",
            "role": "RECEPTION",
        },
    )
    assert rec_res.status_code == 201

    prof_res = await client.post(
        "/api/v1/team",
        headers=owner_a_headers,
        json={
            "name": "Diego Piercer",
            "email": "diego@aurora.com.br",
            "password": "DiegoPassword!123",
            "role": "PROFESSIONAL",
            "commission_service_pct": "40.00",
            "commission_product_pct": "10.00",
        },
    )
    assert prof_res.status_code == 201
    diego_user_id = prof_res.json()["user_id"]

    rec_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "clara@aurora.com.br", "password": "ClaraPassword!123"},
    )
    rec_headers = {"Authorization": f"Bearer {rec_login.json()['access_token']}"}

    prof_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "diego@aurora.com.br", "password": "DiegoPassword!123"},
    )
    prof_headers = {"Authorization": f"Bearer {prof_login.json()['access_token']}"}

    # 2. Estúdio B para teste estrito de isolamento anti-IDOR
    onboard_b = await client.post(
        "/api/v1/studios/onboarding",
        json={
            "studio_name": "Outro Estúdio Isolado",
            "owner_name": "Bruno Rival",
            "owner_email": "bruno@outro.com.br",
            "owner_password": "BrunoPassword!123",
        },
    )
    assert onboard_b.status_code == 201
    owner_b_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "bruno@outro.com.br", "password": "BrunoPassword!123"},
    )
    owner_b_headers = {"Authorization": f"Bearer {owner_b_login.json()['access_token']}"}

    # 3. Cadastra cliente, serviço com aftercare + downsize e joia com custo confidencial no Estúdio A
    client_res = await client.post(
        "/api/v1/clients",
        headers=owner_a_headers,
        json={
            "full_name": "Mariana Alves",
            "whatsapp": "(11) 97777-6655",
            "birth_date": "1998-04-12",
            "lead_source": "INSTAGRAM",
        },
    )
    assert client_res.status_code == 201
    mariana_id = client_res.json()["id"]

    svc_res = await client.post(
        "/api/v1/piercing/services",
        headers=owner_a_headers,
        json={
            "name": "Perfuração Helix",
            "anatomical_site": "Orelha - Cartilagem",
            "duration_minutes": 30,
            "base_price": "120.00",
            "return_days_downsize": 45,
            "aftercare_instructions": "Higienizar 2x ao dia com soro fisiológico 0,9% estéril e secar com gaze.",
        },
    )
    assert svc_res.status_code == 201
    svc_id = svc_res.json()["id"]

    prod_res = await client.post(
        "/api/v1/piercing/products",
        headers=owner_a_headers,
        json={
            "name": "Labret Titânio ASTM F136 8mm",
            "item_type": "JEWELRY",
            "material": "Titânio ASTM F136",
            "cost_price": "28.50",
            "sale_price": "110.00",
            "initial_stock": 10,
            "min_stock_alert": 2,
        },
    )
    assert prod_res.status_code == 201
    prod_id = prod_res.json()["id"]

    # 4. Fecha venda no PDV como RECEPTION
    sale_res = await client.post(
        "/api/v1/finance/sales",
        headers=rec_headers,
        json={
            "client_id": mariana_id,
            "professional_id": diego_user_id,
            "items": [
                {
                    "item_kind": "PIERCING_SERVICE",
                    "service_id": svc_id,
                    "quantity": 1,
                },
                {
                    "item_kind": "PIERCING_PRODUCT",
                    "product_id": prod_id,
                    "quantity": 1,
                },
            ],
            "payments": [{"method": "PIX", "amount": "230.00"}],
        },
    )
    assert sale_res.status_code == 201
    sale_id = sale_res.json()["id"]

    # 5. Verifica Comprovante (/receipt) como RECEPTION e OWNER, bloqueio PROFESSIONAL (403) e anti-IDOR Estúdio B (404)
    receipt_rec = await client.get(
        f"/api/v1/finance/sales/{sale_id}/receipt", headers=rec_headers
    )
    assert receipt_rec.status_code == 200
    rdata = receipt_rec.json()
    assert rdata["studio_name"] == "Aurora Body Piercing"
    assert rdata["client_name"] == "Mariana Alves"
    assert rdata["client_whatsapp"] == "11977776655"
    assert len(rdata["aftercare_guides"]) == 1
    assert "soro fisiológico" in rdata["aftercare_guides"][0]["aftercare_instructions"]
    assert rdata["downsize_reminder_date"] is not None

    # Garante ausência estrita de qualquer campo de custo, taxa interna ou comissão no payload do recibo
    serialized_receipt = receipt_rec.text
    for forbidden_key in (
        "cost_price",
        "unit_cost_snapshot",
        "total_cost_snapshot",
        "commission",
        "fee_amount",
        "28.50",
    ):
        assert forbidden_key not in serialized_receipt

    assert (
        await client.get(
            f"/api/v1/finance/sales/{sale_id}/receipt", headers=owner_a_headers
        )
    ).status_code == 200
    assert (
        await client.get(
            f"/api/v1/finance/sales/{sale_id}/receipt", headers=prof_headers
        )
    ).status_code == 403
    assert (
        await client.get(
            f"/api/v1/finance/sales/{sale_id}/receipt", headers=owner_b_headers
        )
    ).status_code == 404

    # 6. Gera evento READ_SENSITIVE de anamnese e valida endpoint /api/v1/audit-logs
    templates_res = await client.get(
        "/api/v1/anamnesis/templates", headers=owner_a_headers
    )
    tpl_id = templates_res.json()[0]["id"]

    rec_anam = await client.post(
        "/api/v1/anamnesis/records",
        headers=rec_headers,
        json={
            "client_id": mariana_id,
            "template_id": tpl_id,
            "answers": {
                "allergies": {"value": False, "details": ""},
                "diabetes": False,
                "blood_pressure": False,
                "coagulation_disorders": False,
                "keloid_history": False,
                "medications": "",
                "pregnant_or_nursing": False,
                "infectious_diseases": False,
                "fed_recently": True,
                "additional_notes": "",
            },
            "consent_accepted": True,
            "signature_payload": "ASSINATURA NOMINAL: Mariana Costa",
        },
    )
    assert rec_anam.status_code == 201
    anam_id = rec_anam.json()["id"]

    # Leitura detalhada dispara READ_SENSITIVE
    detail_anam = await client.get(
        f"/api/v1/anamnesis/records/{anam_id}", headers=prof_headers
    )
    assert detail_anam.status_code == 200

    # RBAC: RECEPTION e PROFESSIONAL devem receber 403 em /audit-logs
    assert (await client.get("/api/v1/audit-logs", headers=rec_headers)).status_code == 403
    assert (await client.get("/api/v1/audit-logs", headers=prof_headers)).status_code == 403

    # OWNER do Estúdio A visualiza os eventos filtrados (incluindo READ_SENSITIVE do Diego)
    audit_owner_a = await client.get(
        "/api/v1/audit-logs?action=READ_SENSITIVE", headers=owner_a_headers
    )
    assert audit_owner_a.status_code == 200
    page_a = audit_owner_a.json()
    assert page_a["total"] >= 1
    assert page_a["items"][0]["action"] == "READ_SENSITIVE"
    assert page_a["items"][0]["actor_user_id"] == diego_user_id
    assert page_a["items"][0]["entity_id"] == anam_id

    # Anti-IDOR: OWNER do Estúdio B jamais enxerga os logs do Estúdio A
    audit_owner_b = await client.get(
        "/api/v1/audit-logs?action=READ_SENSITIVE", headers=owner_b_headers
    )
    assert audit_owner_b.status_code == 200
    assert audit_owner_b.json()["total"] == 0
