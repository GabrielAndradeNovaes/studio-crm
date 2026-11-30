#!/usr/bin/env bash
set -Eeuo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT_DIR"

usage() {
  echo "Uso: $0 <caminho_do_arquivo.dump> [--yes]" >&2
  exit 1
}

if [[ $# -lt 1 ]]; then
  usage
fi

DUMP_PATH="$1"
AUTO_CONFIRM="${2:-}"

if [[ ! -f "$DUMP_PATH" || ! -s "$DUMP_PATH" ]]; then
  echo "[restore] Erro: arquivo '$DUMP_PATH' não existe ou está vazio." >&2
  exit 1
fi

ENV_FILE="${ENV_FILE:-.env.prod}"
COMPOSE_FILE="${COMPOSE_FILE:-docker-compose.prod.yml}"

if [[ ! -f "$ENV_FILE" ]]; then
  echo "[restore] Erro: arquivo de ambiente '$ENV_FILE' não encontrado." >&2
  exit 1
fi

set -a
# shellcheck disable=SC1090
source "$ENV_FILE"
set +a

DB_USER="${POSTGRES_USER:?POSTGRES_USER ausente no $ENV_FILE}"
DB_NAME="${POSTGRES_DB:-crm_saas}"

echo "[restore] Verificando integridade prévia do arquivo '$DUMP_PATH'..."
docker compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE" exec -T db \
  pg_restore --list < "$DUMP_PATH" > /dev/null

if [[ "$AUTO_CONFIRM" != "--yes" ]]; then
  echo "========================================================================"
  echo "ATENÇÃO: Esta operação irá SOBRESCREVER o banco '${DB_NAME}'"
  echo "usando o backup: ${DUMP_PATH}"
  echo "========================================================================"
  read -r -p "Digite exatamente RESTAURAR para prosseguir: " CONFIRM_INPUT
  if [[ "$CONFIRM_INPUT" != "RESTAURAR" ]]; then
    echo "[restore] Operação cancelada pelo operador."
    exit 1
  fi
fi

echo "[restore] Pausando container 'backend' para liberar conexões ativas..."
docker compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE" stop backend

echo "[restore] Executando pg_restore --clean --if-exists..."
docker compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE" exec -T db \
  pg_restore -U "$DB_USER" -d "$DB_NAME" \
  --clean --if-exists --no-owner --no-acl --single-transaction < "$DUMP_PATH"

echo "[restore] Reiniciando container 'backend'..."
docker compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE" up -d backend

echo "[restore] Checando revisão Alembic e contagem pós-restauração..."
docker compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE" exec -T backend alembic current
docker compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE" exec -T db \
  psql -U "$DB_USER" -d "$DB_NAME" -c \
  "SELECT
     (SELECT count(*) FROM studios) AS studios,
     (SELECT count(*) FROM users) AS users,
     (SELECT count(*) FROM clients) AS clients,
     (SELECT count(*) FROM sales) AS sales,
     (SELECT count(*) FROM financial_transactions) AS ledger_entries;"

echo "[restore] Restauração concluída e verificada com sucesso."
