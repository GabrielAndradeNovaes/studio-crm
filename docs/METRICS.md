# Métricas de Engenharia & Cobertura de Testes — Studio Flow SaaS

Relatório consolidado gerado automaticamente pelo coletor determinístico `infra/scripts/collect_metrics.py` (Python AST + `radon` + `pytest-cov` + TypeScript Compiler API).

- **Gerado em (UTC):** `2026-12-02T12:49:30Z`
- **Commit Base:** `912ca7a`
- **Cobertura Global Backend (`app/`):** **89.16%** (5278 / 5920 stmts)

---

## 1. Visão Consolidada de Volume de Código (LOC)

| Escopo | Arquivos | Linhas Totais | Código (SLOC) | Comentários / Docstrings | Em Branco |
| :--- | ---: | ---: | ---: | ---: | ---: |
| **Backend Aplicação (`backend/app/`)** | 97 | 15670 | 13517 | 254 | 1899 |
| **Backend Testes (`backend/tests/`)** | 16 | 5440 | 4617 | 263 | 560 |
| **Migrations Alembic (`alembic/versions/`)** | 7 | 1875 | 1736 | 44 | 95 |
| **Frontend SPA (`frontend/src/`)** | 39 | 15668 | 14669 | 69 | 930 |
| **Total Consolidado** | **159** | **38653** | **34539** | **630** | **3484** |

---

## 2. Inventário Estrutural (AST Backend & Frontend)

| Indicador Arquitetural | Valor | Detalhamento |
| :--- | ---: | :--- |
| **Endpoints HTTP FastAPI** | **94** | `DELETE`: 8, `GET`: 41, `PATCH`: 11, `POST`: 31, `PUT`: 3 |
| **Classes Python (`app/`)** | **170** | Modelos ORM, Repositórios Multi-Tenant, Schemas Pydantic e Enums |
| **Funções Backend (`app/`)** | **396** | `263` assíncronas (`async def`) + `133` síncronas (`def`) |
| **Casos de Teste Pytest (`test_*`)** | **35** | Distribuídos em `16` módulos de teste |
| **Componentes React (`.tsx`)** | **43** | `21` páginas em `src/features/` + componentes reutilizáveis |
| **Funções & Handlers Frontend** | **855** | `FunctionDeclaration` (69) + `ArrowFunction` (783) + `FunctionExpression` (0) |
| **Contratos TypeScript (`interface`/`type`)** | **77** | `55` interfaces + `22` type aliases |

---

## 3. Qualidade & Complexidade Ciclomática Backend (`radon`)

- **Complexidade Ciclomática Média (`app/`):** **`4.09`** ( Nota **`A`** em `387` funções/métodos avaliados )
- **Índice de Manutenibilidade Médio (`MI`):** **`59.94`** ( Nota **`A`** )

### Top 5 Funções Mais Complexas (Pontos de Atenção para Refatoração)

| # | Função / Método | Arquivo | Linha | Complexidade | Rank |
| :---: | :--- | :--- | ---: | ---: | :---: |
| 1 | `checkout_pos_sale` | `backend/app/domains/core/finance/pos_service.py` | 256 | **83** | `F` |
| 2 | `evaluate_commission_precedence` | `backend/app/domains/core/finance/commission_rules_service.py` | 79 | **54** | `F` |
| 3 | `update_commission_rule` | `backend/app/domains/core/finance/commission_rules_service.py` | 725 | **39** | `E` |
| 4 | `get_executive_dashboard` | `backend/app/domains/core/finance/ledger_service.py` | 638 | **33** | `E` |
| 5 | `serialize_sales_for_role` | `backend/app/domains/core/finance/pos_service.py` | 94 | **31** | `E` |

---

## 4. Cobertura de Testes Backend por Domínio (`pytest-cov`)

- **Statements Totais (`app/`):** `5920`
- **Linhas Cobertas:** `5278`
- **Linhas Descobertas:** `642`
- **Percentual Total de Cobertura:** **`89.16%`**

### Cobertura por Domínio Arquitetural

| Domínio / Módulo | Arquivos | Statements | Cobertas | Descobertas | Cobertura (%) |
| :--- | ---: | ---: | ---: | ---: | ---: |
| `app (bootstrap & cli)` | 3 | 128 | 88 | 40 | **68.75%** |
| `app/api` | 1 | 29 | 29 | 0 | **100.00%** |
| `app/core` | 13 | 844 | 765 | 79 | **90.64%** |
| `domains/core/anamnesis` | 7 | 520 | 452 | 68 | **86.92%** |
| `domains/core/appointments` | 5 | 403 | 365 | 38 | **90.57%** |
| `domains/core/audit` | 3 | 78 | 73 | 5 | **93.59%** |
| `domains/core/auth` | 4 | 421 | 359 | 62 | **85.27%** |
| `domains/core/clients` | 5 | 315 | 279 | 36 | **88.57%** |
| `domains/core/finance` | 8 | 1589 | 1445 | 144 | **90.94%** |
| `domains/core/studios` | 6 | 377 | 349 | 28 | **92.57%** |
| `domains/core/users` | 6 | 414 | 357 | 57 | **86.23%** |
| `domains/piercing` | 1 | 14 | 14 | 0 | **100.00%** |
| `domains/piercing/inventory` | 5 | 329 | 297 | 32 | **90.27%** |
| `domains/piercing/procedures` | 5 | 292 | 263 | 29 | **90.07%** |
| `domains/piercing/services` | 5 | 159 | 135 | 24 | **84.91%** |
| `domains/tattoo` | 1 | 8 | 8 | 0 | **100.00%** |

### 5 Arquivos com Menor Cobertura Relativa

| Arquivo | Statements | Cobertas | Descobertas | Cobertura (%) |
| :--- | ---: | ---: | ---: | ---: |
| `backend/app/cli.py` | 63 | 26 | 37 | **41.27%** |
| `backend/app/domains/piercing/services/service.py` | 46 | 30 | 16 | **65.22%** |
| `backend/app/domains/core/users/service.py` | 186 | 136 | 50 | **73.12%** |
| `backend/app/domains/piercing/services/repository.py` | 21 | 16 | 5 | **76.19%** |
| `backend/app/domains/core/anamnesis/repository.py` | 35 | 27 | 8 | **77.14%** |

---

## 5. Quebra do Frontend por Extensão (`frontend/src/`)

| Extensão | Arquivos | Linhas Totais | Código (SLOC) | Comentários | Em Branco |
| :--- | ---: | ---: | ---: | ---: | ---: |
| `.ts` | 5 | 927 | 840 | 14 | 73 |
| `.tsx` | 33 | 14180 | 13351 | 37 | 792 |
| `.css` | 1 | 561 | 478 | 18 | 65 |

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
- `frontend/src/features/piercing/DownsizePage.tsx`
- `frontend/src/features/piercing/PiercingInventoryPage.tsx`
- `frontend/src/features/piercing/PiercingServicesPage.tsx`
- `frontend/src/features/pos/PosPage.tsx`
- `frontend/src/features/studio/OverviewPage.tsx`
- `frontend/src/features/studio/StudioSettingsPage.tsx`
- `frontend/src/features/studio/SuperAdminPage.tsx`
- `frontend/src/features/studio/TeamPage.tsx`
