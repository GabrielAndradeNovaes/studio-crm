# Métricas de Engenharia & Cobertura de Testes — Studio Flow SaaS

Relatório consolidado gerado automaticamente pelo coletor determinístico `infra/scripts/collect_metrics.py` (Python AST + `radon` + `pytest-cov` + TypeScript Compiler API).

- **Gerado em (UTC):** `2026-12-01T19:04:27Z`
- **Commit Base:** `3a6b6f9`
- **Cobertura Global Backend (`app/`):** **88.84%** (4810 / 5414 stmts)

---

## 1. Visão Consolidada de Volume de Código (LOC)

| Escopo | Arquivos | Linhas Totais | Código (SLOC) | Comentários / Docstrings | Em Branco |
| :--- | ---: | ---: | ---: | ---: | ---: |
| **Backend Aplicação (`backend/app/`)** | 95 | 14160 | 12187 | 223 | 1750 |
| **Backend Testes (`backend/tests/`)** | 15 | 4400 | 3717 | 218 | 465 |
| **Migrations Alembic (`alembic/versions/`)** | 6 | 1644 | 1535 | 34 | 75 |
| **Frontend SPA (`frontend/src/`)** | 38 | 14995 | 14029 | 69 | 897 |
| **Total Consolidado** | **154** | **35199** | **31468** | **544** | **3187** |

---

## 2. Inventário Estrutural (AST Backend & Frontend)

| Indicador Arquitetural | Valor | Detalhamento |
| :--- | ---: | :--- |
| **Endpoints HTTP FastAPI** | **90** | `DELETE`: 7, `GET`: 39, `PATCH`: 11, `POST`: 30, `PUT`: 3 |
| **Classes Python (`app/`)** | **162** | Modelos ORM, Repositórios Multi-Tenant, Schemas Pydantic e Enums |
| **Funções Backend (`app/`)** | **365** | `244` assíncronas (`async def`) + `121` síncronas (`def`) |
| **Casos de Teste Pytest (`test_*`)** | **29** | Distribuídos em `15` módulos de teste |
| **Componentes React (`.tsx`)** | **42** | `20` páginas em `src/features/` + componentes reutilizáveis |
| **Funções & Handlers Frontend** | **827** | `FunctionDeclaration` (68) + `ArrowFunction` (756) + `FunctionExpression` (0) |
| **Contratos TypeScript (`interface`/`type`)** | **74** | `52` interfaces + `22` type aliases |

---

## 3. Qualidade & Complexidade Ciclomática Backend (`radon`)

- **Complexidade Ciclomática Média (`app/`):** **`3.95`** ( Nota **`A`** em `356` funções/métodos avaliados )
- **Índice de Manutenibilidade Médio (`MI`):** **`60.55`** ( Nota **`A`** )

### Top 5 Funções Mais Complexas (Pontos de Atenção para Refatoração)

| # | Função / Método | Arquivo | Linha | Complexidade | Rank |
| :---: | :--- | :--- | ---: | ---: | :---: |
| 1 | `checkout_pos_sale` | `backend/app/domains/core/finance/pos_service.py` | 256 | **73** | `F` |
| 2 | `evaluate_commission_precedence` | `backend/app/domains/core/finance/commission_rules_service.py` | 79 | **54** | `F` |
| 3 | `update_commission_rule` | `backend/app/domains/core/finance/commission_rules_service.py` | 725 | **39** | `E` |
| 4 | `get_executive_dashboard` | `backend/app/domains/core/finance/ledger_service.py` | 559 | **33** | `E` |
| 5 | `serialize_sales_for_role` | `backend/app/domains/core/finance/pos_service.py` | 94 | **31** | `E` |

---

## 4. Cobertura de Testes Backend por Domínio (`pytest-cov`)

- **Statements Totais (`app/`):** `5414`
- **Linhas Cobertas:** `4810`
- **Linhas Descobertas:** `604`
- **Percentual Total de Cobertura:** **`88.84%`**

### Cobertura por Domínio Arquitetural

