# Arquitetura do Sistema — Studio Flow SaaS (Piercing & Tatuagem)

Documento arquitetural de referência do monorepo **Studio Flow SaaS**, sincronizado com o estado real do código após a **Fase 7A (Módulo de Campanhas e Segmentação WhatsApp + LGPD)**.

---

## 1. Visão Arquitetural: Core Compartilhado vs. Módulos Verticais

O sistema adota uma arquitetura **Monolito Modular Multi-Tenant** sobre FastAPI (async) e React + TypeScript, projetada para operar o **Módulo de Body Piercing** com profundidade clínica/contábil no MVP e habilitar o **Módulo de Tatuagem** por estúdio (`studios.enabled_modules`) sem refatoração estrutural de banco, sessão, clientes, agenda ou livro-caixa.

```mermaid
flowchart TD
    subgraph Client["Frontend SPA (React + TypeScript + Vite)"]
        AuthUI["Auth & Multi-Studio Switcher\n(JWT in-memory + Silent Refresh)"]
        CoreUI["Core UI\n(Clientes, Agenda, Anamnese, PDV, Caixa, Comissões, DRE, Auditoria)"]
        PiercingUI["Módulo Piercing UI\n(Perfurações, Joias/Kardex, Ficha Técnica/Downsize)"]
        MarketingUI["Módulo WhatsApp Marketing UI\n(Segmentação LGPD, Templates, Fila Assistida wa.me)"]
    end

    subgraph API["FastAPI Backend (/api/v1)"]
        MW["Security Middlewares\n(CORS Guard, HTTP Security Headers, Trusted Proxy IP, Rate Limit)"]
        Guards["Security & Tenant Guards\n(get_current_principal -> get_active_tenant_context -> require_roles / require_module)"]
        CoreDomains["Domínios Core\n(auth, studios, users, clients, appointments, anamnesis, finance, audit)"]
        PiercingDomain["Domínio Vertical: Piercing\n(services, inventory/Kardex, procedures/downsize)"]
        MarketingDomain["Domínio Comercial: Marketing\n(templates, audience/LGPD, campaigns, providers plugáveis)"]
        TattooDomain["Domínio Vertical: Tattoo (Extensível)\n(tattoo router + SaleItemKind.TATTOO_SESSION)"]
        RepoLayer["Camada de Persistência Multi-Tenant\n(with_loader_criteria + BaseTenantRepository)"]
    end

    DB[("PostgreSQL 16\n27 Tabelas • UUID PKs • NUMERIC(12,2) • TIMESTAMPTZ")]

    Client -->|HTTPS + Bearer JWT + HttpOnly Cookie| MW
    MW --> Guards
    Guards --> CoreDomains
    Guards --> PiercingDomain
    Guards --> MarketingDomain
    Guards --> TattooDomain
    CoreDomains --> RepoLayer
    PiercingDomain --> RepoLayer
    MarketingDomain --> RepoLayer
    TattooDomain --> RepoLayer
    RepoLayer --> DB
```

### Regras de Fronteira Modular
1. **Domínios `core/`** (`studios`, `users`, `auth`, `clients`, `appointments`, `anamnesis`, `finance`, `audit`) independem de nicho específico ou parametrizam o módulo via coluna `module` (`"piercing"` | `"tattoo"`) e enum `SaleItemKind` (`PIERCING_SERVICE`, `PIERCING_PRODUCT`, `TATTOO_SESSION`).
2. **Domínios de Módulo** (`domains/piercing`, `domains/tattoo`, `domains/marketing`) são protegidos por `Depends(require_module("<modulo>"))` em `core/module_guard.py` (`"piercing"`, `"tattoo"`, `"whatsapp_marketing"`). Se um estúdio não possuir o módulo em `studios.enabled_modules`, a API bloqueia imediatamente com `403 MODULE_DISABLED` e o `ModuleRoute` oculta/redireciona no frontend.

---

## 2. Árvore de Diretórios Comentada

