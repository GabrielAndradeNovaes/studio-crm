# Changelog

Todas as mudanças relevantes deste projeto são documentadas neste arquivo.
O formato segue o padrão [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/).

---

## [1.6.0] - 2026-12-07 — Fase 7A: Módulo de Campanhas e Segmentação WhatsApp (LGPD + Fila Assistida `wa.me` + Provedores Plugáveis)

### Adicionado
- **Governança Modular SaaS (`"whatsapp_marketing"`):**
  - Novo módulo comercial `"whatsapp_marketing"` adicionado a `SUPPORTED_MODULES`, protegido por `require_module("whatsapp_marketing")` no backend e `<ModuleRoute>` no frontend, gerenciável pelo `SUPERADMIN` em `/admin` e habilitado automaticamente nos estúdios existentes via migration `20261207_0008`.
- **Padronização de Região Anatômica & Opt-in LGPD (`0008`):**
  - Coluna `body_region` (`EAR`, `NOSE`, `LIP`, `NAVEL`, `EYEBROW`, `TONGUE`, `SURFACE_MICRODERMAL`, `INTIMATE`, `OTHER`) adicionada a `piercing_services` e `piercing_procedures` (com herança automática do serviço no procedimento e índice `ix_piercing_procedures_studio_region`).
  - Colunas `marketing_opt_in`, `marketing_opt_in_at`, `marketing_opt_out_at` e índice parcial `ix_clients_studio_marketing_opt_in` em `clients`, endpoint `POST /api/v1/clients/{client_id}/marketing-opt-out` (`OWNER`, `RECEPTION`) e checkbox opcional de opt-in promocional na anamnese pública (`/anamnese/:token`, oculto e bloqueado para menores de 18 anos).
- **Domínio `domains/marketing` (Modelos, Provedores, Segmentação e API):**
  - Novas tabelas multi-tenant `marketing_templates`, `marketing_campaigns` e `marketing_campaign_recipients` (`UNIQUE (studio_id, campaign_id, client_id)`).
  - Arquitetura plugável `app/domains/marketing/providers.py` (`WhatsAppProvider`, `AssistedLinkWhatsAppProvider` ativo com normalização E.164 DDI `55` e `https://wa.me/...`, e stubs `MetaCloudWhatsAppProvider` / `EvolutionWhatsAppProvider` retornando `WHATSAPP_PROVIDER_NOT_CONFIGURED`).
  - Motor de segmentação combinável (`body_regions` com fallback semântico para registros legados sem `body_region`, `service_ids`, `service_categories`, `product_ids`, `performed_within_days`, `inactive_for_days`, `birthday_month`, `min_total_spent`, `exclude_contacted_within_days` e `excluded_client_ids`) com travas incondicionais de LGPD/ECA (bloqueio de `< 18` anos e opt-in obrigatório), interpolação segura por whitelist (`{primeiro_nome}`, `{nome_completo}`, `{ultimo_servico}`, `{regiao}`, `{nome_estudio}`), cascata de Opt-out em 1 clique e contadores agregados em SQL (`GROUP BY status`) com `SELECT ... FOR UPDATE`.
  - Proteção RBAC Anti-Poaching (`OWNER` cria/edita templates, prévias e campanhas; `RECEPTION` opera fila assistida; `PROFESSIONAL` recebe `403` em todas as rotas de marketing).
- **Frontend Responsivo & Testes:**
  - Novas páginas `MarketingCampaignsPage.tsx` (`/marketing/campaigns`) e `MarketingCampaignQueuePage.tsx` (`/marketing/campaigns/:campaignId`) com atalhos de segmentação, funil LGPD/ECA ao vivo, balão de prévia estilo WhatsApp, barra `<progress>` nativa acessível e operação ágil da fila `wa.me`.
  - Nova suíte `backend/tests/marketing/test_whatsapp_campaigns.py` elevando o total para **40 testes automatizados** (**89.45%** de cobertura no backend).

---

## [1.5.1] - 2026-12-07 — Ajustes Finais Pós-Reauditoria Pré-Produção

