# Diretrizes para Agentes de IA (Workspace Root)

Siga rigorosamente todas as regras permanentes definidas para este monorepo:

# Regras Permanentes do Projeto (SaaS CRM Piercing & Tatuagem)

Estas regras são obrigatórias e permanentes para **todas** as tarefas, fases e correções executadas neste workspace.

## Regra 1 — Commit e Push Automáticos após Alterações

1. **Fluxo Git Obrigatório ao Finalizar Alterações:**
   - Ao concluir qualquer conjunto de alterações, feature, correção ou fase, execute automaticamente:
     1. `git status` (inspeção de arquivos modificados/novos)
     2. `git add` (apenas arquivos rastreáveis e seguros do escopo)
     3. `git commit` seguindo o padrão **Conventional Commits** (ex.: `feat(phase2): ...`, `fix(inventory): ...`, `chore(rules): ...`)
     4. `git push` para a branch atual.
2. **Trava de Segurança (Anti-Leak):**
   - **Jamais** faça commit ou push de arquivos sensíveis ou artefatos locais (`.env`, `.env.*` exceto `.env.example`, chaves privadas, certificados, bancos SQLite locais, `.venv/`, `node_modules/`, `frontend/dist/`).
   - Sempre valide que o `.gitignore` está protegendo esses caminhos **antes** de executar `git add`.
3. **Trava de Qualidade (Testes + Build Verdes):**
   - Execute `git commit` e `git push` **somente após** toda a suíte automatizada do backend (`pytest`) e o build de produção/tipagem do frontend (`npm run build`) passarem com zero erros.
4. **Tratamento de Repositório sem Remote ou Falha de Autenticação:**
   - Caso o repositório ainda não possua `remote origin` configurado ou o `git push` falhe por credenciais/rede, conclua obrigatoriamente o `git commit` local e informe ao usuário o hash do commit gerado e o comando exato pendente para vincular/enviar ao repositório remoto (`git remote add origin <URL_DO_REPOSITORIO> && git push -u origin <BRANCH>`).

## Regra 2 — Documentação Obrigatória e Sincronizada (Documentação Viva)

1. **Artefatos Obrigatórios de Documentação:**
   - Todo o sistema deve manter documentação técnica atualizada, clara e fiel ao código real nos seguintes arquivos:
     1. **`README.md` (Raiz):** Visão geral do produto, stack, pré-requisitos, variáveis de ambiente, comandos de execução (Docker e local), testes, migrations e índice com links para a pasta `docs/`.
     2. **`docs/ARCHITECTURE.md`:** Arquitetura completa do sistema — separação Core vs. Módulos (`piercing` e futuro `tattoo`), árvore de diretórios comentada (backend e frontend), fluxo de autenticação (JWT em memória + Refresh Cookie rotativo + `family_id`), isolamento multi-tenant (`TenantContext` + `with_loader_criteria` + `BaseTenantRepository`), matriz RBAC (`OWNER`, `RECEPTION`, `PROFESSIONAL`, `SUPERADMIN`), governança comercial (`subscription_status`), conformidade LGPD, decisões de segurança e mapa consolidado das rotas da API (`/api/v1`).
     3. **`docs/DATABASE.md`:** Documentação completa do banco de dados PostgreSQL — diagrama entidade-relacionamento em **Mermaid (`erDiagram`)**, descrição detalhada de cada tabela (colunas, tipos, chaves primárias/estrangeiras, índices compostos por `studio_id`, índices únicos parciais, constraints `CHECK`), mapa de tabelas mutáveis com soft delete vs. tabelas imutáveis/append-only, histórico de migrations Alembic e explicação das regras críticas de integridade (sinal sem duplicidade, Kardex com `FOR UPDATE`, snapshots de custo/comissão).
     4. **`docs/METRICS.md`:** Relatório consolidado de métricas de código (LOC, SLOC, AST de classes/funções/componentes/endpoints, complexidade ciclomática `radon` e cobertura de testes `pytest-cov` por domínio), regenerado via `python infra/scripts/collect_metrics.py --run-coverage --write-doc` ao concluir novas fases ou entregas relevantes de funcionalidade.
     5. **`CHANGELOG.md` (Raiz):** Histórico cronológico no padrão *Keep a Changelog* documentando cada fase, funcionalidade adicionada, alteração de schema/API, correção de bug e melhoria de segurança.
2. **Gatilho Obrigatório antes da Regra 1:**
   - Sempre que qualquer alteração futura modificar arquitetura, estrutura de pastas, rotas, regras de negócio, modelos ORM ou migrations Alembic, atualize obrigatoriamente os documentos impactados (`docs/ARCHITECTURE.md`, `docs/DATABASE.md`, `README.md`), regenere `docs/METRICS.md` ao concluir fases ou funcionalidades relevantes e registre a mudança no `CHANGELOG.md` **antes** de executar o commit e push automáticos da Regra 1.

## Diretrizes Arquiteturais Inegociáveis

- **Isolamento Multi-Tenant Estrito:** Toda entidade operacional pertence a um `studio_id` e toda leitura, escrita, atualização e exclusão deve passar por `BaseTenantRepository` / `TenantContext` retornando `404` para acessos cruzados (prevenção total contra IDOR).
- **Integridade Contábil e Estoque:** Valores monetários sempre em `NUMERIC(12, 2)` / `Decimal`. Proibida exclusão física de clientes, vendas, movimentações de estoque (`inventory_movements`) ou lançamentos financeiros (`financial_transactions`) — utilize exclusivamente *soft delete* (`deleted_at`) ou lançamentos imutáveis de estorno/Kardex.
- **Proteção de Margem por RBAC:** Campos de custo (`cost_price`, `unit_cost_snapshot`) e lucro líquido são estritamente restritos ao papel `OWNER`, devendo ser omitidos nos DTOs de resposta para `RECEPTION` e `PROFESSIONAL`.