```text
crm/
├── .agent/rules/project-rules.md    # Regras permanentes de automação Git e Documentação Viva
├── .github/workflows/ci.yml         # Pipeline CI: migrations Postgres 16, Pytest, build Vite e Docker prod
├── AGENTS.md                        # Espelho raiz das diretrizes permanentes para agentes
├── CHANGELOG.md                     # Histórico cronológico Keep a Changelog (Fases 1 a 6)
├── README.md                        # Guia rápido de setup, execução, variáveis e índice
├── docker-compose.yml               # Orquestração de desenvolvimento local
├── docker-compose.prod.yml          # Orquestração hardened de produção (Caddy + redes isoladas + log rotation)
├── .env.example                     # Template de variáveis para desenvolvimento local
├── .env.prod.example                # Template comentado e endurecido para VPS de produção
├── infra/
│   ├── caddy/Caddyfile              # Edge HTTPS (Let's Encrypt), CSP, compressão zstd/gzip e proxy /api/*
│   └── scripts/                     # backup/restore, deploy, smoke_test e coletor unificado collect_metrics.py
├── docs/
│   ├── ARCHITECTURE.md              # Este documento (arquitetura, segurança, RBAC, rotas e topologia)
│   ├── DATABASE.md                  # Modelagem ER, dicionário das 27 tabelas e regras ACID
│   ├── DEPLOY.md                    # Runbook completo de VPS Ubuntu, DNS, TLS, SMTP, Cron/R2 e Rollback
│   └── METRICS.md                   # Radiografia viva de LOC, AST, complexidade Radon e cobertura Pytest-Cov
├── backend/
│   ├── Dockerfile                   # Imagem de desenvolvimento
│   ├── Dockerfile.prod              # Imagem multi-stage hardened (appuser não-root + Gunicorn/UvicornWorker)
│   ├── requirements.txt             # Dependências estritas de runtime (usadas por Dockerfile.prod)
│   ├── requirements-dev.txt         # Dependências de teste, cobertura e análise estática (dev/CI)
│   ├── entrypoint.prod.sh           # Migrations sob pg_advisory_lock + inicialização dos workers
│   ├── alembic/                     # Ambiente de migrações e histórico (0001 a 0008)
│   ├── pyproject.toml               # Dependências Python 3.12+, FastAPI, SQLAlchemy 2.0, Pytest
│   ├── app/
│   │   ├── main.py                  # Factory FastAPI, CORS guard, headers HTTP e /health/*
│   │   ├── cli.py                   # CLI administrativa (`python -m app.cli seed-superadmin`)
│   │   ├── models_registry.py       # Registro central dos 27 modelos ORM para Alembic/testes
│   │   ├── api/v1/router.py         # Agregador central de rotas `/api/v1`
│   │   ├── core/
│   │   │   ├── config.py            # Settings Pydantic + travas de segurança de produção
│   │   │   ├── database.py          # Engine async, SessionLocal e Mixins (Tenant, SoftDelete)
│   │   │   ├── money.py             # Tipos monetários/percentuais/quantidades com tetos seguros e ROUND_HALF_UP
│   │   │   ├── security.py          # Argon2id async (to_thread), JWT HS256 (`sv`), Origin CSRF e cookies HttpOnly
│   │   │   ├── tenancy.py           # ContextVar + with_loader_criteria + BaseTenantRepository
│   │   │   ├── rbac.py              # TenantContext, require_roles, require_superadmin, studio guard
│   │   │   ├── module_guard.py      # Guard `require_module("piercing" | "tattoo")`
│   │   │   ├── rate_limit.py        # Sliding-window rate limiter + get_client_ip (TRUSTED_PROXY_IPS)
│   │   │   ├── mailer.py            # Provedor de e-mail plugável (`console` | `smtp` TLS)
│   │   │   ├── audit.py             # Modelo AuditLog e helper append-only `record_audit_log`
│   │   │   ├── timezone.py          # Conversões UTC <-> fuso IANA do estúdio e cálculo de menoridade
│   │   │   ├── enums.py             # Enums tipados compartilhados entre ORM e DTOs
│   │   │   └── exceptions.py        # Exceções de domínio padronizadas ({ detail, code })
│   │   └── domains/
│   │       ├── core/
│   │       │   ├── auth/            # Login multi-estúdio, refresh rotativo, reset e troca de senha
│   │       │   ├── studios/         # Onboarding público, configurações, taxas e painel SuperAdmin
│   │       │   ├── users/           # Identidade global (`users`), vínculos (`studio_memberships`) e convites (`studio_invitations`)
│   │       │   ├── clients/         # CRM de clientes, trava de menoridade (<18) e busca rápida
│   │       │   ├── appointments/    # Agenda com `pg_advisory_xact_lock`, conflito de horário e gestão de sinal
│   │       │   ├── anamnesis/       # Templates versionados, fichas imutáveis (32 KB cap), snapshot de menor e link público
│   │       │   ├── finance/         # PDV, regras flexíveis de comissão, livro-caixa, estornos e DRE
│   │       │   └── audit/           # Consulta paginada da trilha LGPD exclusiva para OWNER
│   │       ├── marketing/           # Templates, segmentação LGPD/ECA, fila assistida wa.me e providers plugáveis
│   │       ├── piercing/
│   │       │   ├── services/        # Catálogo por categoria e body_region (perfuração, troca, recolocação, downsize)
│   │       │   ├── inventory/       # Joias/insumos e Kardex imutável (`SELECT ... FOR UPDATE`)
│   │       │   └── procedures/      # Ficha técnica (body_region, lote de esterilização) e lembretes de downsize
│   │       └── tattoo/              # Esqueleto pronto do futuro módulo de tatuagem
│   └── tests/                       # Suíte Pytest assíncrona (40 testes cobrindo Fases 1 a 7A)
└── frontend/
    └── src/
        ├── App.tsx                  # Roteamento SPA + Guards (Protected, Owner, Staff, Module)
        ├── index.css                # Tokens visuais, <progress>, tabelas @container, abas acessíveis e @media print
        ├── lib/
        │   ├── api.ts               # Cliente HTTP com JWT em memória, silent refresh e evento 403
        │   ├── dates.ts             # Cálculos IANA com `temporal-polyfill`, BRL e links WhatsApp
        │   └── types.ts             # Contratos TypeScript sincronizados com os DTOs Pydantic
        ├── components/
        │   ├── layout/              # AppShell responsivo, ErrorBoundary e StudioBlockedScreen
        │   └── ui/                  # Primitivos, ModalDialog (<dialog>) e AccessibleTabs
        └── features/                # Páginas modulares: auth, theme, studio, clients, marketing,
                                     # appointments, anamnesis, piercing, pos, finance e audit
```

---

## 3. Fluxo de Autenticação, Multi-Estúdio e Segurança de Sessão