### Segurança, Estabilidade & Operação
- **Concorrência Argon2id e Dimensionamento de RAM (`backend/app/core/security.py`, `docker-compose.prod.yml`, `.env.prod.example`):**
  - Adicionado semáforo `_ARGON2_SEMAPHORE = asyncio.Semaphore(2)` por worker em `hash_password_async` e `verify_password_async` para limitar picos paralelos de memória C do Argon2id, com teste de regressão concorrente em `backend/tests/security/test_phase65_appsec_remediation.py`.
  - Elevado o limite padrão de memória do container `backend` (`BACKEND_MEM_LIMIT`) de `512m` para `1g` em `docker-compose.prod.yml` e `.env.prod.example`.
- **Resiliência de Aceite de Convite e Cache Frontend (`AcceptInvitationPage.tsx`, `OverviewPage.tsx`):**
  - Adicionado fallback `forcePasswordAuth` (`shouldUseSessionAuth = isAuthenticated && !forcePasswordAuth`) na tela `/aceitar-convite` para permitir autenticação por senha atual caso a sessão em memória do navegador esteja expirada (`AUTH_REQUIRED_FOR_EXISTING_USER`).
  - Incluído `currentStudio?.role` na `queryKey` de `piercing-low-stock` em `OverviewPage.tsx` para consistência total de cache por papel RBAC.
- **Scripts Operacionais (`infra/scripts/restore_postgres.sh`, `infra/scripts/deploy.sh`):**
  - `restore_postgres.sh` agora aguarda `/health/ready` retornar `200 OK` antes de executar `alembic current`.
  - `deploy.sh` alinhou `read_env_var` com `backup_postgres.sh`, removendo aspas simples/duplas externas antes de validar variáveis obrigatórias vazias.

---

## [1.5.0] - 2026-12-02 — Fase 6.5: Remediação Completa da Auditoria AppSec & Integridade Financeira

### Segurança & Integridade
- **Integridade Financeira, Contábil e Limites Numéricos (`ALTO-01`, `ALTO-03`, `MÉDIO-02`, `MÉDIO-03`, `MÉDIO-04`):**
  - Bloqueio explícito de estorno manual no livro-caixa (`/finance/transactions/{id}/reverse`) para lançamentos de sistema (`SALE_PAYMENT`, `APPOINTMENT_DEPOSIT`, `COMMISSION_PAYOUT`) exigindo os endpoints dedicados de estorno, e proteção contra estorno órfão em `refund_appointment_deposit` (`409 DEPOSIT_ALREADY_REVERSED`).
  - Validação Pydantic, regra de serviço e `CheckConstraint` (`ck_sale_items_kind_target_exclusive`) garantindo exclusividade mútua de `service_id` e `product_id` em `sale_items`.
  - Bloqueio de *soft delete* de agendamentos com sinal pago pendente (`409 CANNOT_DELETE_APPOINTMENT_WITH_PAID_DEPOSIT`) ou concluídos/vinculados a venda ativa (`409 CANNOT_DELETE_COMPLETED_APPOINTMENT`).
  - Totais de `get_my_commissions_summary` e `get_daily_operational_register` migrados para agregações SQL `SUM`/`COUNT`/`GROUP BY` sem truncamento de paginação; rateio de taxas de adquirência em `pos_service.py` com ajuste do centavo residual no último item positivo; e obrigatoriedade de inclusão de todas as comissões compensatórias negativas pendentes no repasse (`NEGATIVE_COMMISSIONS_MUST_BE_INCLUDED`, com seleção automática travada em `CommissionsPage.tsx`).
  - Módulo `app/core/money.py` introduzindo `MoneyAmount`, `PositiveMoneyAmount` (`<= 99_999_999.99`, `allow_inf_nan=False`), `PercentAmount`, tetos de estoque/quantidade e `max_length=100` em listas de entrada.
