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

# Leitura segura de chaves KEY=VALUE sem usar `source`/`eval`
read_env_var() {
  local var_name="$1"
  local default_val="${2:-}"
  local raw_line
  raw_line="$(grep -E "^[[:space:]]*${var_name}=" "$ENV_FILE" | tail -n 1 || true)"
  if [[ -z "$raw_line" ]]; then
    printf '%s' "$default_val"
    return 0
  fi
  local val="${raw_line#*=}"
  val="${val%$'\r'}"
  if [[ "$val" =~ ^\"(.*)\"$ ]]; then
    val="${BASH_REMATCH[1]}"
  elif [[ "$val" =~ ^\'(.*)\'$ ]]; then
    val="${BASH_REMATCH[1]}"
  fi
  if [[ -z "$val" ]]; then
    printf '%s' "$default_val"
  else
    printf '%s' "$val"
  fi
}

DB_USER="$(read_env_var "POSTGRES_USER" "")"
DB_NAME="$(read_env_var "POSTGRES_DB" "crm_saas")"

if [[ -z "$DB_USER" ]]; then
  echo "[restore] Erro: POSTGRES_USER ausente no '$ENV_FILE'." >&2
  exit 1
fi

echo "[restore] Verificando integridade prévia do arquivo '$DUMP_PATH'..."
docker compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE" exec -T db \
  pg_restore --list < "$DUMP_PATH" > /dev/null

if [[ "$AUTO_CONFIRM" != "--yes" ]]; then
  echo "========================================================================"
  echo "ATENÇÃO: Esta operação irá RECRIAR o schema 'public' do banco '${DB_NAME}'"
  echo "e restaurar integralmente o backup: ${DUMP_PATH}"
  echo "========================================================================"
  read -r -p "Digite exatamente RESTAURAR para prosseguir: " CONFIRM_INPUT
  if [[ "$CONFIRM_INPUT" != "RESTAURAR" ]]; then
    echo "[restore] Operação cancelada pelo operador."
    exit 1
  fi
fi

echo "[restore] Pausando container 'backend' para liberar conexões ativas..."
docker compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE" stop backend

echo "[restore] Recriando schema 'public' limpo (elimina tabelas posteriores ao ponto do backup)..."
docker compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE" exec -T db \
  psql -U "$DB_USER" -d "$DB_NAME" -v ON_ERROR_STOP=1 \
  -c "DROP SCHEMA public CASCADE; CREATE SCHEMA public;"

echo "[restore] Executando pg_restore em transação única..."
docker compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE" exec -T db \
  pg_restore -U "$DB_USER" -d "$DB_NAME" \
  --no-owner --no-acl --single-transaction < "$DUMP_PATH"

echo "[restore] Reiniciando container 'backend'..."
docker compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE" up -d backend

echo "[restore] Aguardando healthcheck /health/ready da API após restauração..."
READY_OK=0
for attempt in $(seq 1 30); do
  if docker compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE" exec -T backend \
    python -c "import sys, urllib.request; r = urllib.request.urlopen('http://127.0.0.1:8000/health/ready', timeout=4); sys.exit(0 if r.status == 200 else 1)" >/dev/null 2>&1; then
    READY_OK=1
    echo "[restore] /health/ready respondeu 200 OK na tentativa ${attempt}."
    break
  fi
  sleep 2
done

if [[ "$READY_OK" -ne 1 ]]; then
  echo "[restore] ERRO: /health/ready não estabilizou em 60 segundos após restauração. Verifique 'docker compose -f $COMPOSE_FILE logs backend'." >&2
  exit 1
fi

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