### 3.1 Identidade Global vs. Vínculo por Estúdio
- A tabela `users` armazena a credencial única global por pessoa (`email` único, `password_hash` Argon2id, `is_superadmin`).
- A tabela `studio_memberships` conecta um `user_id` a N estúdios (`UNIQUE(studio_id, user_id)`), com `role`, `commission_service_pct` e `commission_product_pct` independentes em cada estúdio.

### 3.2 Fluxo de Login e Seleção de Contexto
1. **`POST /api/v1/auth/login`:**
   - Verifica senha em tempo constante via `pwdlib` (`Argon2Hasher`), usando `_DUMMY_PASSWORD_HASH` quando o e-mail não existe para impedir *timing attacks*.
   - **1 vínculo ativo:** emite imediatamente o `access_token` JWT (15 min) para esse `studio_id` + cookie `HttpOnly` de Refresh Token (7 dias).
   - **2+ vínculos ativos:** retorna `requires_studio_selection: true`, `available_studios` e um `selection_token` JWT de curta duração (5 min, `type="studio_selection"`). O usuário escolhe o estúdio em `POST /api/v1/auth/select-studio`.
   - **Alternância em tempo real:** `POST /api/v1/auth/switch-studio` revoga o refresh token anterior e emite novo par para o estúdio de destino sem exigir novo login.

### 3.3 Proteção contra XSS, CSRF, Cache Cross-Tenant e Replay (`family_id` + `session_version`)
- **Zero `localStorage` & Expurgo de Cache (`queryClient.clear()`):** O `access_token` vive exclusivamente em variável de módulo JS (`inMemoryAccessToken` em `frontend/src/lib/api.ts`). `AuthContext` executa `queryClient.clear()` em login, logout, seleção e troca de estúdio, e todas as `queryKey`s sensíveis incluem `(studio_id, role)` para eliminar vazamento residual de dados entre perfis ou estúdios no mesmo navegador.
- **Revogação Instantânea de JWT (`users.session_version` / claim `sv`):** Cada `access_token` carrega `"sv": user.session_version` validado em `get_current_principal`. Ao redefinir ou alterar a senha, `session_version` é incrementado imediatamente, invalidando quaisquer JWTs anteriores com `401 SESSION_REVOKED`.
- **Rotação `SELECT ... FOR UPDATE` + Validação `Origin`:** `/auth/refresh` e `/auth/switch-studio` travam o `RefreshToken` no banco (`FOR UPDATE`) e rotacionam preservando a mesma `family_id` (nunca emitindo refresh novo apenas com Bearer token). `/auth/refresh` e `/auth/logout` validam `Origin`/`Referer` contra `CORS_ORIGINS` (`403 INVALID_ORIGIN`) e o cliente SPA envia `X-Requested-With: StudioFlow`.
- **Convites de Equipe Anti-Enumeração (`studio_invitations`):** `POST /api/v1/team` nunca vincula automaticamente contas globais existentes nem expõe `user.id`/`user.name` de terceiros; quando o e-mail já existe na plataforma ou quando a senha é omitida, cria um convite SHA-256 com TTL de 7 dias (`202 Accepted` uniforme) exigindo aceite explícito em `/aceitar-convite?token=...`.

### 3.4 Recuperação e Troca de Senha
- **`POST /api/v1/auth/forgot-password`:** Resposta constante `200 OK` (sem enumeração de contas). Invalida tokens anteriores pendentes do usuário, gera token aleatório (`token_urlsafe(36)`), grava apenas o hash SHA-256 em `password_reset_tokens` (TTL 30 min) e envia link `/redefinir-senha?token=...` via `core/mailer.py` (`console` ou `smtp` TLS).
- **`POST /api/v1/auth/reset-password`:** Consome o token (`used_at`), valida força da senha (mín. 8 caracteres, letra + número), atualiza o hash Argon2id, **revoga todas as sessões ativas em `refresh_tokens` do usuário** e grava `PASSWORD_RESET` em `audit_logs`.
- **`POST /api/v1/auth/change-password`:** Exige `current_password`, atualiza a senha, desconecta todas as **outras** sessões ativas do usuário (preservando o dispositivo atual) e grava `PASSWORD_CHANGED`.

---

## 4. Isolamento Multi-Tenant em Profundidade (Anti-IDOR)

Toda requisição operacional atravessa **duas barreiras independentes** para garantir que um estúdio jamais leia, edite ou exclua registros de outro:

1. **Barreira de Contexto e ORM (`TenantContext` + `with_loader_criteria`):**
   - `get_active_tenant_context` (`core/rbac.py`) valida no banco que o usuário continua ativo, o `studio_id` existe, o `StudioMembership` está ativo e o estúdio está operacional, ativando `with tenant_scope(studio.id)`.
   - O listener global `_enforce_tenant_select_criteria` (`core/tenancy.py`) injeta `with_loader_criteria(TenantModelMixin, lambda cls: cls.studio_id == studio_id, include_aliases=True)` em todo `SELECT` ORM.
2. **Barreira Explícita de Repositório (`BaseTenantRepository`):**
   - Como `with_loader_criteria` atua apenas em `SELECT`, toda persistência utiliza `BaseTenantRepository(session, tenant.studio_id)`:
     - `add()`: sobrescreve incondicionalmente `instance.studio_id = self.studio_id`.
     - `get_by_id_or_404()`, `update_by_id()`, `soft_delete_by_id()` e `hard_delete_by_id()`: incluem `WHERE id = :id AND studio_id = :studio_id` (e `deleted_at IS NULL` quando aplicável). Qualquer tentativa de acesso cruzado (IDOR) afeta `0` linhas e retorna **`404 Not Found`** sem revelar a existência do recurso em outro tenant.