- **Autenticação, Sessão, Cache Frontend e Convites de Equipe (`ALTO-02`, `ALTO-04`, `ALTO-05`, `MÉDIO-01`, `MÉDIO-07`, `INFO-01`):**
  - Coluna `users.session_version` validada via claim `"sv"` em todo JWT de acesso, revogando instantaneamente tokens emitidos antes de `reset-password` ou `change-password`.
  - Rotação sob lock transacional (`SELECT ... FOR UPDATE`) em `/auth/refresh` e `/auth/switch-studio` (exigindo cookie válido da mesma `family_id`), validação CSRF de `Origin`/`Referer` em `/auth/refresh` e `/auth/logout`, header `X-Requested-With: StudioFlow`, hashing/verificação Argon2id assíncronos (`asyncio.to_thread`) e envio de e-mails em `BackgroundTasks` tolerante a falhas SMTP.
  - Expurgo completo `queryClient.clear()` em login, logout e troca de estúdio (`AuthContext.tsx`) e escopo `(studio_id, role)` nas `queryKey`s sensíveis.
  - Nova tabela `studio_invitations` e fluxo de aceite explícito (`GET/DELETE /api/v1/team/invitations`, `GET/POST /api/v1/public/invitations/{token}` e página `/aceitar-convite`), eliminando enumeração e vinculação não consensual de contas existentes (`ALLOW_PUBLIC_ONBOARDING=false` no `.env.prod.example`).
- **LGPD de Menores, Concorrência de Agenda e Hardening de Produção (`ALTO-06`, `MÉDIO-05`, `MÉDIO-06`, `BAIXO-01`, `BAIXO-02`):**
  - Checagem obrigatória de responsável legal e propriedade de agenda em `create_piercing_procedure`, colunas `client_birth_date_snapshot` e `is_minor_snapshot` em `anamnesis_records` com flag `requires_new_guardian_consent`, validação estrita de prefixo em `signature_payload`, limites de 32 KB / 2.000 caracteres / campos declarados em `answers` e `pg_advisory_xact_lock` na agenda PostgreSQL.
  - `request_body { max_size 1MB }` no `Caddyfile`, rate limiter com pruning/eviction (`MAX_TRACKED_KEYS = 10_000`) + backend `postgres` em tabela `UNLOGGED` (`rate_limit_hits`), ocultação de `/docs`/`/redoc`/`/openapi.json` em `production`, trava anti-promoção acidental em `ensure_superadmin`, separação `requirements.txt` vs `requirements-dev.txt`, `cap_drop`/`no-new-privileges`/`mem_limit` no `docker-compose.prod.yml` e eliminação de `source` + recriação limpa do schema `public` nos scripts de backup/restore/deploy.
  - Adicionada suíte `backend/tests/security/test_phase65_appsec_remediation.py` (elevando o total para 35 testes automatizados).

---

## [1.4.0] - 2026-12-01 — Esteira Unificada de Métricas de Código, Complexidade e Cobertura de Testes

### Adicionado
- **Cobertura de Testes & Complexidade no Backend (`backend/pyproject.toml`):**
  - Dependências `pytest-cov` e `radon` adicionadas em `[project.optional-dependencies].dev`, com configuração declarativa `[tool.coverage.run]` (`source = ["app"]`) e `[tool.coverage.report]` (`show_missing = true`, `skip_empty = true`).
  - Proteção no `.gitignore` para artefatos locais de cobertura (`backend/.coverage*`, `backend/htmlcov/`, `backend/coverage.json`, `metrics/`).
- **Coletor Multiplataforma Unificado (`infra/scripts/collect_metrics.py` + `frontend/scripts/collect_frontend_metrics.mjs`):**
  - Análise estática em Python (`ast` + `radon`) separando aplicação (`backend/app/`), testes (`backend/tests/`) e migrations (`backend/alembic/versions/`), contabilizando LOC/SLOC/comentários, classes, funções síncronas/assíncronas, testes, endpoints HTTP FastAPI, Complexidade Ciclomática média, Top 5 funções mais complexas, Índice de Manutenibilidade e cobertura por domínio arquitetural.
  - Analisador AST em Node.js usando o compilador oficial `typescript` (`npm run metrics`) para contabilizar arquivos `.ts`/`.tsx`/`.css`, SLOC, funções/arrow functions, componentes React, `interface`/`type` e páginas operacionais em `src/features/`.
  - Suporte às flags `--run-coverage`, `--write-doc` (`docs/METRICS.md`), `--github-summary` (`GITHUB_STEP_SUMMARY`) e `--json`.
