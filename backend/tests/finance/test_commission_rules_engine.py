from __future__ import annotations

from decimal import Decimal

import pytest
from httpx import AsyncClient


async def _setup_pablo_and_isabela_env(client: AsyncClient) -> dict[str, str]:
    # Estúdio A (Pablo Owner + Isabela Piercer + Rita Recepção)
    res_a = await client.post(
        "/api/v1/studios/onboarding",
        json={
            "studio_name": "Pablo Piercing Studio A",
            "timezone": "America/Sao_Paulo",
            "owner_name": "Pablo Owner",
            "owner_email": "pablo@studio-a.com",
            "owner_password": "PasswordPablo!123",
        },
    )
    assert res_a.status_code == 201

    # Estúdio B (Rival isolado para validar anti-IDOR 404)
    res_b = await client.post(
        "/api/v1/studios/onboarding",
        json={
            "studio_name": "Studio Rival B",
            "timezone": "America/Sao_Paulo",
            "owner_name": "Renato Owner B",
            "owner_email": "renato@studio-b.com",
            "owner_password": "PasswordRenato!123",
        },
    )
    assert res_b.status_code == 201

    client.cookies.clear()
    login_a = await client.post(
        "/api/v1/auth/login",
        json={"email": "pablo@studio-a.com", "password": "PasswordPablo!123"},
    )
    pablo_token = login_a.json()["access_token"]
    pablo_headers = {"Authorization": f"Bearer {pablo_token}"}

    # Configura Cartão de Crédito em exatos 4.00% para testes determinísticos de taxa
    pms = (
        await client.get(
            "/api/v1/studios/current/payment-methods", headers=pablo_headers
        )
    ).json()
    cc_cfg = next(p for p in pms if p["method"] == "CREDIT_CARD")
    await client.put(
        f"/api/v1/studios/current/payment-methods/{cc_cfg['id']}",
        headers=pablo_headers,
        json={"fee_percentage": "4.00", "fixed_fee": "0.00"},
    )

    # Cadastra Isabela: padrão 50% serviço, 0% produto
    isabela_res = await client.post(
        "/api/v1/team",
        headers=pablo_headers,
        json={
            "name": "Isabela Piercer",
            "email": "isabela@studio-a.com",
            "password": "PasswordIsa!123",
            "role": "PROFESSIONAL",
            "commission_service_pct": "50.00",
            "commission_product_pct": "0.00",
        },
    )
    assert isabela_res.status_code == 201
    isabela_id = isabela_res.json()["user_id"]

    rec_res = await client.post(
        "/api/v1/team",
        headers=pablo_headers,
        json={
            "name": "Rita Recepção",
            "email": "rita@studio-a.com",
            "password": "PasswordRita!123",
            "role": "RECEPTION",
        },
    )
    assert rec_res.status_code == 201

    # Catálogo de Serviços:
    # 1) Perfuração Helix (PIERCING, R$ 100,00, downsize 35 dias)
    svc_helix = await client.post(
        "/api/v1/piercing/services",
        headers=pablo_headers,
        json={
            "name": "Perfuração Helix",
            "service_category": "PIERCING",
            "anatomical_site": "Helix",
            "duration_minutes": 30,
            "base_price": "100.00",
            "return_days_downsize": 35,
        },
    )
    assert svc_helix.status_code == 201

    # 2) Recolocação pós-exame (REINSERTION, R$ 40,00, sem downsize)
    svc_reins = await client.post(
        "/api/v1/piercing/services",
        headers=pablo_headers,
        json={
            "name": "Recolocação pós-exame",
            "service_category": "REINSERTION",
            "anatomical_site": "Geral",
            "duration_minutes": 15,
            "base_price": "40.00",
        },
    )
    assert svc_reins.status_code == 201
    assert svc_reins.json()["return_days_downsize"] is None

    # 3) Troca de Joia (JEWELRY_CHANGE, R$ 50,00, return_days_downsize=0)
    svc_change = await client.post(
        "/api/v1/piercing/services",
        headers=pablo_headers,
        json={
            "name": "Troca de Joia Atualização",
            "service_category": "JEWELRY_CHANGE",
            "anatomical_site": "Orelha",
            "duration_minutes": 20,
            "base_price": "50.00",
            "return_days_downsize": 0,
        },
    )
    assert svc_change.status_code == 201

    # Produto: Labret Titânio (R$ 100,00 venda, R$ 25,00 custo)
    prod_labret = await client.post(
        "/api/v1/piercing/products",
        headers=pablo_headers,
        json={
            "sku": "TIT-LABRET-8MM",
            "name": "Labret Titânio",
            "item_type": "JEWELRY",
            "material": "Titânio ASTM F136",
            "cost_price": "25.00",
            "sale_price": "100.00",
            "initial_stock": 20,
            "min_stock_alert": 2,
        },
    )
    assert prod_labret.status_code == 201

    cli_res = await client.post(
        "/api/v1/clients",
        headers=pablo_headers,
        json={
            "full_name": "Camila Cliente",
            "whatsapp": "(11) 96666-1234",
            "birth_date": "1995-05-10",
        },
    )
    assert cli_res.status_code == 201

    client.cookies.clear()
    isa_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "isabela@studio-a.com", "password": "PasswordIsa!123"},
    )
    isabela_token = isa_login.json()["access_token"]

    client.cookies.clear()
    rita_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "rita@studio-a.com", "password": "PasswordRita!123"},
    )
    rita_token = rita_login.json()["access_token"]

    client.cookies.clear()
    b_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "renato@studio-b.com", "password": "PasswordRenato!123"},
    )
    owner_b_token = b_login.json()["access_token"]

    return {
        "pablo_token": pablo_token,
        "isabela_token": isabela_token,
        "isabela_id": isabela_id,
        "rita_token": rita_token,
        "owner_b_token": owner_b_token,
        "helix_id": svc_helix.json()["id"],
        "reinsertion_id": svc_reins.json()["id"],
        "change_id": svc_change.json()["id"],
        "labret_id": prod_labret.json()["id"],
        "client_id": cli_res.json()["id"],
    }