---

## 5. Matriz RBAC e Proteção de Margem Financeira

| Capacidade / Domínio | `SUPERADMIN` | `OWNER` | `RECEPTION` | `PROFESSIONAL` |
| :--- | :---: | :---: | :---: | :---: |
| Painel global SaaS (`/admin/studios`: criar, suspender, ativar planos/módulos) | **Sim** | Não | Não | Não |
| Configurações do estúdio e taxas de pagamento (`/studios/current`) | — | **Leitura/Escrita** | Somente Leitura | Somente Leitura |
| Gestão de equipe e `%` de comissões (`/team`) | — | **Completo** | Diretório básico | Diretório + próprio `/team/me` |
| CRM de Clientes & Opt-in LGPD (`/clients`) | — | **Completo + Opt-in/Opt-out + Soft Delete** | **Completo + Opt-in/Opt-out + Soft Delete** | Criar / Editar / Consultar (sem opt-in) |
| Campanhas & Segmentação WhatsApp (`/marketing/*`) | — | **Templates + Prévia + Criar/Cancelar + Fila** | **Operar Fila Assistida (`wa.me`)** | Bloqueado (`403` Anti-Poaching) |
| Agenda Operacional (`/appointments`) | — | **Todos os profissionais** | **Todos os profissionais** | **Apenas própria agenda** |
| Sinal de Agendamento (`/deposit` vs `/deposit/refund`) | — | Receber + **Estornar** | Apenas Receber | Não |
| Templates de Anamnese (`/anamnesis/templates`) | — | **Criar/Versionar + Ler** | Ler | Ler |
| Fichas de Anamnese + Link Público (`/anamnesis/records`) | — | Criar + Ler (auditado) | Criar + Ler (auditado) | Criar + Ler (auditado) |
| Catálogo de Perfurações (`/piercing/services`) | — | **CRUD Completo** | Ler | Ler |
| Estoque de Joias & Kardex (`/piercing/products`) | — | **CRUD + Custos + Kardex** | Ler **sem custos** | Ler **sem custos** |
| Ficha Técnica & Downsize (`/piercing/procedures`) | — | Todos os profissionais | Todos os profissionais | Criar/Editar **próprios** |
| PDV & Comprovante Pós-Piercing (`/finance/sales`, `/receipt`) | — | **Sim** (vê CMV na venda) | **Sim** (**sem CMV/custos**) | Não |
| Estorno de Vendas e Lançamentos Manuais (`/refund`, `/transactions`) | — | **Exclusivo `OWNER`** | Não | Não |
| Caixa Operacional do Dia (`/finance/daily-register`) | — | **Sim** | **Sim** (sem custos/lucro) | Não |
| Regras Flexíveis de Comissão (`/finance/commission-rules`) | — | **Exclusivo `OWNER`** | Bloqueado (`403`) | Bloqueado (`403`) |
| Comissões (`/commissions`, `/payout` vs `/my-commissions`) | — | **Todos + Liquidar Repasse** | Próprio extrato | **Próprio extrato** |
| Dashboard Executivo & DRE Simplificada (`/finance/dashboard`) | — | **Exclusivo `OWNER`** | Bloqueado (`403`) | Bloqueado (`403`) |
| Trilha de Auditoria LGPD (`/audit-logs`) | — | **Exclusivo `OWNER`** | Bloqueado (`403`) | Bloqueado (`403`) |

---

## 6. Governança Comercial SaaS, LGPD e Hardening de Produção

### 6.1 Governança Comercial e Fuso Horário
- **`subscription_status`:** `TRIAL`, `ACTIVE`, `PAST_DUE` (permitem operação) e `SUSPENDED` (bloqueia imediatamente todas as rotas operacionais via `assert_studio_operational` retornando `403 STUDIO_SUSPENDED`; estúdios com `is_active=false` retornam `403 STUDIO_INACTIVE`). No frontend, `api.ts` emite `crm:studio-blocked` e `AppShell` exibe a tela dedicada `StudioBlockedScreen`.
- **Fuso Horário (`studios.timezone`):** Todo timestamp é gravado em UTC (`TIMESTAMPTZ`), mas datas de competência do livro-caixa (`competence_date`), cortes do Caixa do Dia, filtros de agenda/DRE e cálculo de menoridade civil (< 18 anos) usam o fuso IANA do estúdio (padrão `America/Sao_Paulo`).

### 6.2 Conformidade LGPD (Dados Clínicos Sensíveis — Art. 11)
- **Imutabilidade:** Fichas `anamnesis_records` aceitas vinculam `template_version` congelada e bloqueiam `PUT/PATCH/DELETE` com `409 ANAMNESIS_IMMUTABLE`.
- **Rastreabilidade de Acesso:** Toda leitura individual de ficha (`GET /anamnesis/records/{id}`) grava `AuditAction.READ_SENSITIVE` em `audit_logs` com autor, IP real e User-Agent.
- **Link Público de Autoatendimento:** Gera token aleatório salvo apenas em SHA-256 (`anamnesis_public_links`), expõe na tela pública (`/anamnese/:token`) exclusivamente primeiro nome do cliente, nome do estúdio e perguntas do formulário (zero CPF ou histórico), e invalida o link no primeiro envio (`used_at`).
- **Trava de Menoridade (< 18 anos):** Impede cadastro, confirmação/início de atendimento e assinatura de anamnese de menores sem dados completos e assinatura do responsável legal.

