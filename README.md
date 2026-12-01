# Studio Flow SaaS — CRM, Operacional & Financeiro (Piercing & Tatuagem)

Plataforma SaaS B2B **multi-tenant** de CRM, Agenda, Anamnese Clínica (LGPD), Estoque/Kardex, PDV, Comissões e Gestão Financeira voltada para estúdios de **Body Piercing** (MVP completo em produção) e arquitetada de forma **modular** para ativação por estúdio do módulo de **Tatuagem** sem refatoração estrutural.

---

## Documentação Técnica (Documentação Viva)

- **[Arquitetura, Segurança, RBAC e Rotas (`docs/ARCHITECTURE.md`)](docs/ARCHITECTURE.md):** Separação Core vs. Módulos, árvore comentada do monorepo, fluxo JWT em memória + Refresh Cookie rotativo (`family_id`), isolamento multi-tenant anti-IDOR, matriz RBAC, conformidade LGPD, hardening de produção e mapa consolidado das rotas `/api/v1`.
- **[Banco de Dados, Diagrama ER e Integridade (`docs/DATABASE.md`)](docs/DATABASE.md):** Diagrama `erDiagram` em Mermaid, dicionário detalhado das **22 tabelas** PostgreSQL, índices parciais (`NULLS NOT DISTINCT`), constraints `CHECK`, histórico de migrations Alembic (`0001` a `0006`) e regras transacionais (sinal sem duplicidade, Kardex `FOR UPDATE`, motor de precedência de comissões e snapshots contábeis).
- **[Deploy em Produção, HTTPS, Backup/R2 e Rollback (`docs/DEPLOY.md`)](docs/DEPLOY.md):** Runbook completo de provisionamento de VPS Ubuntu (UFW), DNS, Caddy HTTPS automático, `.env.prod`, SMTP transacional, agendamento de backup diário (`cron` + Cloudflare R2) e procedimento seguro de atualização/rollback.
- **[Histórico de Versões (`CHANGELOG.md`)](CHANGELOG.md):** Registro cronológico completo das Fases 1 a 6 e evoluções de produto no padrão *Keep a Changelog*.

---

## Stack Tecnológica

- **Backend (`/backend`):** Python 3.12+, FastAPI, SQLAlchemy 2.0 (Async), PostgreSQL 16 (`asyncpg`), Alembic, Pydantic v2, Argon2id (`pwdlib`), PyJWT.
- **Frontend (`/frontend`):** React 18, TypeScript, Vite, Tailwind CSS, TanStack Query, `temporal-polyfill` (fusos horários IANA exatos), sistema multi-temas (6 paletas de cores + modo Claro/Escuro/Sistema em `/account`), central de regras flexíveis de comissão com simulador em tempo real, componentes acessíveis com `<dialog>` nativo, abas acessíveis e layout de impressão `@media print`.
- **Qualidade & Infra:** Pytest + `pytest-asyncio` + `httpx` (28 testes automatizados cobrindo segurança, multi-tenancy, LGPD, Kardex, motor de comissões e contabilidade), Docker & Docker Compose.

---

## Pré-Requisitos

- **Com Docker (recomendado):** Docker Engine 24+ e Docker Compose v2+.
- **Execução Local (sem Docker):** Python 3.12+, Node.js 20+ (`npm`) e PostgreSQL 16+.

---

## Variáveis de Ambiente Principais (`.env`)

Copie `.env.example` para `.env` antes de iniciar. Principais grupos de configuração:

