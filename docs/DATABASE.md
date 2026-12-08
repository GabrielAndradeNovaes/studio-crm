# Banco de Dados & Integridade Contábil — Studio Flow SaaS

Especificação técnica completa do banco **PostgreSQL 16** (compatível em testes automatizados com SQLite via `JSONVariant` e `PRAGMA foreign_keys=ON`), cobrindo as **27 tabelas** do schema após a migration `20261207_0008`.

---

## 1. Diagrama Entidade-Relacionamento (`erDiagram`)

```mermaid
erDiagram
    STUDIOS ||--o{ STUDIO_MEMBERSHIPS : "possui membros"
    USERS ||--o{ STUDIO_MEMBERSHIPS : "atua em"
    STUDIOS ||--o{ PAYMENT_METHOD_CONFIGS : "configura taxas"
    USERS ||--o{ REFRESH_TOKENS : "mantem sessoes"
    STUDIOS |o--o{ REFRESH_TOKENS : "escopo opcional"
    USERS ||--o{ PASSWORD_RESET_TOKENS : "solicita reset"
    STUDIOS |o--o{ AUDIT_LOGS : "audita tenant"
    USERS |o--o{ AUDIT_LOGS : "executa acao"

    STUDIOS ||--o{ CLIENTS : "cadastra"
    STUDIOS ||--o{ PIERCING_SERVICES : "oferta"
    STUDIOS ||--o{ PIERCING_PRODUCTS : "estoca"
    PIERCING_PRODUCTS ||--o{ INVENTORY_MOVEMENTS : "registra kardex"

    CLIENTS ||--o{ APPOINTMENTS : "agenda"
    USERS ||--o{ APPOINTMENTS : "atende"
    PIERCING_SERVICES |o--o{ APPOINTMENTS : "estima duracao"

    STUDIOS ||--o{ ANAMNESIS_TEMPLATES : "versiona"
    CLIENTS ||--o{ ANAMNESIS_RECORDS : "assina"
    ANAMNESIS_TEMPLATES ||--o{ ANAMNESIS_RECORDS : "estrutura"
    APPOINTMENTS |o--o{ ANAMNESIS_RECORDS : "vincula"
    CLIENTS ||--o{ ANAMNESIS_PUBLIC_LINKS : "recebe link"
    ANAMNESIS_RECORDS |o--o| ANAMNESIS_PUBLIC_LINKS : "gera ficha"

    CLIENTS ||--o{ PIERCING_PROCEDURES : "realiza"
    APPOINTMENTS |o--o{ PIERCING_PROCEDURES : "origina"
    PIERCING_SERVICES ||--o{ PIERCING_PROCEDURES : "padroniza"
    PIERCING_PRODUCTS |o--o{ PIERCING_PROCEDURES : "rastreia joia"

    STUDIOS ||--o{ SALES : "fatura"
    CLIENTS |o--o{ SALES : "compra"
    APPOINTMENTS |o--o{ SALES : "converte em venda"
    SALES ||--|{ SALE_ITEMS : "contem"
    SALES |o--o{ PAYMENTS : "recebe checkout"
    APPOINTMENTS |o--o{ PAYMENTS : "recebe sinal"
    STUDIOS ||--o{ FINANCIAL_TRANSACTIONS : "escritura livro-caixa"
    FINANCIAL_TRANSACTIONS |o--o| FINANCIAL_TRANSACTIONS : "estorna (reversed_transaction_id)"
    SALES ||--o{ COMMISSIONS : "gera"
    SALE_ITEMS |o--o{ COMMISSIONS : "calcula item"
    FINANCIAL_TRANSACTIONS |o--o{ COMMISSIONS : "liquida repasse"

    STUDIOS ||--o{ COMMISSION_RULES : "define regras"
    USERS |o--o{ COMMISSION_RULES : "personaliza profissional"
    PIERCING_SERVICES |o--o{ COMMISSION_RULES : "alvo servico"
    PIERCING_PRODUCTS |o--o{ COMMISSION_RULES : "alvo produto"
    STUDIOS ||--o{ STUDIO_INVITATIONS : "convida membros"
    USERS |o--o{ STUDIO_INVITATIONS : "emite convite"
    STUDIOS ||--o{ MARKETING_TEMPLATES : "modela mensagens"
    STUDIOS ||--o{ MARKETING_CAMPAIGNS : "dispara campanhas"
    MARKETING_TEMPLATES |o--o{ MARKETING_CAMPAIGNS : "baseia texto"
    MARKETING_CAMPAIGNS ||--|{ MARKETING_CAMPAIGN_RECIPIENTS : "enfileira envios"
    CLIENTS ||--o{ MARKETING_CAMPAIGN_RECIPIENTS : "recebe campanha"
    USERS |o--o{ MARKETING_CAMPAIGN_RECIPIENTS : "opera envio"
    RATE_LIMIT_HITS {
        uuid id PK
        varchar bucket_key
        timestamptz hit_at
    }
```

---

## 2. Governança de Mutabilidade: Soft Delete vs. Imutáveis (Append-Only)