### 6.3 Decisões de Hardening Pré-Produção
- **Anti-Spoofing de IP (`TRUSTED_PROXY_IPS`):** `get_client_ip(request)` ignora `X-Forwarded-For` e `X-Real-IP` a menos que o peer TCP direto pertença às redes/IPs configurados em `TRUSTED_PROXY_IPS`.
- **Headers HTTP de Segurança:** Todas as respostas incluem `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy` restritiva e, em `APP_ENV=production`, `Strict-Transport-Security` (HSTS).
- **Fail-Fast Startup:** Em `APP_ENV=production`, a aplicação recusa subir se `COOKIE_SECURE=false`, se `JWT_SECRET_KEY` usar valor padrão/curto (< 32 chars) ou se `CORS_ORIGINS` contiver `*`.
- **Healthchecks:** `/health/live` valida processo ativo sem dependências externas; `/health/ready` executa `SELECT 1` no PostgreSQL retornando `200` ou `503` sem expor stack traces ou credenciais.

---

## 7. Mapa Consolidado de Rotas da API

### Infraestrutura & Healthchecks
| Método | Rota | Acesso | Descrição |
| :--- | :--- | :--- | :--- |
| `GET` | `/health` | Público | Verificação básica de disponibilidade |
| `GET` | `/health/live` | Público | Liveness probe (processo FastAPI ativo) |
| `GET` | `/health/ready` | Público | Readiness probe (`SELECT 1` no PostgreSQL; `200` ou `503`) |

### Autenticação & Sessão Multi-Estúdio (`/api/v1/auth`)
| Método | Rota | Acesso | Descrição |
| :--- | :--- | :--- | :--- |
| `POST` | `/api/v1/auth/login` | Público (Rate Limit) | Autentica e emite sessão (1 estúdio) ou seletor (2+ estúdios) |
| `POST` | `/api/v1/auth/select-studio` | `selection_token` | Conclui login escolhendo o estúdio desejado |
| `POST` | `/api/v1/auth/switch-studio` | Autenticado | Alterna o estúdio ativo rotacionando token e cookie |
| `POST` | `/api/v1/auth/refresh` | Cookie `HttpOnly` | Rotaciona Refresh Token e renova Access Token (anti-replay `family_id`) |
| `POST` | `/api/v1/auth/logout` | Público / Cookie | Revoga a família atual de Refresh Tokens e limpa o cookie |
| `POST` | `/api/v1/auth/forgot-password` | Público (Rate Limit) | Dispara link único SHA-256 (TTL 30 min) sem enumerar e-mails |
| `POST` | `/api/v1/auth/reset-password` | Público (Rate Limit) | Redefine senha com token único e revoga todas as sessões do usuário |
| `POST` | `/api/v1/auth/change-password` | Autenticado | Altera a própria senha exigindo senha atual e revoga outras sessões |
| `GET` | `/api/v1/auth/me` | Autenticado | Retorna perfil atual e lista de estúdios vinculados |
| `GET` | `/api/v1/auth/my-studios` | Autenticado | Lista vínculos ativos do usuário |

### Estúdios, Taxas & Governança SuperAdmin (`/api/v1/studios`, `/api/v1/admin/studios`)
| Método | Rota | Acesso | Descrição |
| :--- | :--- | :--- | :--- |
| `POST` | `/api/v1/studios/onboarding` | Público (Rate Limit) | Cria estúdio em `TRIAL`, taxas padrão, template de anamnese e `OWNER` |
| `GET` | `/api/v1/studios/current` | Todos do estúdio | Dados cadastrais e parâmetros do estúdio ativo |
| `PATCH` | `/api/v1/studios/current` | `OWNER` | Atualiza nome, fuso IANA, telefone, documento e regra de taxa em comissão |
| `GET` | `/api/v1/studios/current/payment-methods` | Todos do estúdio | Lista taxas configuradas por meio de pagamento |
| `PUT` | `/api/v1/studios/current/payment-methods/{id}` | `OWNER` | Atualiza taxa percentual, taxa fixa e ativação do meio de pagamento |
| `GET` | `/api/v1/admin/studios` | `SUPERADMIN` | Lista todos os estúdios clientes da plataforma SaaS |
| `POST` | `/api/v1/admin/studios` | `SUPERADMIN` | Provisiona novo estúdio e respectivo `OWNER` |
| `PATCH` | `/api/v1/admin/studios/{studio_id}` | `SUPERADMIN` | Gerencia assinatura (`TRIAL/ACTIVE/PAST_DUE/SUSPENDED`), módulos e status |