@pytest.mark.asyncio
async def test_pablo_and_isabela_real_world_scenario_zero_pct_and_100_pct_fee_deduction(
    client: AsyncClient,
) -> None:
    """
    1. Cenário Real Completo (Pablo & Isabela):
       - Padrão Isabela: 50% serviço, 0% produto
       - Regras personalizadas Isabela: JEWELRY_CHANGE = 100%, REINSERTION = 100%
       - Venda única:
         * 1x Perfuração Helix (R$ 100,00) -> R$ 50,00 Isabela / R$ 50,00 estúdio
         * 1x Labret Titânio (R$ 100,00) -> R$ 0,00 Isabela (sem linha PENDING em commissions!) / R$ 100,00 estúdio
         * 1x Recolocação pós-exame (R$ 40,00) -> R$ 40,00 Isabela (100%) / R$ 0,00 estúdio
       - Total comissões pendentes Isabela = R$ 90,00 (exatamente 2 linhas em commissions) e DRE consistente.
    """
    ctx = await _setup_pablo_and_isabela_env(client)
    pablo = {"Authorization": f"Bearer {ctx['pablo_token']}"}
    isabela = {"Authorization": f"Bearer {ctx['isabela_token']}"}
    rita = {"Authorization": f"Bearer {ctx['rita_token']}"}

    r_change = await client.post(
        "/api/v1/finance/commission-rules",
        headers=pablo,
        json={
            "name": "Troca de joia 100% Isabela",
            "professional_id": ctx["isabela_id"],
            "target_type": "SERVICE_CATEGORY",
            "service_category": "JEWELRY_CHANGE",
            "commission_pct": "100.00",
        },
    )
    assert r_change.status_code == 201
    assert Decimal(r_change.json()["studio_pct"]) == Decimal("0.00")

    r_reins = await client.post(
        "/api/v1/finance/commission-rules",
        headers=pablo,
        json={
            "name": "Recolocação 100% Isabela",
            "professional_id": ctx["isabela_id"],
            "target_type": "SERVICE_CATEGORY",
            "service_category": "REINSERTION",
            "commission_pct": "100.00",
        },
    )
    assert r_reins.status_code == 201

    # Fecha venda única de R$ 240,00 no PIX
    sale_res = await client.post(
        "/api/v1/finance/sales",
        headers=pablo,
        json={
            "client_id": ctx["client_id"],
            "professional_id": ctx["isabela_id"],
            "items": [
                {"item_kind": "PIERCING_SERVICE", "service_id": ctx["helix_id"]},
                {"item_kind": "PIERCING_PRODUCT", "product_id": ctx["labret_id"]},
                {"item_kind": "PIERCING_SERVICE", "service_id": ctx["reinsertion_id"]},
            ],
            "payments": [{"method": "PIX", "amount": "240.00"}],
        },
    )
    assert sale_res.status_code == 201
    sale_json = sale_res.json()
    sale_id = sale_json["id"]

    # Verifica snapshots gravados em sale_items (inclusive no item 0.00%!)
    items_by_desc = {it["description_snapshot"]: it for it in sale_json["items"]}
    assert Decimal(items_by_desc["Perfuração Helix"]["commission_pct_snapshot"]) == Decimal("50.00")
    assert Decimal(items_by_desc["Perfuração Helix"]["commission_amount"]) == Decimal("50.00")
    assert "50%" in items_by_desc["Perfuração Helix"]["commission_rule_label"]

    assert Decimal(items_by_desc["Labret Titânio"]["commission_pct_snapshot"]) == Decimal("0.00")
    assert Decimal(items_by_desc["Labret Titânio"]["commission_amount"]) == Decimal("0.00")
    assert "0%" in items_by_desc["Labret Titânio"]["commission_rule_label"]

    assert Decimal(items_by_desc["Recolocação pós-exame"]["commission_pct_snapshot"]) == Decimal("100.00")
    assert Decimal(items_by_desc["Recolocação pós-exame"]["commission_amount"]) == Decimal("40.00")
    assert "100%" in items_by_desc["Recolocação pós-exame"]["commission_rule_label"]

    # RECEPTION não vê custos nem comissões na leitura da venda
    sale_staff = await client.get(f"/api/v1/finance/sales/{sale_id}", headers=rita)
    assert sale_staff.status_code == 200
    assert all("commission_amount" not in it for it in sale_staff.json()["items"])

    # Extrato da Isabela: exatamente 2 linhas PENDING somando R$ 90,00 (sem poluir com R$ 0,00)
    isa_comms = (
        await client.get("/api/v1/finance/my-commissions", headers=isabela)
    ).json()
    assert Decimal(isa_comms["pending_total"]) == Decimal("90.00")
    assert len(isa_comms["items"]) == 2
    assert all(it["commission_rule_label"] is not None for it in isa_comms["items"])

    # DRE Executivo consistente: Receita R$ 240 - Taxa R$ 0 - CMV R$ 25 - Comissões R$ 90 = Lucro Líquido R$ 125,00
    dash = (await client.get("/api/v1/finance/dashboard", headers=pablo)).json()
    assert Decimal(dash["gross_revenue"]) == Decimal("240.00")
    assert Decimal(dash["jewelry_cogs_total"]) == Decimal("25.00")
    assert Decimal(dash["commissions_generated_total"]) == Decimal("90.00")
    assert Decimal(dash["commissions_pending_total"]) == Decimal("90.00")
    assert Decimal(dash["estimated_net_profit"]) == Decimal("125.00")

    # Valida também 100% com commission_deducts_payment_fee = True (Troca de Joia R$ 50 no Crédito 4% -> taxa R$ 2 -> líquido R$ 48)
    await client.patch(
        "/api/v1/studios/current",
        headers=pablo,
        json={"commission_deducts_payment_fee": True},
    )
    sale_card = await client.post(
        "/api/v1/finance/sales",
        headers=pablo,
        json={
            "professional_id": ctx["isabela_id"],
            "items": [
                {"item_kind": "PIERCING_SERVICE", "service_id": ctx["change_id"]}
            ],
            "payments": [{"method": "CREDIT_CARD", "amount": "50.00"}],
        },
    )
    assert sale_card.status_code == 201
    assert Decimal(sale_card.json()["items"][0]["commission_amount"]) == Decimal("48.00")