| Classificação | Tabelas | Regra de Integridade |
| :--- | :--- | :--- |
| **Mutáveis com Soft Delete (`deleted_at`)** | `users`, `clients`, `piercing_services`, `piercing_products`, `appointments`, `commission_rules`, `marketing_templates`, `marketing_campaigns` | Exclusão física proibida na operação; `deleted_at` preserva FKs históricas em vendas, anamneses, campanhas e Kardex. |
| **Configuração / Estado Operacional** | `studios`, `studio_memberships`, `studio_invitations`, `payment_method_configs`, `anamnesis_templates`, `anamnesis_public_links`, `piercing_procedures`, `refresh_tokens`, `password_reset_tokens` | Atualizam flags controladas (`is_active`, `used_at`, `accepted_at`, `revoked_at`, `session_version`, `downsize_completed_at`). Templates criam nova linha `version + 1` ao editar. |
| **Infraestrutura Efêmera (`UNLOGGED`)** | `rate_limit_hits` | Tabela `UNLOGGED` no PostgreSQL usada pelo rate limiter compartilhado entre workers (`RATE_LIMIT_BACKEND=postgres`) com limpeza periódica automática. |
| **Transacionais com Transição Controlada** | `sales`, `commissions`, `marketing_campaign_recipients` | Sem `DELETE` operacional; `sales.status` transita `COMPLETED -> REFUNDED`; `commissions.status` transita `PENDING -> PAID|REVERSED`; `marketing_campaign_recipients` é imutável na audiência/mensagem renderizada e transita `PENDING -> SENT|FAILED|SKIPPED|OPTED_OUT`. |
| **Estritamente Imutáveis / Append-Only** | `anamnesis_records`, `inventory_movements`, `payments`, `financial_transactions`, `audit_logs` | **Zero `UPDATE` de valores e zero `DELETE`**. Correções contábeis ou de estoque ocorrem exclusivamente via novos registros (`REVERSAL` / `RETURN_REFUND` / `ADJUSTMENT`). |

---

## 3. Dicionário Completo das Tabelas (27 Tabelas)

> Convenções globais: todas as chaves primárias (`id`) são `UUID` geradas na aplicação; todos os carimbos temporais usam `TIMESTAMPTZ` em UTC; todos os valores monetários usam `NUMERIC(12,2)` mapeado para `Decimal` (`ROUND_HALF_UP`).

### 3.1 `studios` (Tenant Raiz)
- **Colunas:** `id` (UUID PK), `name` (VARCHAR 160), `slug` (VARCHAR 100 NOT NULL), `document` (VARCHAR 32 NULL), `phone` (VARCHAR 32 NULL), `plan_tier` (VARCHAR 40), `enabled_modules` (JSONB, ex.: `["piercing"]`), `timezone` (VARCHAR 64, padrão `"America/Sao_Paulo"`), `subscription_status` (VARCHAR 20: `TRIAL|ACTIVE|PAST_DUE|SUSPENDED`), `trial_ends_at` (TIMESTAMPTZ NULL), `commission_deducts_payment_fee` (BOOLEAN, padrão `false`), `is_active` (BOOLEAN), `created_at`, `updated_at`.
- **Índices:** `ix_studios_slug` (`UNIQUE` em `slug`).

### 3.2 `users` (Identidade Global Multi-Estúdio)
- **Colunas:** `id` (UUID PK), `name` (VARCHAR 150), `email` (VARCHAR 255 NOT NULL), `password_hash` (VARCHAR 255 Argon2id), `is_superadmin` (BOOLEAN), `is_active` (BOOLEAN), `session_version` (INTEGER NOT NULL DEFAULT `1` — revogação imediata de JWTs `sv`), `last_login_at` (TIMESTAMPTZ NULL), `created_at`, `updated_at`, `deleted_at` (TIMESTAMPTZ NULL).
- **Índices:** `ix_users_email` (`UNIQUE` em `email`).

### 3.3 `studio_memberships` (Vínculo RBAC + Comissões por Estúdio)
- **Colunas:** `id` (UUID PK), `studio_id` (FK `studios.id` CASCADE), `user_id` (FK `users.id` CASCADE), `role` (VARCHAR 20: `OWNER|RECEPTION|PROFESSIONAL`), `commission_service_pct` (`NUMERIC(5,2)`), `commission_product_pct` (`NUMERIC(5,2)`), `is_active` (BOOLEAN), `created_at`, `updated_at`.
- **Constraints & Índices:** `uq_studio_memberships_studio_user` (`UNIQUE(studio_id, user_id)`), `ix_studio_memberships_studio_id`, `ix_studio_memberships_user_id`.

### 3.4 `payment_method_configs` (Taxas de Adquirência por Estúdio)
- **Colunas:** `id` (UUID PK), `studio_id` (FK `studios.id` CASCADE), `method` (VARCHAR 20: `PIX|CREDIT_CARD|DEBIT_CARD|CASH`), `label` (VARCHAR 80), `fee_percentage` (`NUMERIC(5,2)`), `fixed_fee` (`NUMERIC(12,2)`), `is_active` (BOOLEAN), `created_at`, `updated_at`.
- **Constraints & Índices:** `uq_payment_method_configs_studio_method` (`UNIQUE(studio_id, method)`), `ix_payment_method_configs_studio_id`.

### 3.5 `refresh_tokens` (Sessões Rotativas com Detecção de Reuso)
- **Colunas:** `id` (UUID PK), `studio_id` (FK `studios.id` CASCADE, NULLABLE para SuperAdmin global), `user_id` (FK `users.id` CASCADE), `token_hash` (VARCHAR 64 SHA-256), `family_id` (UUID), `expires_at` (TIMESTAMPTZ), `revoked_at` (TIMESTAMPTZ NULL), `ip_address` (VARCHAR 64 NULL), `user_agent` (VARCHAR 512 NULL), `created_at`.
- **Índices:** `ix_refresh_tokens_token_hash` (`UNIQUE`), `ix_refresh_tokens_user_family` (`(user_id, family_id)`), `ix_refresh_tokens_studio_id`.