### Equipe, Convites & RBAC (`/api/v1/team`, `/api/v1/public/invitations`)
| Método | Rota | Acesso | Descrição |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/v1/team/me` | Todos do estúdio | Retorna vínculo e percentuais de comissão do próprio usuário |
| `GET` | `/api/v1/team/directory` | Todos do estúdio | Diretório operacional de membros ativos (omite comissões de terceiros) |
| `GET` | `/api/v1/team` | `OWNER` | Lista completa da equipe com percentuais de comissão |
| `POST` | `/api/v1/team` | `OWNER` (Rate Limit) | Cria novo membro (`201`) ou emite convite pendente (`202`) sem enumerar contas existentes |
| `GET` | `/api/v1/team/invitations` | `OWNER` | Lista convites pendentes de aceite do estúdio |
| `DELETE` | `/api/v1/team/invitations/{invitation_id}` | `OWNER` | Revoga convite pendente (`404` anti-IDOR entre estúdios) |
| `GET` | `/api/v1/public/invitations/{token}` | Público (Rate Limit) | Consulta dados sanitizados do convite (`studio_name`, `role`, e-mail mascarado) |
| `POST` | `/api/v1/public/invitations/{token}/accept` | Público / Autenticado | Confirma aceite explícito criando conta forte ou autenticando conta existente |
| `PATCH` | `/api/v1/team/{membership_id}` | `OWNER` | Atualiza papel, comissões ou status (protege último `OWNER`) |
| `DELETE` | `/api/v1/team/{membership_id}` | `OWNER` | Desativa vínculo no estúdio e revoga refresh tokens daquele contexto |

### CRM de Clientes (`/api/v1/clients`)
| Método | Rota | Acesso | Descrição |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/v1/clients` | Todos do estúdio | Busca rápida por nome, WhatsApp ou e-mail + filtros (`only_minors`, `tag`) |
| `GET` | `/api/v1/clients/{client_id}` | Todos do estúdio | Detalhes do cliente com idade calculada no fuso do estúdio |
| `POST` | `/api/v1/clients` | Todos do estúdio | Cadastra cliente validando unicidade de WhatsApp e responsável legal (<18) |
| `PATCH` | `/api/v1/clients/{client_id}` | Todos (`marketing_opt_in` só `OWNER`/`RECEPTION`) | Atualiza cadastro preservando validação de menoridade e opt-in LGPD |
| `POST` | `/api/v1/clients/{client_id}/marketing-opt-out` | `OWNER`, `RECEPTION` | Revoga opt-in promocional em 1 clique, cancela envios pendentes e grava `MARKETING_OPT_OUT` |
| `DELETE` | `/api/v1/clients/{client_id}` | `OWNER`, `RECEPTION` | Arquiva cliente via *soft delete* (`deleted_at`) |

### Agenda Operacional & Sinal (`/api/v1/appointments`)
| Método | Rota | Acesso | Descrição |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/v1/appointments` | Todos (`PROFESSIONAL` vê próprios) | Lista agenda no intervalo de datas do fuso do estúdio |
| `GET` | `/api/v1/appointments/{appointment_id}` | Todos (`PROFESSIONAL` vê próprios) | Detalhe do agendamento |
| `POST` | `/api/v1/appointments` | `OWNER`, `RECEPTION` | Cria agendamento impedindo sobreposição de horário do profissional |
| `PATCH` | `/api/v1/appointments/{appointment_id}` | Todos (escopado) | Atualiza horário/status validando conflito e responsável de menor |
| `POST` | `/api/v1/appointments/{appointment_id}/deposit` | `OWNER`, `RECEPTION` | Registra sinal (`PAID`) gerando `Payment` e entrada `APPOINTMENT_DEPOSIT` |
| `POST` | `/api/v1/appointments/{appointment_id}/deposit/refund` | `OWNER` | Estorna sinal (`REFUNDED`), cancela horário e lança `REFUND_OUTFLOW` |
| `DELETE` | `/api/v1/appointments/{appointment_id}` | `OWNER`, `RECEPTION` | *Soft delete* do agendamento |

### Anamnese Versionada & Link Público (`/api/v1/anamnesis`, `/api/v1/public/anamnesis`)
| Método | Rota | Acesso | Descrição |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/v1/anamnesis/templates` | Todos do estúdio | Lista versões de templates do estúdio |
| `POST` | `/api/v1/anamnesis/templates` | `OWNER` | Cria nova versão ativa preservando versões históricas |
| `PUT/PATCH` | `/api/v1/anamnesis/templates/{template_id}` | `OWNER` | Gera nova versão incremental imutável |
| `GET` | `/api/v1/anamnesis/records` | Todos do estúdio | Resumo de fichas preenchidas sem expor respostas clínicas em lote |
| `GET` | `/api/v1/anamnesis/records/{record_id}` | Todos do estúdio | Exibe ficha completa gravando `READ_SENSITIVE` em `audit_logs` |
| `POST` | `/api/v1/anamnesis/records` | Todos do estúdio | Salva ficha assinada presencialmente |
| `PUT/PATCH/DELETE` | `/api/v1/anamnesis/records/{record_id}` | Bloqueado (`409`) | Impede qualquer mutação ou exclusão de ficha assinada |
| `POST` | `/api/v1/anamnesis/public-links` | Todos do estúdio | Emite link temporário único para preenchimento via celular |
| `GET` | `/api/v1/public/anamnesis/{token}` | Público (Rate Limit) | Carrega formulário sanitizado sem autenticar |
| `POST` | `/api/v1/public/anamnesis/{token}` | Público (Rate Limit) | Submete ficha assinada e queima o token (`used_at`) |

