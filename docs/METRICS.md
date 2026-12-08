# Métricas de Engenharia & Cobertura de Testes — Studio Flow SaaS

Relatório consolidado gerado automaticamente pelo coletor determinístico `infra/scripts/collect_metrics.py` (Python AST + `radon` + `pytest-cov` + TypeScript Compiler API).

- **Gerado em (UTC):** `2026-12-08T11:16:53Z`
- **Commit Base:** `4c80ab0`
- **Cobertura Global Backend (`app/`):** **89.45%** (6096 / 6815 stmts)

---

## 1. Visão Consolidada de Volume de Código (LOC)

| Escopo | Arquivos | Linhas Totais | Código (SLOC) | Comentários / Docstrings | Em Branco |
| :--- | ---: | ---: | ---: | ---: | ---: |
| **Backend Aplicação (`backend/app/`)** | 104 | 18233 | 15746 | 302 | 2185 |
| **Backend Testes (`backend/tests/`)** | 18 | 6489 | 5500 | 329 | 660 |
| **Migrations Alembic (`alembic/versions/`)** | 8 | 2340 | 2169 | 53 | 118 |
| **Frontend SPA (`frontend/src/`)** | 41 | 17937 | 16821 | 70 | 1046 |
| **Total Consolidado** | **171** | **44999** | **40236** | **754** | **4009** |

---

## 2. Inventário Estrutural (AST Backend & Frontend)

| Indicador Arquitetural | Valor | Detalhamento |
| :--- | ---: | :--- |
| **Endpoints HTTP FastAPI** | **105** | `DELETE`: 9, `GET`: 44, `PATCH`: 13, `POST`: 36, `PUT`: 3 |
| **Classes Python (`app/`)** | **201** | Modelos ORM, Repositórios Multi-Tenant, Schemas Pydantic e Enums |
| **Funções Backend (`app/`)** | **451** | `299` assíncronas (`async def`) + `152` síncronas (`def`) |
| **Casos de Teste Pytest (`test_*`)** | **40** | Distribuídos em `18` módulos de teste |
| **Componentes React (`.tsx`)** | **45** | `23` páginas em `src/features/` + componentes reutilizáveis |
| **Funções & Handlers Frontend** | **978** | `FunctionDeclaration` (74) + `ArrowFunction` (901) + `FunctionExpression` (0) |
| **Contratos TypeScript (`interface`/`type`)** | **89** | `62` interfaces + `27` type aliases |

---

## 3. Qualidade & Complexidade Ciclomática Backend (`radon`)

- **Complexidade Ciclomática Média (`app/`):** **`4.22`** ( Nota **`A`** em `442` funções/métodos avaliados )
- **Índice de Manutenibilidade Médio (`MI`):** **`58.72`** ( Nota **`A`** )

### Top 5 Funções Mais Complexas (Pontos de Atenção para Refatoração)

| # | Função / Método | Arquivo | Linha | Complexidade | Rank |
| :---: | :--- | :--- | ---: | ---: | :---: |
| 1 | `_evaluate_audience` | `backend/app/domains/marketing/service.py` | 489 | **104** | `F` |
| 2 | `checkout_pos_sale` | `backend/app/domains/core/finance/pos_service.py` | 256 | **83** | `F` |
| 3 | `evaluate_commission_precedence` | `backend/app/domains/core/finance/commission_rules_service.py` | 79 | **54** | `F` |
| 4 | `update_commission_rule` | `backend/app/domains/core/finance/commission_rules_service.py` | 725 | **39** | `E` |
| 5 | `get_executive_dashboard` | `backend/app/domains/core/finance/ledger_service.py` | 638 | **33** | `E` |

---

## 4. Cobertura de Testes Backend por Domínio (`pytest-cov`)

- **Statements Totais (`app/`):** `6815`
- **Linhas Cobertas:** `6096`
- **Linhas Descobertas:** `719`
- **Percentual Total de Cobertura:** **`89.45%`**

### Cobertura por Domínio Arquitetural