### 3.6 `password_reset_tokens` (Recuperação Segura de Senha — Fase 5)
- **Colunas:** `id` (UUID PK), `user_id` (FK `users.id` CASCADE), `token_hash` (VARCHAR 64 SHA-256), `expires_at` (TIMESTAMPTZ, TTL 30 min), `used_at` (TIMESTAMPTZ NULL), `requested_ip` (VARCHAR 64 NULL), `created_at`.
- **Índices:** `ix_password_reset_tokens_token_hash` (`UNIQUE`), `ix_password_reset_tokens_user_id`, `ix_password_reset_tokens_user_active` (`(user_id, used_at, expires_at)`).

### 3.7 `audit_logs` (Trilha Imutável LGPD & Segurança)
- **Colunas:** `id` (UUID PK), `studio_id` (FK `studios.id` CASCADE, NULLABLE), `actor_user_id` (FK `users.id` SET NULL, NULLABLE), `entity_name` (VARCHAR 80), `entity_id` (VARCHAR 64), `action` (VARCHAR 30), `metadata_diff` (JSONB NULL), `ip_address` (VARCHAR 64 NULL), `user_agent` (VARCHAR 512 NULL), `created_at`.
- **Índices Compostos:** `ix_audit_logs_studio_created` (`(studio_id, created_at)`), `ix_audit_logs_entity` (`(studio_id, entity_name, entity_id)`), `ix_audit_logs_actor_user_id`.

### 3.8 `clients` (CRM de Clientes, Responsável Legal & Opt-in LGPD)
- **Colunas:** `id` (UUID PK), `studio_id` (FK `studios.id` CASCADE), `full_name` (VARCHAR 160), `whatsapp` (VARCHAR 24, somente dígitos), `email` (VARCHAR 255 NULL), `birth_date` (DATE), `cpf` (VARCHAR 14 NULL), `lead_source` (VARCHAR 20), `tags` (JSONB), `notes` (TEXT NULL), `guardian_name` (VARCHAR 160 NULL), `guardian_cpf` (VARCHAR 14 NULL), `guardian_whatsapp` (VARCHAR 24 NULL), `guardian_relationship` (VARCHAR 60 NULL), `marketing_opt_in` (BOOLEAN NOT NULL DEFAULT `false`), `marketing_opt_in_at` (TIMESTAMPTZ NULL), `marketing_opt_out_at` (TIMESTAMPTZ NULL), `created_by`, `updated_by`, `created_at`, `updated_at`, `deleted_at`.
- **Índices & Índices Parciais:**
  - `ix_clients_studio_name` (`(studio_id, full_name)`)
  - `uq_clients_studio_whatsapp_active`: `UNIQUE (studio_id, whatsapp) WHERE deleted_at IS NULL` (permite recadastrar um WhatsApp caso o cliente anterior tenha sofrido *soft delete*).
  - `ix_clients_studio_marketing_opt_in`: `(studio_id, marketing_opt_in) WHERE deleted_at IS NULL AND marketing_opt_in = true` (acelera consultas de audiência elegível).

### 3.9 `piercing_services` (Catálogo de Serviços e Perfurações)
- **Colunas:** `id` (UUID PK), `studio_id` (FK `studios.id` CASCADE), `name` (VARCHAR 150), `service_category` (VARCHAR 40, padrão `'PIERCING'`: `PIERCING|JEWELRY_CHANGE|REINSERTION|DOWNSIZE|OTHER`), `anatomical_site` (VARCHAR 80), `body_region` (VARCHAR 40 NULL: `EAR|NOSE|LIP|NAVEL|EYEBROW|TONGUE|SURFACE_MICRODERMAL|INTIMATE|OTHER`), `duration_minutes` (INTEGER), `base_price` (`NUMERIC(12,2)`), `return_days_downsize` (INTEGER NULL — `NULL` ou `0` em serviços sem lembrete de retorno), `aftercare_instructions` (TEXT NULL), `is_active` (BOOLEAN), `created_by`, `updated_by`, `created_at`, `updated_at`, `deleted_at`.
- **Constraints `CHECK` & Índices:** `ck_piercing_services_duration_positive` (`duration_minutes > 0`), `ck_piercing_services_base_price_non_negative` (`base_price >= 0`), `ck_piercing_services_downsize_days_non_negative` (`return_days_downsize IS NULL OR return_days_downsize >= 0`), `ix_piercing_services_studio_site` (`(studio_id, anatomical_site)`), `ix_piercing_services_studio_category` (`(studio_id, service_category)`).

### 3.10 `piercing_products` (Joias e Insumos Pós-Piercing)
- **Colunas:** `id` (UUID PK), `studio_id` (FK `studios.id` CASCADE), `sku` (VARCHAR 60 NULL), `name` (VARCHAR 160), `item_type` (VARCHAR 30: `JEWELRY|AFTERCARE_PRODUCT`), `category_site` (VARCHAR 80 NULL), `material` (VARCHAR 80 NULL), `threading_type` (VARCHAR 60 NULL), `gauge_thickness` (VARCHAR 32 NULL), `length_diameter` (VARCHAR 32 NULL), `cost_price` (`NUMERIC(12,2)` — confidencial `OWNER`), `sale_price` (`NUMERIC(12,2)`), `stock_quantity` (INTEGER), `min_stock_alert` (INTEGER), `is_active` (BOOLEAN), `created_by`, `updated_by`, `created_at`, `updated_at`, `deleted_at`.
- **Constraints `CHECK` & Índice Único Parcial:**
  - `cost_price >= 0`, `sale_price >= 0`, `stock_quantity >= 0`, `min_stock_alert >= 0`.
  - `uq_piercing_products_studio_sku_active`: `UNIQUE (studio_id, sku) WHERE sku IS NOT NULL AND deleted_at IS NULL`.
  - Índices compostos: `ix_piercing_products_studio_type`, `ix_piercing_products_studio_material`.