### Módulo Piercing (`/api/v1/piercing` — requer módulo `"piercing"`)
| Método | Rota | Acesso | Descrição |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/v1/piercing/module-status` | Todos do estúdio | Confirma habilitação do módulo Piercing |
| `GET` | `/api/v1/piercing/services` | Todos do estúdio | Catálogo de serviços (perfuração, troca, recolocação, downsize) com filtro `service_category` |
| `GET` | `/api/v1/piercing/services/{service_id}` | Todos do estúdio | Detalhe do serviço |
| `POST` | `/api/v1/piercing/services` | `OWNER` | Cria serviço de perfuração |
| `PATCH` | `/api/v1/piercing/services/{service_id}` | `OWNER` | Atualiza serviço |
| `DELETE` | `/api/v1/piercing/services/{service_id}` | `OWNER` | *Soft delete* do serviço |
| `GET` | `/api/v1/piercing/products` | Todos (`cost_price` só `OWNER`) | Lista joias/insumos com filtros de material, calibre e estoque baixo |
| `GET` | `/api/v1/piercing/products/{product_id}` | Todos (`cost_price` só `OWNER`) | Detalhe do produto |
| `POST` | `/api/v1/piercing/products` | `OWNER` | Cadastra joia/insumo com carga inicial automática no Kardex |
| `PATCH` | `/api/v1/piercing/products/{product_id}` | `OWNER` | Atualiza metadados/preços (saldo físico bloqueado contra edição direta) |
| `DELETE` | `/api/v1/piercing/products/{product_id}` | `OWNER` | *Soft delete* do item |
| `GET` | `/api/v1/piercing/products/{product_id}/movements` | Todos (custo só `OWNER`) | Extrato Kardex imutável do produto |
| `POST` | `/api/v1/piercing/products/{product_id}/movements` | `OWNER` | Lança compra/ajuste atômico com `SELECT ... FOR UPDATE` |
| `GET` | `/api/v1/piercing/procedures` | Todos (`PROFESSIONAL` vê próprios) | Histórico técnico de perfurações e lotes de esterilização |
| `GET` | `/api/v1/piercing/procedures/downsize-reminders` | Todos (`PROFESSIONAL` vê próprios) | Fila de retornos de downsize (`overdue`, `next_7_days`, `all_pending`) |
| `POST` | `/api/v1/piercing/procedures` | Todos do estúdio | Registra ficha técnica calculando retorno de downsize (sem baixar estoque) |
| `PATCH` | `/api/v1/piercing/procedures/{procedure_id}` | Todos (escopado) | Atualiza anotações clínicas |
| `POST` | `/api/v1/piercing/procedures/{procedure_id}/complete-downsize` | Todos (escopado) | Conclui retorno de downsize |

### Módulo Tatuagem (`/api/v1/tattoo` — requer módulo `"tattoo"`)
| Método | Rota | Acesso | Descrição |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/v1/tattoo/module-status` | Todos do estúdio | Ponto de extensão pronto para estúdios com `"tattoo"` ativo |

### PDV, Comissões, Livro-Caixa, Comprovante & DRE (`/api/v1/finance`)
| Método | Rota | Acesso | Descrição |
| :--- | :--- | :--- | :--- |
| `POST` | `/api/v1/finance/sales` | `OWNER`, `RECEPTION` | Checkout PDV atômico: baixa estoque, abate sinal, split de pagamentos e comissões |
| `GET` | `/api/v1/finance/sales` | `OWNER`, `RECEPTION` | Lista vendas (CMV omitido para `RECEPTION`) |
| `GET` | `/api/v1/finance/sales/{sale_id}` | `OWNER`, `RECEPTION` | Detalhe da venda por papel |
| `GET` | `/api/v1/finance/sales/{sale_id}/receipt` | `OWNER`, `RECEPTION` | Comprovante do cliente + cuidados pós-piercing + data de downsize (zero custos) |
| `POST` | `/api/v1/finance/sales/{sale_id}/refund` | `OWNER` | Estorno imutável: devolve joias (`RETURN_REFUND`), caixa e reverte/compensa comissões |
| `GET` | `/api/v1/finance/commission-rules` | `OWNER` | Lista regras personalizadas de comissão (estúdio global e por profissional) |
| `GET` | `/api/v1/finance/commission-rules/resolve-preview` | `OWNER` | Simula a regra vencedora e divisão `% Profissional` vs `% Estúdio` |
| `POST` | `/api/v1/finance/commission-rules` | `OWNER` | Cria regra personalizada validando conflito ativo (`409 COMMISSION_RULE_CONFLICT`) |
| `PATCH` | `/api/v1/finance/commission-rules/{rule_id}` | `OWNER` | Atualiza percentual, nome, alvo ou status `is_active` da regra |
| `DELETE` | `/api/v1/finance/commission-rules/{rule_id}` | `OWNER` | *Soft delete* auditado da regra de comissão |
| `GET` | `/api/v1/finance/commissions` | `OWNER` | Lista gerencial de comissões da equipe (inclui `commission_rule_label`) |
| `POST` | `/api/v1/finance/commissions/payout` | `OWNER` | Liquida comissões `PENDING` gerando `COMMISSION_PAYOUT` único no caixa |
| `GET` | `/api/v1/finance/my-commissions` | Todos do estúdio | Resumo e extrato individual de comissões do usuário logado |
| `GET` | `/api/v1/finance/transactions` | `OWNER` | Livro-caixa imutável com totais de entradas, saídas e saldo |
| `POST` | `/api/v1/finance/transactions` | `OWNER` | Lança despesa fixa/variável, compra de estoque ou receita avulsa |
| `POST` | `/api/v1/finance/transactions/{id}/reverse` | `OWNER` | Gera contra-lançamento `REVERSAL` sem apagar o registro original |
| `GET` | `/api/v1/finance/daily-register` | `OWNER`, `RECEPTION` | Caixa operacional do dia no fuso do estúdio (omite custos, despesas e lucro) |
| `GET` | `/api/v1/finance/dashboard` | `OWNER` | Dashboard Executivo & DRE Simplificada do período |