| Domínio / Módulo | Arquivos | Statements | Cobertas | Descobertas | Cobertura (%) |
| :--- | ---: | ---: | ---: | ---: | ---: |
| `app (bootstrap & cli)` | 3 | 129 | 89 | 40 | **68.99%** |
| `app/api` | 1 | 31 | 31 | 0 | **100.00%** |
| `app/core` | 13 | 881 | 802 | 79 | **91.03%** |
| `domains/core/anamnesis` | 7 | 527 | 459 | 68 | **87.10%** |
| `domains/core/appointments` | 5 | 403 | 365 | 38 | **90.57%** |
| `domains/core/audit` | 3 | 78 | 73 | 5 | **93.59%** |
| `domains/core/auth` | 4 | 421 | 359 | 62 | **85.27%** |
| `domains/core/clients` | 5 | 379 | 331 | 48 | **87.34%** |
| `domains/core/finance` | 8 | 1589 | 1445 | 144 | **90.94%** |
| `domains/core/studios` | 6 | 377 | 349 | 28 | **92.57%** |
| `domains/core/users` | 6 | 414 | 357 | 57 | **86.23%** |
| `domains/marketing` | 6 | 771 | 707 | 64 | **91.70%** |
| `domains/piercing` | 1 | 14 | 14 | 0 | **100.00%** |
| `domains/piercing/inventory` | 5 | 329 | 297 | 32 | **90.27%** |
| `domains/piercing/procedures` | 5 | 299 | 270 | 29 | **90.30%** |
| `domains/piercing/services` | 5 | 165 | 140 | 25 | **84.85%** |
| `domains/tattoo` | 1 | 8 | 8 | 0 | **100.00%** |

### 5 Arquivos com Menor Cobertura Relativa

| Arquivo | Statements | Cobertas | Descobertas | Cobertura (%) |
| :--- | ---: | ---: | ---: | ---: |
| `backend/app/cli.py` | 63 | 26 | 37 | **41.27%** |
| `backend/app/domains/piercing/services/service.py` | 46 | 30 | 16 | **65.22%** |
| `backend/app/domains/core/users/service.py` | 186 | 136 | 50 | **73.12%** |
| `backend/app/domains/piercing/services/repository.py` | 23 | 17 | 6 | **73.91%** |
| `backend/app/domains/core/anamnesis/repository.py` | 35 | 27 | 8 | **77.14%** |

---

## 5. Quebra do Frontend por Extensão (`frontend/src/`)

| Extensão | Arquivos | Linhas Totais | Código (SLOC) | Comentários | Em Branco |
| :--- | ---: | ---: | ---: | ---: | ---: |
| `.ts` | 5 | 1077 | 981 | 14 | 82 |
| `.tsx` | 35 | 16269 | 15337 | 37 | 895 |
| `.css` | 1 | 591 | 503 | 19 | 69 |

### Páginas Operacionais Mapeadas (`src/features/*Page.tsx`)

- `frontend/src/features/anamnesis/AnamnesisPage.tsx`
- `frontend/src/features/anamnesis/PublicAnamnesisPage.tsx`
- `frontend/src/features/appointments/AppointmentsPage.tsx`
- `frontend/src/features/audit/AuditLogsPage.tsx`
- `frontend/src/features/auth/AcceptInvitationPage.tsx`
- `frontend/src/features/auth/AccountSecurityPage.tsx`
- `frontend/src/features/auth/ForgotPasswordPage.tsx`
- `frontend/src/features/auth/LoginPage.tsx`
- `frontend/src/features/auth/OnboardingPage.tsx`
- `frontend/src/features/auth/ResetPasswordPage.tsx`
- `frontend/src/features/clients/ClientsPage.tsx`
- `frontend/src/features/finance/CommissionsPage.tsx`
- `frontend/src/features/finance/FinanceCashflowPage.tsx`
- `frontend/src/features/marketing/MarketingCampaignQueuePage.tsx`
- `frontend/src/features/marketing/MarketingCampaignsPage.tsx`
- `frontend/src/features/piercing/DownsizePage.tsx`
- `frontend/src/features/piercing/PiercingInventoryPage.tsx`
- `frontend/src/features/piercing/PiercingServicesPage.tsx`
- `frontend/src/features/pos/PosPage.tsx`
- `frontend/src/features/studio/OverviewPage.tsx`
- `frontend/src/features/studio/StudioSettingsPage.tsx`
- `frontend/src/features/studio/SuperAdminPage.tsx`
- `frontend/src/features/studio/TeamPage.tsx`