### 3.11 `inventory_movements` (Kardex Imutável)
- **Colunas:** `id` (UUID PK), `studio_id` (FK `studios.id` CASCADE), `product_id` (FK `piercing_products.id` RESTRICT), `movement_type` (VARCHAR 30: `IN_PURCHASE|OUT_SALE|RETURN_REFUND|ADJUSTMENT`), `quantity_delta` (INTEGER), `resulting_stock` (INTEGER), `unit_cost_snapshot` (`NUMERIC(12,2)` — confidencial `OWNER`), `reference_sale_id` (UUID NULL), `reason` (VARCHAR 255), `created_by` (FK `users.id` SET NULL), `created_at`.
- **Constraints `CHECK` & Índices:** `quantity_delta != 0`, `resulting_stock >= 0`, `ix_inventory_movements_studio_product_created` (`(studio_id, product_id, created_at)`).

### 3.12 `appointments` (Agenda Operacional & Estado do Sinal)
- **Colunas:** `id` (UUID PK), `studio_id` (FK `studios.id` CASCADE), `client_id` (FK `clients.id` RESTRICT), `professional_id` (FK `users.id` RESTRICT), `module` (VARCHAR 30), `service_id` (FK `piercing_services.id` SET NULL), `start_at` (TIMESTAMPTZ), `end_at` (TIMESTAMPTZ), `status` (VARCHAR 25: `AGENDADO|CONFIRMADO|EM_ATENDIMENTO|CONCLUIDO|CANCELADO|FALTOU`), `notes` (TEXT NULL), `deposit_amount` (`NUMERIC(12,2)`), `deposit_payment_method` (VARCHAR 20 NULL), `deposit_status` (VARCHAR 25: `NONE|PAID|APPLIED_TO_SALE|REFUNDED|FORFEITED`), `deposit_paid_at` (TIMESTAMPTZ NULL), `created_by`, `updated_by`, `created_at`, `updated_at`, `deleted_at`.
- **Constraints `CHECK` & Índices:** `end_at > start_at`, `deposit_amount >= 0`, `ix_appointments_studio_prof_start` (`(studio_id, professional_id, start_at)`), `ix_appointments_studio_client`.

### 3.13 `anamnesis_templates` (Modelos Versionados por Módulo)
- **Colunas:** `id` (UUID PK), `studio_id` (FK `studios.id` CASCADE), `module` (VARCHAR 30), `version` (INTEGER), `title` (VARCHAR 180), `fields_schema` (JSONB), `consent_text` (TEXT), `is_active` (BOOLEAN), `created_by`, `updated_by`, `created_at`, `updated_at`.
- **Constraints & Índices:** `uq_anamnesis_templates_studio_module_version` (`UNIQUE(studio_id, module, version)`), `ix_anamnesis_templates_studio_mod_active` (`(studio_id, module, is_active)`).

### 3.14 `anamnesis_records` (Fichas Clínicas Assinadas — Imutáveis)
- **Colunas:** `id` (UUID PK), `studio_id` (FK `studios.id` CASCADE), `client_id` (FK `clients.id` RESTRICT), `appointment_id` (FK `appointments.id` SET NULL), `template_id` (FK `anamnesis_templates.id` RESTRICT), `template_version` (INTEGER), `module` (VARCHAR 30), `answers` (JSONB — limitado a 32 KB e 2.000 chars por texto), `guardian_signed_name` (VARCHAR 160 NULL), `client_birth_date_snapshot` (DATE NULL), `is_minor_snapshot` (BOOLEAN NOT NULL DEFAULT `false`), `consent_accepted` (BOOLEAN), `consent_accepted_at` (TIMESTAMPTZ NULL), `consent_ip` (VARCHAR 64 NULL), `consent_user_agent` (VARCHAR 512 NULL), `signature_payload` (TEXT NULL), `created_by`, `updated_by`, `created_at`, `updated_at`.
- **Índices Compostos:** `ix_anamnesis_records_studio_client`, `ix_anamnesis_records_studio_appt`.

### 3.15 `anamnesis_public_links` (Tokens Temporários de Autoatendimento)
- **Colunas:** `id` (UUID PK), `studio_id` (FK `studios.id` CASCADE), `client_id` (FK `clients.id` CASCADE), `appointment_id` (FK `appointments.id` SET NULL), `template_id` (FK `anamnesis_templates.id` RESTRICT), `token_hash` (VARCHAR 64 SHA-256 `UNIQUE`), `expires_at` (TIMESTAMPTZ), `used_at` (TIMESTAMPTZ NULL), `resulting_record_id` (FK `anamnesis_records.id` SET NULL), `created_by`, `created_at`.

### 3.16 `piercing_procedures` (Ficha Técnica Sanitária & Downsize)
- **Colunas:** `id` (UUID PK), `studio_id` (FK `studios.id` CASCADE), `client_id` (FK `clients.id` RESTRICT), `appointment_id` (FK `appointments.id` SET NULL), `sale_id` (UUID NULL), `professional_id` (FK `users.id` RESTRICT), `service_id` (FK `piercing_services.id` RESTRICT), `jewelry_product_id` (FK `piercing_products.id` SET NULL), `body_region` (VARCHAR 40 NULL — herda automaticamente `piercing_services.body_region` quando omitido), `anatomical_site_detail` (VARCHAR 160), `sterilization_lot` (VARCHAR 80 NULL), `healing_notes` (TEXT NULL), `performed_at` (TIMESTAMPTZ), `downsize_reminder_date` (DATE NULL), `downsize_completed_at` (TIMESTAMPTZ NULL), `created_by`, `updated_by`, `created_at`, `updated_at`.
- **Índices Compostos:** `ix_piercing_procedures_studio_client`, `ix_piercing_procedures_studio_region` (`(studio_id, body_region)`), `ix_piercing_procedures_studio_downsize` (`(studio_id, downsize_completed_at, downsize_reminder_date)`).