### Módulo Campanhas WhatsApp (`/api/v1/marketing` — requer módulo `"whatsapp_marketing"`)
| Método | Rota | Acesso | Descrição |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/v1/marketing/templates` | `OWNER` | Lista modelos reutilizáveis de mensagem (`PROMOTION`, `REACTIVATION`, `BIRTHDAY`, `ANNOUNCEMENT`) |
| `POST` | `/api/v1/marketing/templates` | `OWNER` | Cria modelo validando whitelist de variáveis contra template injection |
| `PATCH` | `/api/v1/marketing/templates/{template_id}` | `OWNER` | Atualiza modelo reutilizável |
| `DELETE` | `/api/v1/marketing/templates/{template_id}` | `OWNER` | *Soft delete* auditado do modelo |
| `POST` | `/api/v1/marketing/audience/preview` | `OWNER` | Calcula funil LGPD/ECA (elegíveis, sem opt-in, menores <18, cooldown) e prévia interpolada (sem CPF/dados clínicos) |
| `GET` | `/api/v1/marketing/campaigns` | `OWNER`, `RECEPTION` | Lista campanhas com contadores agregados em SQL (`GROUP BY status`) |
| `POST` | `/api/v1/marketing/campaigns` | `OWNER` | Congela fila de destinatários elegíveis, renderiza mensagens e grava `CAMPAIGN_CREATED` |
| `GET` | `/api/v1/marketing/campaigns/{campaign_id}` | `OWNER`, `RECEPTION` | Detalhe da campanha e fila de destinatários com deep-link `https://wa.me/...` |
| `POST` | `/api/v1/marketing/campaigns/{campaign_id}/cancel` | `OWNER` | Cancela campanha ativa e registra `CAMPAIGN_CANCELLED` |
| `PATCH` | `/api/v1/marketing/campaigns/{campaign_id}/recipients/{recipient_id}` | `OWNER`, `RECEPTION` | Atualiza status (`SENT`, `FAILED`, `SKIPPED`, `OPTED_OUT`) sob `FOR UPDATE` com auto-conclusão e cascata LGPD |

### Auditoria LGPD (`/api/v1/audit-logs`)
| Método | Rota | Acesso | Descrição |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/v1/audit-logs` | `OWNER` | Consulta paginada da trilha `audit_logs` do estúdio com filtros no fuso local |

---

## 8. Topologia de Infraestrutura de Produção, Backup e CI/CD

### 8.1 Isolamento em Duas Redes Docker (`docker-compose.prod.yml`)
- **`caddy` (`frontend/Dockerfile.prod` + `infra/caddy/Caddyfile`):** Único container com portas publicadas no host (`80` e `443` TCP/UDP). Termina TLS (Let's Encrypt), aplica compressão `zstd`/`gzip`, política `Content-Security-Policy` compatível com o bundle React/Vite e `<canvas>` de assinatura (`img-src 'self' data: blob:`), serve a SPA compilada com `VITE_API_BASE_URL=/api/v1` (Same-Origin) e encaminha `/api/*` e `/health*` para `backend:8000`.
- **`backend` (`backend/Dockerfile.prod`):** Imagem multi-stage `python:3.12-slim` sem compiladores, rodando sob usuário não-root (`appuser`, UID `10001`), `entrypoint.prod.sh` com `pg_advisory_lock` antes de `alembic upgrade head` e **Gunicorn + UvicornWorker** (`WEB_CONCURRENCY`). Conectado a `crm_edge_net` (`172.28.0.0/24` -> `TRUSTED_PROXY_IPS=172.28.0.0/24`) e `crm_db_net` (`internal: true`), sem porta `8000` publicada no host.
- **`db` (`postgres:16-alpine`):** Isolado exclusivamente em `crm_db_net` (`internal: true`), inacessível tanto pela internet quanto pelo próprio container `caddy`, sem porta `5432` publicada no host.
- **Rotação de Logs:** Todos os serviços limitam arquivos de log (`json-file`, `max-size: "10m"`, `max-file: "5"`).

### 8.2 Continuidade de Negócios e CI/CD
- **Backup & Restore (`infra/scripts/`):** `backup_postgres.sh` gera dumps `-Fc`, valida sumário via `pg_restore --list`, aplica retenção local (`BACKUP_RETENTION_DAYS`) e replica off-site via `rclone` (Cloudflare R2 / S3 / B2). `restore_postgres.sh` executa restauração transacional limpa e valida contagens pós-restore.
- **GitHub Actions (`.github/workflows/ci.yml`):** A cada `push` ou `pull_request` em `main`, valida todas as migrations do zero em PostgreSQL 16 limpo, executa toda a suíte `pytest -v --cov=app`, publica o relatório visual `backend-coverage-html` (retenção de 7 dias), consolida o relatório unificado de métricas de código e cobertura no **Job Summary** (`collect_metrics.py --github-summary`), valida `tsc -b && vite build` e compila as imagens de produção (`Dockerfile.prod` + `caddy validate`).