@pytest.mark.asyncio
async def test_precedence_hierarchy_and_immutable_snapshots(
    client: AsyncClient,
) -> None:
    """
    2. Hierarquia de Precedência (5 níveis para serviço e 5 níveis para produto)
    3. Snapshot Imutável após edição da regra
    """
    ctx = await _setup_pablo_and_isabela_env(client)
    pablo = {"Authorization": f"Bearer {ctx['pablo_token']}"}
    isabela = {"Authorization": f"Bearer {ctx['isabela_token']}"}

    async def _preview_service() -> dict:
        r = await client.get(
            "/api/v1/finance/commission-rules/resolve-preview",
            headers=pablo,
            params={
                "professional_id": ctx["isabela_id"],
                "item_kind": "PIERCING_SERVICE",
                "service_id": ctx["helix_id"],
            },
        )
        assert r.status_code == 200
        return r.json()

    async def _preview_product() -> dict:
        r = await client.get(
            "/api/v1/finance/commission-rules/resolve-preview",
            headers=pablo,
            params={
                "professional_id": ctx["isabela_id"],
                "item_kind": "PIERCING_PRODUCT",
                "product_id": ctx["labret_id"],
            },
        )
        assert r.status_code == 200
        return r.json()

    # Nível 5: Fallback do vínculo (50% serviço, 0% produto)
    p5_svc = await _preview_service()
    assert Decimal(p5_svc["commission_pct"]) == Decimal("50.00")
    assert p5_svc["source"] == "MEMBERSHIP_DEFAULT"

    p5_prod = await _preview_product()
    assert Decimal(p5_prod["commission_pct"]) == Decimal("0.00")
    assert p5_prod["source"] == "MEMBERSHIP_DEFAULT"

    # Nível 4: Regra global do estúdio por categoria/tipo (60% PIERCING, 5% JEWELRY)
    await client.post(
        "/api/v1/finance/commission-rules",
        headers=pablo,
        json={
            "name": "Global Perfurações 60%",
            "professional_id": None,
            "target_type": "SERVICE_CATEGORY",
            "service_category": "PIERCING",
            "commission_pct": "60.00",
        },
    )
    await client.post(
        "/api/v1/finance/commission-rules",
        headers=pablo,
        json={
            "name": "Global Joias 5%",
            "professional_id": None,
            "target_type": "PRODUCT_TYPE",
            "product_item_type": "JEWELRY",
            "commission_pct": "5.00",
        },
    )
    assert Decimal((await _preview_service())["commission_pct"]) == Decimal("60.00")
    assert Decimal((await _preview_product())["commission_pct"]) == Decimal("5.00")

    # Nível 3: Regra global do estúdio por item específico (65% Helix, 8% Labret)
    await client.post(
        "/api/v1/finance/commission-rules",
        headers=pablo,
        json={
            "name": "Global Helix 65%",
            "professional_id": None,
            "target_type": "SERVICE",
            "service_id": ctx["helix_id"],
            "commission_pct": "65.00",
        },
    )
    await client.post(
        "/api/v1/finance/commission-rules",
        headers=pablo,
        json={
            "name": "Global Labret 8%",
            "professional_id": None,
            "target_type": "PRODUCT",
            "product_id": ctx["labret_id"],
            "commission_pct": "8.00",
        },
    )
    assert Decimal((await _preview_service())["commission_pct"]) == Decimal("65.00")
    assert Decimal((await _preview_product())["commission_pct"]) == Decimal("8.00")

    # Nível 2: Regra da profissional por categoria/tipo (80% PIERCING, 12% JEWELRY)
    await client.post(
        "/api/v1/finance/commission-rules",
        headers=pablo,
        json={
            "name": "Isabela Perfurações 80%",
            "professional_id": ctx["isabela_id"],
            "target_type": "SERVICE_CATEGORY",
            "service_category": "PIERCING",
            "commission_pct": "80.00",
        },
    )
    await client.post(
        "/api/v1/finance/commission-rules",
        headers=pablo,
        json={
            "name": "Isabela Joias 12%",
            "professional_id": ctx["isabela_id"],
            "target_type": "PRODUCT_TYPE",
            "product_item_type": "JEWELRY",
            "commission_pct": "12.00",
        },
    )
    assert Decimal((await _preview_service())["commission_pct"]) == Decimal("80.00")
    assert Decimal((await _preview_product())["commission_pct"]) == Decimal("12.00")

    # Nível 1: Regra da profissional por item específico (100% Helix, 20% Labret)
    r1_svc = await client.post(
        "/api/v1/finance/commission-rules",
        headers=pablo,
        json={
            "name": "Isabela Helix Especial 100%",
            "professional_id": ctx["isabela_id"],
            "target_type": "SERVICE",
            "service_id": ctx["helix_id"],
            "commission_pct": "100.00",
        },
    )
    r1_svc_id = r1_svc.json()["id"]

    await client.post(
        "/api/v1/finance/commission-rules",
        headers=pablo,
        json={
            "name": "Isabela Labret Especial 20%",
            "professional_id": ctx["isabela_id"],
            "target_type": "PRODUCT",
            "product_id": ctx["labret_id"],
            "commission_pct": "20.00",
        },
    )
    p1_svc = await _preview_service()
    assert Decimal(p1_svc["commission_pct"]) == Decimal("100.00")
    assert p1_svc["source"] == "PROFESSIONAL_SERVICE"
    assert Decimal((await _preview_product())["commission_pct"]) == Decimal("20.00")

    # 3. Snapshot Imutável: fecha venda com a regra de 100% em vigor -> comissão = R$ 100,00
    sale_before = await client.post(
        "/api/v1/finance/sales",
        headers=pablo,
        json={
            "professional_id": ctx["isabela_id"],
            "items": [
                {"item_kind": "PIERCING_SERVICE", "service_id": ctx["helix_id"]}
            ],
            "payments": [{"method": "PIX", "amount": "100.00"}],
        },
    )
    assert sale_before.status_code == 201
    sale_before_id = sale_before.json()["id"]
    frozen_label = sale_before.json()["items"][0]["commission_rule_label"]
    assert "100%" in frozen_label

    # Agora o dono altera a regra de 100% para 70%
    patch_res = await client.patch(
        f"/api/v1/finance/commission-rules/{r1_svc_id}",
        headers=pablo,
        json={
            "name": "Isabela Helix Renegociada 70%",
            "commission_pct": "70.00",
        },
    )
    assert patch_res.status_code == 200
    assert Decimal(patch_res.json()["commission_pct"]) == Decimal("70.00")
    assert Decimal(patch_res.json()["studio_pct"]) == Decimal("30.00")

    # Nova venda reflete os 70% (R$ 70,00), enquanto a venda anterior permanece intacta em R$ 100,00!
    sale_after = await client.post(
        "/api/v1/finance/sales",
        headers=pablo,
        json={
            "professional_id": ctx["isabela_id"],
            "items": [
                {"item_kind": "PIERCING_SERVICE", "service_id": ctx["helix_id"]}
            ],
            "payments": [{"method": "PIX", "amount": "100.00"}],
        },
    )
    assert sale_after.status_code == 201
    assert Decimal(sale_after.json()["items"][0]["commission_amount"]) == Decimal("70.00")

    check_old_sale = await client.get(
        f"/api/v1/finance/sales/{sale_before_id}", headers=pablo
    )
    assert Decimal(check_old_sale.json()["items"][0]["commission_pct_snapshot"]) == Decimal("100.00")
    assert Decimal(check_old_sale.json()["items"][0]["commission_amount"]) == Decimal("100.00")
    assert check_old_sale.json()["items"][0]["commission_rule_label"] == frozen_label

    isa_all = (
        await client.get("/api/v1/finance/my-commissions", headers=isabela)
    ).json()
    comm_by_sale = {c["sale_id"]: c for c in isa_all["items"]}
    assert Decimal(comm_by_sale[sale_before_id]["commission_amount"]) == Decimal("100.00")
    assert comm_by_sale[sale_before_id]["commission_rule_label"] == frozen_label
    assert Decimal(comm_by_sale[sale_after.json()["id"]]["commission_amount"]) == Decimal("70.00")