### 3.17 `sales` (Cabeçalho de Vendas PDV)
- **Colunas:** `id` (UUID PK), `studio_id` (FK `studios.id` CASCADE), `client_id` (FK `clients.id` RESTRICT, NULLABLE), `appointment_id` (FK `appointments.id` SET NULL, NULLABLE), `professional_id` (FK `users.id` SET NULL, NULLABLE), `status` (VARCHAR 20: `COMPLETED|REFUNDED`), `competence_date` (DATE), `subtotal_amount` (`NUMERIC(12,2)`), `discount_amount` (`NUMERIC(12,2)`), `deposit_deducted_amount` (`NUMERIC(12,2)`), `total_due_amount` (`NUMERIC(12,2)`), `total_cost_snapshot` (`NUMERIC(12,2)` — CMV congelado, confidencial `OWNER`), `notes` (TEXT NULL), `created_by` (FK `users.id` SET NULL), `refunded_at` (TIMESTAMPTZ NULL), `refunded_by` (FK `users.id` SET NULL), `refund_reason` (VARCHAR 255 NULL), `created_at`, `updated_at`.
- **Constraints `CHECK` & Índices:** `subtotal_amount >= 0`, `discount_amount >= 0`, `deposit_deducted_amount >= 0`, `total_due_amount >= 0`, `total_cost_snapshot >= 0`; `ix_sales_studio_comp_status` (`(studio_id, competence_date, status)`), `ix_sales_studio_appt` (`(studio_id, appointment_id)`).

### 3.18 `sale_items` (Linhas de Itens Vendidos)
- **Colunas:** `id` (UUID PK), `studio_id` (FK `studios.id` CASCADE), `sale_id` (FK `sales.id` CASCADE), `item_kind` (VARCHAR 30: `PIERCING_SERVICE|PIERCING_PRODUCT|TATTOO_SESSION`), `service_id` (FK `piercing_services.id` SET NULL), `product_id` (FK `piercing_products.id` SET NULL), `professional_id` (FK `users.id` SET NULL), `description_snapshot` (VARCHAR 180), `quantity` (INTEGER), `unit_price` (`NUMERIC(12,2)`), `unit_cost_snapshot` (`NUMERIC(12,2)` — confidencial `OWNER`), `discount_amount` (`NUMERIC(12,2)`), `total_item_amount` (`NUMERIC(12,2)`), `commission_pct_snapshot` (`NUMERIC(5,2)`, padrão `0.00`), `commission_amount` (`NUMERIC(12,2)`, padrão `0.00`), `commission_rule_label` (VARCHAR 160 NULL — rótulo congelado da regra aplicada), `created_at`.
- **Constraints `CHECK` & Índices:** `quantity > 0`, `unit_price >= 0`, `unit_cost_snapshot >= 0`, `discount_amount >= 0`, `total_item_amount >= 0`, `ck_sale_items_kind_target_exclusive` (exclusividade mútua entre `item_kind`, `service_id` e `product_id`); `ix_sale_items_studio_sale` (`(studio_id, sale_id)`), `ix_sale_items_professional_id`.

### 3.19 `payments` (Pagamentos de Sinal e Checkout)
- **Colunas:** `id` (UUID PK), `studio_id` (FK `studios.id` CASCADE), `sale_id` (FK `sales.id` RESTRICT, NULLABLE quando `is_deposit=true`), `appointment_id` (FK `appointments.id` SET NULL, NULLABLE), `method` (VARCHAR 20: `PIX|CREDIT_CARD|DEBIT_CARD|CASH`), `is_deposit` (BOOLEAN), `gross_amount` (`NUMERIC(12,2)`), `fee_percentage_snapshot` (`NUMERIC(5,2)`), `fixed_fee_snapshot` (`NUMERIC(12,2)`), `fee_amount` (`NUMERIC(12,2)`), `net_amount` (`NUMERIC(12,2)`), `paid_at` (TIMESTAMPTZ), `created_by` (FK `users.id` SET NULL), `created_at`.
- **Constraints `CHECK` & Índices:** `gross_amount > 0`, `fee_amount >= 0`; `ix_payments_studio_sale` (`(studio_id, sale_id)`), `ix_payments_studio_appt` (`(studio_id, appointment_id)`).

### 3.20 `financial_transactions` (Livro-Caixa Imutável)
- **Colunas:** `id` (UUID PK), `studio_id` (FK `studios.id` CASCADE), `type` (VARCHAR 20: `INCOME|EXPENSE|REVERSAL`), `category` (VARCHAR 30), `cash_flow_direction` (VARCHAR 12: `INFLOW|OUTFLOW`), `payment_method` (VARCHAR 20 NULL), `description` (VARCHAR 255), `gross_amount` (`NUMERIC(12,2)`), `fee_amount` (`NUMERIC(12,2)`), `net_amount` (`NUMERIC(12,2)`), `competence_date` (DATE), `paid_at` (TIMESTAMPTZ), `reference_sale_id` (FK `sales.id` SET NULL), `reference_payment_id` (FK `payments.id` SET NULL), `reference_appointment_id` (FK `appointments.id` SET NULL), `reversed_transaction_id` (FK `financial_transactions.id` RESTRICT, `UNIQUE` — impede estorno duplicado de um mesmo lançamento), `created_by` (FK `users.id` SET NULL), `created_at`.
- **Constraints `CHECK` & Índices:** `gross_amount > 0`, `fee_amount >= 0`; `ix_fin_tx_studio_comp_type` (`(studio_id, competence_date, type, category)`).