- **Observabilidade no CI (`.github/workflows/ci.yml`) & Governança (Regra 2):**
  - Job `backend-tests` atualizado para executar `pytest --cov=app`, publicar o relatório navegável `backend-coverage-html` como *artifact* (7 dias) e anexar o painel consolidado de métricas e cobertura no **GitHub Actions Job Summary** sem commits automáticos no repositório.
  - Inclusão de `docs/METRICS.md` na **Regra 2** (`.agent/rules/project-rules.md` e `AGENTS.md`) e suíte automatizada `backend/tests/security/test_metrics_collector.py`.

---

## [1.3.0] - 2026-12-01 — Motor Flexível de Regras de Comissão por Categoria, Serviço e Produto

### Adicionado
- **Evolução do Schema e Migration `20261201_0006` (`commission_rules_engine`):**
  - Coluna `service_category` (`PIERCING`, `JEWELRY_CHANGE`, `REINSERTION`, `DOWNSIZE`, `OTHER`) em `piercing_services` com `return_days_downsize` opcional (`NULL` ou `0`) para que trocas de joia e recolocações pós-exame não gerem lembretes falsos de downsize.
  - Nova tabela multi-tenant `commission_rules` (`TenantModelMixin` + `AuditActorsMixin` + soft delete) com `CHECK` de alvo exclusivo (`SERVICE`, `SERVICE_CATEGORY`, `PRODUCT`, `PRODUCT_TYPE`) e índice único parcial `NULLS NOT DISTINCT` no PostgreSQL 16 (`WHERE is_active = true AND deleted_at IS NULL`).
  - Snapshots imutáveis `commission_pct_snapshot`, `commission_amount` e `commission_rule_label` em `sale_items` e `commission_rule_label` em `commissions`.
- **Motor Determinístico de Precedência (`commission_rules_service.py`):**
  - Resolvedor central `resolve_commission_rule` / `evaluate_commission_precedence` com 5 níveis de prioridade (Profissional + Item -> Profissional + Categoria/Tipo -> Estúdio Global + Item -> Estúdio Global + Categoria/Tipo -> Fallback `studio_memberships`).
  - Regra contábil limpa para comissão `0.00%` (100% Estúdio): grava o snapshot em `sale_items` sem gerar linhas `PENDING` zeradas em `commissions`.
  - Suporte integral a comissão `100.00%` (100% Profissional) respeitando rateio proporcional de taxa quando `studios.commission_deducts_payment_fee` estiver ativo.
- **Novos Endpoints Exclusivos `OWNER` (`/api/v1/finance/commission-rules`):**
  - `GET /commission-rules`, `GET /commission-rules/resolve-preview`, `POST /commission-rules` (`409 COMMISSION_RULE_CONFLICT`), `PATCH /commission-rules/{rule_id}` e `DELETE /commission-rules/{rule_id}` com auditoria em `audit_logs` e filtro `service_category` em `GET /api/v1/piercing/services`.
- **Frontend Responsivo & Transparência:**
  - Seletor e filtro de Categoria do Serviço + controle explícito de downsize em `PiercingServicesPage.tsx`.
  - Nova aba **"Regras de Comissão"** em `CommissionsPage.tsx` (com atalhos diretos em `TeamPage.tsx`), resumo das regras base da equipe, simulador instantâneo `resolve-preview`, formulário com divisão `% Profissional` vs `% Estúdio` em tempo real (`0%`, `50%`, `100%`), toggle de ativação em 1 clique e exibição de `commission_rule_label` no extrato do `OWNER` e do `PROFESSIONAL`.
  - Suíte automatizada `backend/tests/finance/test_commission_rules_engine.py` cobrindo o cenário completo Pablo & Isabela, hierarquia de 5 níveis, imutabilidade histórica, conflitos `409`, RBAC `403`, anti-IDOR `404` e serviços sem downsize.

---

## [1.2.0] - 2026-11-30 — Personalização Visual Multi-Temas e Modo Claro/Escuro/Sistema