| Variável | Padrão (`.env.example`) | Finalidade |
| :--- | :--- | :--- |
| `APP_ENV` | `development` | Ambiente (`development`, `test`, `staging`, `production`). Em `production`, ativa HSTS e exige `COOKIE_SECURE=true`, `JWT_SECRET_KEY` forte e `CORS_ORIGINS` explícito. |
| `DATABASE_URL` | `postgresql+asyncpg://...` | String de conexão assíncrona do PostgreSQL 16. |
| `JWT_SECRET_KEY` | *(chave dev)* | Segredo de assinatura JWT (`openssl rand -hex 32` em produção). |
| `COOKIE_SECURE` | `false` | Define flag `Secure` no cookie `HttpOnly` de Refresh Token (`true` em HTTPS/produção). |
| `CORS_ORIGINS` | `http://localhost:5173,...` | Origens permitidas separadas por vírgula (`*` é bloqueado). |
| `TRUSTED_PROXY_IPS` | *(vazio)* | IPs/CIDRs de proxies reversos confiáveis (ex.: `10.0.0.0/8,172.16.0.0/12`) autorizados a enviar `X-Forwarded-For` / `X-Real-IP`. |
| `MAIL_PROVIDER` | `console` | `console` (loga no terminal em dev/teste) ou `smtp` (envio real com `STARTTLS`). |
| `SMTP_HOST` / `SMTP_PORT` / `SMTP_FROM` | `localhost` / `587` | Parâmetros do servidor SMTP transacional para recuperação de senha. |
| `FRONTEND_BASE_URL` | `http://localhost:5173` | URL base usada nos links de redefinição de senha (`/redefinir-senha?token=...`). |
| `AUTO_SEED_SUPERADMIN` | `true` | Quando `true`, garante a criação do SuperAdmin global no startup usando `SUPERADMIN_EMAIL` e `SUPERADMIN_PASSWORD`. |

---

## Como Executar com Docker

```bash
cp .env.example .env
docker compose up --build -d
```

- **Aplicação Web (Frontend):** http://localhost:5173
- **Documentação Interativa API (Swagger):** http://localhost:8000/docs
- **Healthchecks Operacionais:** http://localhost:8000/health/live e http://localhost:8000/health/ready

### Como Acessar para Testar
1. **Operação Completa de Estúdio (`OWNER`):** Acesse http://localhost:5173/onboarding (ou clique em **"Criar conta do estúdio"** na tela de login) para criar seu estúdio com o módulo Piercing e taxas padrão já configurados.
2. **Painel Global SaaS (`SUPERADMIN`):** Use as credenciais iniciais definidas no seu `.env` (veja `.env.example`) para gerenciar estúdios em `/admin`.

### Comandos Úteis de Banco e CLI no Docker

```bash
# Aplicar migrations pendentes manualmente
docker compose exec backend alembic upgrade head

# Criar ou promover um SuperAdmin via CLI
docker compose exec backend python -m app.cli seed-superadmin
```

---

## Como Executar Localmente (Desenvolvimento)

```powershell
# 1. Backend
cd backend
python -m venv .venv
.\.venv\Scripts\pip install -e ".[dev]"
.\.venv\Scripts\alembic upgrade head
.\.venv\Scripts\uvicorn app.main:app --reload --port 8000

# 2. Frontend (em outro terminal)
cd frontend
npm install
npm run dev
```

---

## Testes Automatizados e Build de Produção

```powershell
# Suíte completa Pytest (Fases 1 a 5: Auth, Multi-Tenancy, LGPD, Kardex, PDV, DRE, Hardening)
.\backend\.venv\Scripts\pytest.exe -v backend\tests

# Verificação estrita TypeScript + Build de Produção Vite
npm --prefix frontend run build
```

---

## Deploy em Produção (HTTPS + Caddy + Backup Automatizado)

Para colocar o SaaS no ar em uma VPS Linux com TLS automático, banco isolado sem portas expostas e backup off-site:

```bash
cp .env.prod.example .env.prod
chmod 600 .env.prod
# Edite .env.prod com APP_DOMAIN, segredos gerados via openssl e credenciais SMTP
./infra/scripts/deploy.sh
```

Consulte o passo a passo completo em **[`docs/DEPLOY.md`](docs/DEPLOY.md)**.