### 3.21 `commissions` (Comissões por Item e Ajustes de Repasse)
- **Colunas:** `id` (UUID PK), `studio_id` (FK `studios.id` CASCADE), `professional_id` (FK `users.id` RESTRICT), `sale_id` (FK `sales.id` RESTRICT), `sale_item_id` (FK `sale_items.id` SET NULL), `item_kind` (VARCHAR 30), `description` (VARCHAR 200), `base_amount` (`NUMERIC(12,2)` — aceita valor negativo em ajustes compensatórios de vendas pagas estornadas), `commission_pct_snapshot` (`NUMERIC(5,2)`), `commission_amount` (`NUMERIC(12,2)`), `commission_rule_label` (VARCHAR 160 NULL — rótulo imutável da regra aplicada no fechamento), `status` (VARCHAR 20: `PENDING|PAID|REVERSED`), `paid_at` (TIMESTAMPTZ NULL), `payout_transaction_id` (FK `financial_transactions.id` SET NULL), `created_at`, `updated_at`.
- **Índices Compostos:** `ix_commissions_studio_prof_status` (`(studio_id, professional_id, status)`), `ix_commissions_studio_sale` (`(studio_id, sale_id)`).

### 3.22 `commission_rules` (Motor Flexível de Regras de Comissão)
- **Colunas:** `id` (UUID PK), `studio_id` (FK `studios.id` CASCADE), `name` (VARCHAR 120), `professional_id` (FK `users.id` CASCADE, NULLABLE — `NULL` indica regra global do estúdio), `target_type` (VARCHAR 30: `SERVICE|SERVICE_CATEGORY|PRODUCT|PRODUCT_TYPE`), `service_id` (FK `piercing_services.id` CASCADE, NULLABLE), `service_category` (VARCHAR 40 NULLABLE), `product_id` (FK `piercing_products.id` CASCADE, NULLABLE), `product_item_type` (VARCHAR 30 NULLABLE: `JEWELRY|AFTERCARE_PRODUCT`), `commission_pct` (`NUMERIC(5,2)` de `0.00` a `100.00`), `is_active` (BOOLEAN, padrão `true`), `created_by`, `updated_by`, `created_at`, `updated_at`, `deleted_at`.
- **Constraints `CHECK` & Índice Único Parcial:**
  - `ck_commission_rules_commission_pct_range`: `commission_pct >= 0 AND commission_pct <= 100`.
  - `ck_commission_rules_single_target_match`: garante que apenas a coluna alvo correspondente ao `target_type` esteja preenchida e as demais sejam `NULL`.
  - `uq_commission_rules_active_target`: índice único parcial `NULLS NOT DISTINCT` no PostgreSQL 16 sobre `(studio_id, professional_id, target_type, service_id, service_category, product_id, product_item_type) WHERE is_active = true AND deleted_at IS NULL`, impedindo regras ativas conflitantes mesmo quando `professional_id` ou alvos não aplicáveis são `NULL`.
  - Índices: `ix_commission_rules_studio_id`, `ix_commission_rules_studio_prof_active` (`(studio_id, professional_id, is_active)`).

### 3.23 `studio_invitations` (Convites Seguros de Equipe por Estúdio — Fase 6.5)
- **Colunas:** `id` (UUID PK), `studio_id` (FK `studios.id` CASCADE), `invited_name` (VARCHAR 150), `email` (VARCHAR 255), `role` (VARCHAR 20: `OWNER|RECEPTION|PROFESSIONAL`), `commission_service_pct` (`NUMERIC(5,2)`), `commission_product_pct` (`NUMERIC(5,2)`), `token_hash` (VARCHAR 64 SHA-256 `UNIQUE`), `expires_at` (TIMESTAMPTZ, TTL 7 dias), `accepted_at` (TIMESTAMPTZ NULL), `revoked_at` (TIMESTAMPTZ NULL), `created_by` (FK `users.id` SET NULL), `created_at`.
- **Constraints `CHECK` & Índices:** `commission_service_pct` e `commission_product_pct` entre `0` e `100`; `ix_studio_invitations_token_hash` (`UNIQUE`), `ix_studio_invitations_studio_id`, `ix_studio_invitations_email`, `ix_studio_invitations_studio_email`.

### 3.24 `rate_limit_hits` (Rate Limiting Multi-Worker Efêmero — Fase 6.5)
- **Colunas:** `id` (UUID PK), `bucket_key` (VARCHAR 180), `hit_at` (TIMESTAMPTZ).
- **Armazenamento & Índices:** Criada com `UNLOGGED` no PostgreSQL 16 (sem overhead de WAL para contadores efêmeros de janela deslizante); índices `ix_rate_limit_hits_bucket_hit_at` (`(bucket_key, hit_at)`) e `ix_rate_limit_hits_hit_at`.

### 3.25 `marketing_templates` (Modelos Reutilizáveis de Mensagem WhatsApp — Fase 7A)
- **Colunas:** `id` (UUID PK), `studio_id` (FK `studios.id` CASCADE), `name` (VARCHAR 120), `category` (VARCHAR 40: `PROMOTION|REACTIVATION|BIRTHDAY|ANNOUNCEMENT`), `message_body` (TEXT NOT NULL — máx. 2.000 caracteres, validado contra whitelist de variáveis), `is_active` (BOOLEAN, padrão `true`), `created_by`, `updated_by`, `created_at`, `updated_at`, `deleted_at`.
- **Constraints `CHECK` & Índices:** `ck_marketing_templates_marketing_template_body_max_len` (`length(message_body) <= 2000`), `ix_marketing_templates_studio_id`, `ix_marketing_templates_studio_category` (`(studio_id, category)`), `ix_marketing_templates_deleted_at`.