### Adicionado
- **Sistema Multi-Temas & Luminosidade (`ThemeContext.tsx` + `index.css`):**
  - Seis paletas de cores completas (Claro e Escuro) inspiradas no mercado de Piercing & Tatuagem: **Grafite & Prata** (`obsidian`), **Ouro 18k & Champagne** (`gold`), **Rose Gold & Quartzo** (`rose`), **Titânio Anodizado** (`titanium`), **Esmeralda Clínica** (`emerald`) e **Carmesim Ink** (`crimson`).
  - Seletor tri-state de modo de luminosidade (**Sistema**, **Claro** e **Escuro**) baseado em `<meta name="color-scheme">` + CSS `color-scheme: light dark`, `light-dark()`, prevenção síncrona de FOUC com hash SHA-256 autorizado na `Content-Security-Policy` do Caddy e sincronização automática entre abas (`storage`).
  - Seção dedicada **"Aparência & Temas de Cores"** na tela **Minha Conta** (`/account` — `AccountSecurityPage.tsx`) e botão rápido de acesso no cabeçalho mobile (`AppShell.tsx`).

### Corrigido
- Ativado `server.watch.usePolling` no `vite.config.ts` e `CHOKIDAR_USEPOLLING` no `docker-compose.yml` para garantir hot-reload imediato em bind mounts Windows/WSL2.

---

## [1.1.0] - 2026-11-30 — Fase 6: Infraestrutura de Produção, Deploy Seguro (HTTPS), Backup/Restore e CI/CD

### Adicionado
- **Containers Hardened & Edge HTTPS (`Dockerfile.prod`, `docker-compose.prod.yml`, `Caddyfile`):**
  - `backend/Dockerfile.prod` multi-stage (`python:3.12-slim`) sem compiladores em runtime, rodando como usuário não-root (`appuser`), `entrypoint.prod.sh` com `pg_advisory_lock` para `alembic upgrade head`, Gunicorn + `UvicornWorker` (`WEB_CONCURRENCY`) e `HEALTHCHECK` em `/health/ready`.
  - `frontend/Dockerfile.prod` multi-stage (`npm ci && npm run build` com `VITE_API_BASE_URL=/api/v1` Same-Origin) servido pelo **Caddy 2** (`infra/caddy/Caddyfile`) com certificado HTTPS automático (Let's Encrypt), compressão `zstd`/`gzip`, cache imutável em `/assets/*`, fallback SPA, `Content-Security-Policy` e proxy reverso para `/api/*` e `/health*`.
  - `docker-compose.prod.yml` com isolamento em duas redes (`crm_db_net` `internal: true` para o PostgreSQL 16 e `crm_edge_net` `172.28.0.0/24` alinhada a `TRUSTED_PROXY_IPS`), sem expor portas `5432` ou `8000` no host, e rotação automática de logs (`10m` x `5`).
  - Template completo e comentado `.env.prod.example` e proteção explícita em `.gitignore` (`backups/`, `*.dump`) e `.gitattributes` (LF garantido para scripts e Dockerfiles).
- **Automação de Backup, Restore e Deploy (`infra/scripts/`):**
  - `backup_postgres.sh`: `pg_dump -Fc` comprimido, checagem binária com `pg_restore --list`, retenção local configurável (`BACKUP_RETENTION_DAYS`) e cópia off-site pronta via `rclone` (Cloudflare R2 / S3 / Backblaze B2).
  - `restore_postgres.sh`: confirmação explícita (ou `--yes`), validação prévia do `.dump`, parada temporária do backend, `pg_restore --clean --if-exists --single-transaction` e auditoria pós-restore (`alembic current` + contagens).
  - `deploy.sh` e `smoke_test_prod.sh`: pipeline seguro de atualização na VPS com backup preventivo automático e verificação de `/health/ready`.
- **CI/CD no GitHub Actions (`.github/workflows/ci.yml`):**
  - Jobs automatizados em `push`/`pull_request` validando `alembic upgrade head` do zero em PostgreSQL 16 limpo, toda a suíte `pytest -v`, `tsc -b && vite build`, `caddy validate` e build real dos `Dockerfile.prod`.
- **Documentação Operacional:**
  - Criação do runbook completo `docs/DEPLOY.md` (provisionamento UFW, DNS, `.env.prod`, SMTP real, `cron` + Cloudflare R2, deploy e rollback) e sincronização de `docs/ARCHITECTURE.md` e `README.md`.
  - Suíte `backend/tests/security/test_phase6_production_readiness.py` validando regras `Settings(APP_ENV="production")` e invariantes de segurança dos artefatos de produção.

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