@pytest.mark.asyncio
async def test_conflict_409_rbac_403_multi_tenant_404_and_no_downsize_on_reinsertion(
    client: AsyncClient,
) -> None:
    """
    4. Conflito de regra duplicada ativa (409), RBAC (403 para RECEPTION e PROFESSIONAL)
       e isolamento multi-tenant (Studio A vs Studio B retornando 404).
    5. Categoria sem Downsize: procedimento de REINSERTION / JEWELRY_CHANGE não gera downsize_reminder_date.
    """
    ctx = await _setup_pablo_and_isabela_env(client)
    pablo = {"Authorization": f"Bearer {ctx['pablo_token']}"}
    isabela = {"Authorization": f"Bearer {ctx['isabela_token']}"}
    rita = {"Authorization": f"Bearer {ctx['rita_token']}"}
    owner_b = {"Authorization": f"Bearer {ctx['owner_b_token']}"}

    # Cria regra ativa global para REINSERTION
    created = await client.post(
        "/api/v1/finance/commission-rules",
        headers=pablo,
        json={
            "name": "Recolocação Global 100%",
            "professional_id": None,
            "target_type": "SERVICE_CATEGORY",
            "service_category": "REINSERTION",
            "commission_pct": "100.00",
        },
    )
    assert created.status_code == 201
    rule_id = created.json()["id"]

    # Tentar cadastrar segunda regra ativa idêntica -> 409 COMMISSION_RULE_CONFLICT
    dup_global = await client.post(
        "/api/v1/finance/commission-rules",
        headers=pablo,
        json={
            "name": "Duplicada Global",
            "professional_id": None,
            "target_type": "SERVICE_CATEGORY",
            "service_category": "REINSERTION",
            "commission_pct": "80.00",
        },
    )
    assert dup_global.status_code == 409
    assert dup_global.json()["code"] == "COMMISSION_RULE_CONFLICT"

    # RBAC: RECEPTION e PROFESSIONAL bloqueados com 403 em todas as rotas de commission-rules
    for staff in (rita, isabela):
        assert (
            await client.get("/api/v1/finance/commission-rules", headers=staff)
        ).status_code == 403
        assert (
            await client.get(
                "/api/v1/finance/commission-rules/resolve-preview",
                headers=staff,
                params={
                    "professional_id": ctx["isabela_id"],
                    "item_kind": "PIERCING_SERVICE",
                    "service_id": ctx["helix_id"],
                },
            )
        ).status_code == 403
        assert (
            await client.post(
                "/api/v1/finance/commission-rules",
                headers=staff,
                json={
                    "name": "Tentativa Staff",
                    "target_type": "PRODUCT_TYPE",
                    "product_item_type": "JEWELRY",
                    "commission_pct": "50.00",
                },
            )
        ).status_code == 403
        assert (
            await client.patch(
                f"/api/v1/finance/commission-rules/{rule_id}",
                headers=staff,
                json={"commission_pct": "90.00"},
            )
        ).status_code == 403
        assert (
            await client.delete(
                f"/api/v1/finance/commission-rules/{rule_id}", headers=staff
            )
        ).status_code == 403

    # Multi-Tenant Anti-IDOR: Studio B não enxerga regras do Studio A e recebe 404 em mutações/referências cruzadas
    list_b = await client.get("/api/v1/finance/commission-rules", headers=owner_b)
    assert list_b.status_code == 200
    assert list_b.json() == []

    assert (
        await client.patch(
            f"/api/v1/finance/commission-rules/{rule_id}",
            headers=owner_b,
            json={"commission_pct": "10.00"},
        )
    ).status_code == 404
    assert (
        await client.delete(
            f"/api/v1/finance/commission-rules/{rule_id}", headers=owner_b
        )
    ).status_code == 404
    assert (
        await client.post(
            "/api/v1/finance/commission-rules",
            headers=owner_b,
            json={
                "name": "Invasão Serviço A",
                "target_type": "SERVICE",
                "service_id": ctx["helix_id"],
                "commission_pct": "50.00",
            },
        )
    ).status_code == 404
    assert (
        await client.post(
            "/api/v1/finance/commission-rules",
            headers=owner_b,
            json={
                "name": "Invasão Profissional A",
                "professional_id": ctx["isabela_id"],
                "target_type": "SERVICE_CATEGORY",
                "service_category": "PIERCING",
                "commission_pct": "50.00",
            },
        )
    ).status_code == 404

    # Soft delete libera criação de nova regra ativa para o mesmo alvo e grava auditoria
    del_res = await client.delete(
        f"/api/v1/finance/commission-rules/{rule_id}", headers=pablo
    )
    assert del_res.status_code == 204

    recreate = await client.post(
        "/api/v1/finance/commission-rules",
        headers=pablo,
        json={
            "name": "Recolocação Global Recriada 95%",
            "professional_id": None,
            "target_type": "SERVICE_CATEGORY",
            "service_category": "REINSERTION",
            "commission_pct": "95.00",
        },
    )
    assert recreate.status_code == 201

    audit = await client.get(
        "/api/v1/audit-logs?entity_name=commission_rules", headers=pablo
    )
    assert audit.status_code == 200
    assert audit.json()["total"] >= 3

    # 5. Procedimentos de REINSERTION (downsize=None) e JEWELRY_CHANGE (downsize=0) NÃO geram downsize_reminder_date
    proc_reins = await client.post(
        "/api/v1/piercing/procedures",
        headers=isabela,
        json={
            "client_id": ctx["client_id"],
            "service_id": ctx["reinsertion_id"],
            "anatomical_site_detail": "Helix direito - recolocação pós-ressonância",
        },
    )
    assert proc_reins.status_code == 201
    assert proc_reins.json()["downsize_reminder_date"] is None

    proc_change = await client.post(
        "/api/v1/piercing/procedures",
        headers=isabela,
        json={
            "client_id": ctx["client_id"],
            "service_id": ctx["change_id"],
            "jewelry_product_id": ctx["labret_id"],
            "anatomical_site_detail": "Lóbulo esquerdo - atualização de joia",
        },
    )
    assert proc_change.status_code == 201
    assert proc_change.json()["downsize_reminder_date"] is None

    reminders = await client.get(
        "/api/v1/piercing/procedures/downsize-reminders",
        headers=pablo,
        params={"window": "all_pending"},
    )
    assert reminders.status_code == 200
    assert reminders.json() == []