### 3.26 `marketing_campaigns` (Cabeçalho de Campanhas Segmentadas WhatsApp — Fase 7A)
- **Colunas:** `id` (UUID PK), `studio_id` (FK `studios.id` CASCADE), `name` (VARCHAR 140), `template_id` (FK `marketing_templates.id` SET NULL, NULLABLE), `channel_provider` (VARCHAR 40: `ASSISTED_LINK|META_CLOUD_API|EVOLUTION_API`), `message_template` (TEXT NOT NULL — snapshot congelado), `audience_filters` (JSONB NOT NULL DEFAULT `{}` — snapshot dos filtros aplicados), `status` (VARCHAR 30: `DRAFT|ACTIVE|COMPLETED|CANCELLED`), `started_at` (TIMESTAMPTZ NULL), `completed_at` (TIMESTAMPTZ NULL), `cancelled_at` (TIMESTAMPTZ NULL), `created_by`, `updated_by`, `created_at`, `updated_at`, `deleted_at`.
- **Constraints `CHECK` & Índices:** `ck_marketing_campaigns_marketing_campaign_msg_max_len` (`length(message_template) <= 2000`), `ix_marketing_campaigns_studio_id`, `ix_marketing_campaigns_studio_status` (`(studio_id, status)`), `ix_marketing_campaigns_deleted_at`.

### 3.27 `marketing_campaign_recipients` (Fila Congelada de Destinatários por Campanha — Fase 7A)
- **Colunas:** `id` (UUID PK), `studio_id` (FK `studios.id` CASCADE), `campaign_id` (FK `marketing_campaigns.id` CASCADE), `client_id` (FK `clients.id` RESTRICT), `client_name_snapshot` (VARCHAR 150), `phone_e164` (VARCHAR 20 — dígitos normalizados com DDI `55`), `rendered_message` (TEXT NOT NULL — mensagem interpolada e congelada na criação), `status` (VARCHAR 30: `PENDING|SENT|FAILED|SKIPPED|OPTED_OUT`), `sent_at` (TIMESTAMPTZ NULL), `sent_by_user_id` (FK `users.id` SET NULL, NULLABLE), `provider_message_id` (VARCHAR 160 NULL), `error_message` (VARCHAR 300 NULL), `created_by`, `updated_by`, `created_at`, `updated_at`.
- **Constraints & Índices Compostos:** `uq_marketing_recipients_studio_campaign_client` (`UNIQUE(studio_id, campaign_id, client_id)`), `ix_marketing_recipients_studio_campaign` (`(studio_id, campaign_id)`), `ix_marketing_recipients_studio_client` (`(studio_id, client_id)`), `ix_marketing_recipients_studio_status_sent` (`(studio_id, status, sent_at)` — suporta o cooldown anti-spam).

---

## 4. Histórico de Migrations Alembic

| Revisão | Arquivo | Escopo |
| :--- | :--- | :--- |
| `20261126_0001` | `20261126_0001_phase1_foundation.py` | Fundação multi-tenant: `studios`, `users`, `studio_memberships`, `payment_method_configs`, `refresh_tokens`, `audit_logs`. |
| `20261126_0002` | `20261126_0002_phase2_crm_and_piercing_catalog_inventory.py` | CRM `clients` (índice único parcial de WhatsApp), `piercing_services`, `piercing_products` e Kardex `inventory_movements`. |
| `20261126_0003` | `20261126_0003_phase3_appointments_anamnesis_procedures.py` | `appointments`, `anamnesis_templates` (com backfill automático), `anamnesis_records`, `anamnesis_public_links` e `piercing_procedures`. |
| `20261127_0004` | `20261127_0004_phase4_pos_sales_commissions_ledger.py` | PDV e motor financeiro: `sales`, `sale_items`, `payments`, `financial_transactions` e `commissions`. |
| `20261127_0005` | `20261127_0005_phase5_password_reset_tokens.py` | Recuperação segura de senha com uso único: `password_reset_tokens`. |
| `20261201_0006` | `20261201_0006_commission_rules_engine.py` | `service_category` em `piercing_services`, tabela `commission_rules` (`NULLS NOT DISTINCT`) e snapshots `commission_rule_label` em `sale_items` e `commissions`. |
| `20261202_0007` | `20261202_0007_phase65_appsec_remediation.py` | `users.session_version`, `ck_sale_items_kind_target_exclusive`, snapshots de menoridade em `anamnesis_records`, `studio_invitations` e tabela `UNLOGGED` `rate_limit_hits`. |
| `20261207_0008` | `20261207_0008_phase7a_whatsapp_marketing.py` | `body_region` em `piercing_services` e `piercing_procedures`, consentimento LGPD (`marketing_opt_in*`) em `clients`, tabelas `marketing_templates`, `marketing_campaigns`, `marketing_campaign_recipients` e ativação do módulo `"whatsapp_marketing"` nos estúdios existentes. |

---

## 5. Regras Críticas de Integridade Transacional e Contábil

