# Changelog

Todas as mudanças relevantes deste projeto são documentadas neste arquivo.
O formato segue o padrão [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/).

---

## [1.0.0] - 2026-11-27 — Fase 5: Governança de Documentação Viva, Hardening Pré-Produção & Acabamento Comercial

### Adicionado
- **Governança & Documentação Viva (Regra 2):**
  - Diretriz permanente em `AGENTS.md` e `.agent/rules/project-rules.md` exigindo sincronização contínua de `README.md`, `docs/ARCHITECTURE.md`, `docs/DATABASE.md` e `CHANGELOG.md`.
  - Criação integral de `docs/ARCHITECTURE.md` (arquitetura modular, fluxos de segurança, matriz RBAC e mapa completo de rotas) e `docs/DATABASE.md` (diagrama `erDiagram` Mermaid, dicionário das 21 tabelas, índices parciais, constraints `CHECK` e regras ACID).
- **Recuperação e Alteração de Senha com E-mail Transacional (`core/mailer.py` + `auth`):**
  - Provedor de e-mail plugável (`MAIL_PROVIDER=console|smtp` com suporte a `STARTTLS`).
  - Migration `20261127_0005` criando `password_reset_tokens` (hash SHA-256 único, TTL de 30 minutos e uso único).
  - Fluxo completo `POST /api/v1/auth/forgot-password` (anti-enumeração), `POST /api/v1/auth/reset-password` (revogação global de `refresh_tokens` do usuário e auditoria `PASSWORD_RESET`) e `POST /api/v1/auth/change-password` (desconexão de outros dispositivos ativos e auditoria `PASSWORD_CHANGED`).
  - Telas `/esqueci-senha`, `/redefinir-senha` e `/account` ("Minha Conta & Segurança") no frontend.
- **Comprovante de Venda + Orientações Pós-Piercing:**
  - Endpoint `GET /api/v1/finance/sales/{sale_id}/receipt` (`OWNER` e `RECEPTION`) isolado por `studio_id`, consolidando itens, sinal abatido, pagamentos, instruções `aftercare_instructions` e data recomendada de retorno para *downsize*, omitindo estritamente custos, taxas internas e comissões.
  - Modal `SaleReceiptModal.tsx` integrado ao PDV e ao Caixa com impressão limpa (`@media print` / salvar PDF) e envio formatado em 1 clique para o WhatsApp do cliente.
- **Visualizador de Auditoria LGPD (`OWNER`):**
  - Endpoint paginado `GET /api/v1/audit-logs` e página `/audit-logs` (`AuditLogsPage.tsx`) com filtros por ação (`READ_SENSITIVE`, `REFUND`, `SOFT_DELETE`, `PASSWORD_RESET`, etc.), entidade, autor e período no fuso do estúdio.