| Domínio / Módulo | Arquivos | Statements | Cobertas | Descobertas | Cobertura (%) |
| :--- | ---: | ---: | ---: | ---: | ---: |
| `app (bootstrap & cli)` | 3 | 134 | 85 | 49 | **63.43%** |
| `app/api` | 1 | 27 | 27 | 0 | **100.00%** |
| `app/core` | 12 | 696 | 641 | 55 | **92.10%** |
| `domains/core/anamnesis` | 7 | 459 | 398 | 61 | **86.71%** |
| `domains/core/appointments` | 5 | 384 | 342 | 42 | **89.06%** |
| `domains/core/audit` | 3 | 78 | 73 | 5 | **93.59%** |
| `domains/core/auth` | 4 | 380 | 315 | 65 | **82.89%** |
| `domains/core/clients` | 5 | 315 | 264 | 51 | **83.81%** |
| `domains/core/finance` | 8 | 1573 | 1428 | 145 | **90.78%** |
| `domains/core/studios` | 6 | 373 | 343 | 30 | **91.96%** |
| `domains/core/users` | 5 | 199 | 183 | 16 | **91.96%** |
| `domains/piercing` | 1 | 14 | 14 | 0 | **100.00%** |
| `domains/piercing/inventory` | 5 | 328 | 296 | 32 | **90.24%** |
| `domains/piercing/procedures` | 5 | 288 | 259 | 29 | **89.93%** |
| `domains/piercing/services` | 5 | 158 | 134 | 24 | **84.81%** |
| `domains/tattoo` | 1 | 8 | 8 | 0 | **100.00%** |

### 5 Arquivos com Menor Cobertura Relativa

| Arquivo | Statements | Cobertas | Descobertas | Cobertura (%) |
| :--- | ---: | ---: | ---: | ---: |
| `backend/app/cli.py` | 65 | 23 | 42 | **35.38%** |
| `backend/app/domains/piercing/services/service.py` | 46 | 30 | 16 | **65.22%** |
| `backend/app/core/mailer.py` | 65 | 47 | 18 | **72.31%** |
| `backend/app/domains/core/clients/service.py` | 99 | 72 | 27 | **72.73%** |
| `backend/app/domains/piercing/services/repository.py` | 21 | 16 | 5 | **76.19%** |

---

## 5. Quebra do Frontend por Extensão (`frontend/src/`)

| Extensão | Arquivos | Linhas Totais | Código (SLOC) | Comentários | Em Branco |
| :--- | ---: | ---: | ---: | ---: | ---: |
| `.ts` | 5 | 886 | 802 | 14 | 70 |
| `.tsx` | 32 | 13548 | 12749 | 37 | 762 |
| `.css` | 1 | 561 | 478 | 18 | 65 |

### Páginas Operacionais Mapeadas (`src/features/*Page.tsx`)

- `frontend/src/features/anamnesis/AnamnesisPage.tsx`
- `frontend/src/features/anamnesis/PublicAnamnesisPage.tsx`
- `frontend/src/features/appointments/AppointmentsPage.tsx`
- `frontend/src/features/audit/AuditLogsPage.tsx`
- `frontend/src/features/auth/AccountSecurityPage.tsx`
- `frontend/src/features/auth/ForgotPasswordPage.tsx`
- `frontend/src/features/auth/LoginPage.tsx`
- `frontend/src/features/auth/OnboardingPage.tsx`
- `frontend/src/features/auth/ResetPasswordPage.tsx`
- `frontend/src/features/clients/ClientsPage.tsx`
- `frontend/src/features/finance/CommissionsPage.tsx`
- `frontend/src/features/finance/FinanceCashflowPage.tsx`
- `frontend/src/features/piercing/DownsizePage.tsx`
- `frontend/src/features/piercing/PiercingInventoryPage.tsx`
- `frontend/src/features/piercing/PiercingServicesPage.tsx`
- `frontend/src/features/pos/PosPage.tsx`
- `frontend/src/features/studio/OverviewPage.tsx`
- `frontend/src/features/studio/StudioSettingsPage.tsx`
- `frontend/src/features/studio/SuperAdminPage.tsx`
- `frontend/src/features/studio/TeamPage.tsx`