### 5.1 Sinal de Agendamento sem Duplicidade de Caixa ou Receita
- **Dia 1 (Recebimento do Sinal):** `POST /appointments/{id}/deposit` marca `deposit_status = PAID` e cria atomicamente um `Payment(is_deposit=True, sale_id=NULL)` e uma entrada `FinancialTransaction(type=INCOME, category=APPOINTMENT_DEPOSIT)` na data do pagamento.
- **Dia 5 (Fechamento da Venda no PDV):** `POST /finance/sales` trava o agendamento com `FOR UPDATE`, altera `deposit_status` de `PAID` para `APPLIED_TO_SALE`, calcula `total_due_amount = subtotal - discount - deposit_deducted_amount` e registra em `payments` / `financial_transactions` **apenas o valor restante pago no checkout** (`SALE_PAYMENT`). Assim, o livro-caixa reflete entradas reais em cada dia sem duplicar o sinal, enquanto a DRE apura o faturamento bruto integral de competência da venda (`subtotal - discount`).

### 5.2 Concorrência no Kardex (`SELECT ... FOR UPDATE` Ordenado)
- Vincular uma joia na ficha técnica (`piercing_procedures`) registra apenas rastreabilidade sanitária (lote de esterilização) e **não** altera `stock_quantity`.
- No checkout do PDV (e no estorno), os `product_id`s envolvidos são **ordenados deterministicamente** (`sorted(..., key=str)`) antes de executar `SELECT ... FOR UPDATE`, eliminando *race conditions* de estoque negativo e prevenindo *deadlocks* entre caixas simultâneos.

### 5.3 Motor de Precedência de Comissões, Snapshots Congelados e Clawback
- **Hierarquia Determinística de 5 Níveis (`resolve_commission_rule`):** Para cada item com profissional vinculado, o sistema avalia da regra mais específica para a geral: (1) Profissional + Item específico -> (2) Profissional + Categoria/Tipo -> (3) Estúdio Global + Item específico -> (4) Estúdio Global + Categoria/Tipo -> (5) Fallback em `studio_memberships`.
- **Comissão `0.00%` (100% Estúdio):** Registra `commission_pct_snapshot = 0.00`, `commission_amount = 0.00` e `commission_rule_label` em `sale_items`, sem inserir linhas `PENDING` zeradas em `commissions` (mantendo a fila de repasses limpa).
- **Imutabilidade Histórica:** Toda venda congela `unit_cost_snapshot`, `total_cost_snapshot`, `fee_percentage_snapshot`, `commission_pct_snapshot` e `commission_rule_label`. Editar ou excluir uma regra em `commission_rules` jamais altera vendas ou repasses anteriores.
- Ao estornar uma venda (`POST /finance/sales/{id}/refund`):
  - Comissões ainda `PENDING` transitam diretamente para `REVERSED`.
  - Comissões já liquidadas (`PAID`) **permanecem `PAID`** (preservando a conciliação do repasse histórico) e o sistema insere automaticamente uma nova linha `PENDING` com **`commission_amount` negativo** para dedução transparente no próximo repasse do profissional.
- **Compensação Obrigatória no Repasse (`payout_professional_commissions`):** Todas as comissões `PENDING` do profissional são travadas com `SELECT ... FOR UPDATE`, e o pagamento do lote exige obrigatoriamente a inclusão de todos os ajustes compensatórios negativos pendentes (`NEGATIVE_COMMISSIONS_MUST_BE_INCLUDED`), impedindo *cherry-picking* apenas de saldos positivos.
- **Rateio Exato de Taxas e Proteção de Estornos Manuais:** Quando `commission_deducts_payment_fee = true`, o rateio de taxas sobre `sale_items` ajusta o centavo residual no último item positivo. Lançamentos automáticos (`SALE_PAYMENT`, `APPOINTMENT_DEPOSIT`, `COMMISSION_PAYOUT`) são bloqueados contra estorno manual direto no livro-caixa (`USE_DEDICATED_REFUND_ENDPOINT` / `CANNOT_REVERSE_SYSTEM_TRANSACTION`), e agendamentos com sinal `PAID` ou concluídos são protegidos contra `DELETE` antes do estorno formal.
- **Serialização de Concorrência na Agenda:** No PostgreSQL, `create_appointment` e `update_appointment` adquirem `pg_advisory_xact_lock` derivado do hash de `(studio_id, professional_id)` antes de checar sobreposição de horários, impedindo *double-booking* em requisições simultâneas.

### 5.4 Governança LGPD/ECA e Consistência Transacional em Campanhas WhatsApp
- **Bloqueio Incondicional de Menores (< 18) e Opt-in Estrito:** O motor `_evaluate_audience` calcula a idade civil na data local do fuso IANA do estúdio e exclui qualquer menor de 18 anos (mesmo que `marketing_opt_in = true` seja forçado no banco), além de exigir `marketing_opt_in = true` e aplicar cooldown anti-spam sobre `marketing_campaign_recipients.sent_at`.
- **Cascata Atômica de Opt-out em 1 Clique (`apply_client_marketing_opt_out_in_tx`):** Ao registrar opt-out no CRM ou na fila de qualquer campanha, a transação zera `clients.marketing_opt_in`, grava `marketing_opt_out_at`, atualiza todos os itens `PENDING` desse cliente em campanhas `ACTIVE` do estúdio para `OPTED_OUT`, auto-conclui campanhas que ficarem sem pendentes e escritura `MARKETING_OPT_OUT` em `audit_logs`.
- **Contadores SQL e Lock de Fila (`FOR UPDATE`):** Todos os contadores (`total_recipients`, `pending_count`, `sent_count`, `failed_count`, `skipped_count`, `opted_out_count`) são apurados via `SELECT campaign_id, status, COUNT(id) ... GROUP BY campaign_id, status`, e toda transição de destinatário trava campanha e destinatário com `SELECT ... FOR UPDATE`.