- **Hardening de Produção & Resiliência Operacional:**
  - Proteção anti-spoofing em `get_client_ip(request)` validando `TRUSTED_PROXY_IPS` (IPs e CIDRs) antes de confiar em `X-Forwarded-For` / `X-Real-IP`.
  - Headers HTTP `Permissions-Policy`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy` e `Strict-Transport-Security` (em produção), além de bloqueio fail-fast para `CORS_ORIGINS=*` com credenciais e `JWT_SECRET_KEY` padrão em produção.
  - Healthchecks operacionais `GET /health/live` e `GET /health/ready` (`SELECT 1` com retorno `503` seguro sem vazamento de credenciais).
  - `ErrorBoundary` global e tela dedicada `StudioBlockedScreen` quando o estúdio retorna `403 STUDIO_SUSPENDED` ou `STUDIO_INACTIVE`.

---

## [0.4.0] - 2026-11-27 — Fase 4: PDV, Baixa Atômica de Estoque, Comissões, Livro-Caixa Imutável e Dashboard DRE

### Adicionado
- Migration `20261127_0004` criando `sales`, `sale_items`, `payments`, `financial_transactions` e `commissions` com precisão estrita `NUMERIC(12,2)` / `Decimal` (`ROUND_HALF_UP`).
- Integração de sinais (`POST /api/v1/appointments/{id}/deposit` e `/deposit/refund`) diretamente com `payments` e `financial_transactions`.
- Checkout de PDV (`POST /api/v1/finance/sales`) avulso ou vinculado a agendamento, com trava ordenada `SELECT ... FOR UPDATE` no estoque, abatimento automático de sinal sem duplicidade contábil, split de pagamentos e cálculo de taxas.
- Motor de comissões separando `%` de serviço e `%` de produto, respeitando `commission_deducts_payment_fee`, liquidação em lote (`POST /api/v1/finance/commissions/payout`) e extrato individual (`/my-commissions`).
- Estorno contábil completo (`POST /api/v1/finance/sales/{id}/refund`) devolvendo estoque (`RETURN_REFUND`), lançando saídas `REVERSAL`, tratando retenção/devolução de sinal (`refund_deposit`) e gerando ajuste negativo para comissões já pagas.
- Livro-caixa imutável (`/finance/transactions`), Caixa Operacional do Dia para recepção sem custos/lucro (`/finance/daily-register`) e Dashboard Executivo com DRE Simplificada (`/finance/dashboard`).
- Interfaces responsivas `PosPage.tsx`, `FinanceCashflowPage.tsx` (com `AccessibleTabs`), `CommissionsPage.tsx` e DRE em `OverviewPage.tsx`.

### Corrigido
- Compatibilidade do login com domínios locais (`.local`) utilizados pelo seed padrão de `SuperAdmin` (`288102e`).

---

## [0.3.0] - 2026-11-26 — Fase 3: Agenda Operacional com Sinal, Anamnese Versionada (LGPD) e Ficha Técnica/Downsize

### Adicionado
- Migration `20261126_0003` criando `appointments`, `anamnesis_templates`, `anamnesis_records`, `anamnesis_public_links` e `piercing_procedures`.
- Agenda operacional no fuso IANA do estúdio com prevenção de conflito de horário por profissional, validação de menoridade (< 18 anos) e registro dedicado de sinal.
- Sistema de anamnese versionada imutável após aceite (`409 ANAMNESIS_IMMUTABLE`), auditoria obrigatória `READ_SENSITIVE` e geração de link público temporário de uso único (`/anamnese/:token`) para assinatura no celular.
- Registro técnico sanitário de perfurações com lote de esterilização e fila inteligente de lembretes de retorno para *downsize* com integração WhatsApp.

### Corrigido
- Sincronização automática do volume nomeado `frontend_node_modules` no `docker-compose.yml` para novas dependências do frontend (`fee3b43`).

---

## [0.2.0] - 2026-11-26 — Fase 2: CRM de Clientes, Catálogo de Perfurações e Estoque/Kardex de Joias

### Adicionado
- Regras permanentes de automação Git (**Regra 1**) em `.agent/rules/project-rules.md` e `AGENTS.md`.
- Migration `20261126_0002` criando `clients`, `piercing_services`, `piercing_products` e `inventory_movements`.
- CRM de clientes com índice único parcial ativo para WhatsApp por estúdio, cálculo automático de idade civil e exigência de dados do responsável legal para menores de 18 anos.
- Catálogo de serviços de Body Piercing e controle de estoque de joias/pós-piercing com Kardex imutável (`SELECT ... FOR UPDATE`), bloqueio de alteração manual direta de saldo e omissão de `cost_price` / `unit_cost_snapshot` para `RECEPTION` e `PROFESSIONAL`.

---

## [0.1.0] - 2026-11-26 — Fase 1: Fundação SaaS Multi-Tenant, Multi-Estúdio, Segurança e Governança

### Adicionado
- Monorepo `/backend` (FastAPI + SQLAlchemy 2.0 Async + Alembic + Argon2id) e `/frontend` (React + TypeScript + Vite + Tailwind CSS) com `docker-compose.yml`.
- Migration `20261126_0001` criando `studios`, `users` (identidade global), `studio_memberships` (multi-estúdio por usuário), `payment_method_configs`, `refresh_tokens` e `audit_logs`.
- Isolamento multi-tenant em profundidade (`TenantContext` + `with_loader_criteria` + `BaseTenantRepository`) com retorno `404` anti-IDOR.
- Sessão segura com JWT em memória + Refresh Token rotativo em cookie `HttpOnly` com detecção de reuso por `family_id`.
- Governança comercial SaaS (`subscription_status`, `timezone`, `enabled_modules`, `commission_deducts_payment_fee`), CLI `seed-superadmin` e painel `/admin`.
