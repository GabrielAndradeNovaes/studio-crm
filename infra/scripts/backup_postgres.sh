#!/usr/bin/env bash
set -Eeuo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT_DIR"

ENV_FILE="${ENV_FILE:-.env.prod}"
COMPOSE_FILE="${COMPOSE_FILE:-docker-compose.prod.yml}"

if [[ ! -f "$ENV_FILE" ]]; then
  echo "[backup] Erro: arquivo de ambiente '$ENV_FILE' não encontrado." >&2
  exit 1
fi

set -a
# shellcheck disable=SC1090
source "$ENV_FILE"
set +a

BACKUP_DIR="${BACKUP_DIR:-./backups}"
RETENTION_DAYS="${BACKUP_RETENTION_DAYS:-14}"
DB_USER="${POSTGRES_USER:?POSTGRES_USER ausente no $ENV_FILE}"
DB_NAME="${POSTGRES_DB:-crm_saas}"

mkdir -p "$BACKUP_DIR"
chmod 700 "$BACKUP_DIR"

TIMESTAMP="$(date -u +%Y%m%d_%H%M%S)"
DUMP_FILENAME="studio_crm_${TIMESTAMP}.dump"
DUMP_PATH="${BACKUP_DIR%/}/${DUMP_FILENAME}"

echo "[backup] Iniciando pg_dump (-Fc) do banco '${DB_NAME}'..."
docker compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE" exec -T db \
  pg_dump -U "$DB_USER" -d "$DB_NAME" -Fc --no-owner --no-acl > "$DUMP_PATH"

chmod 600 "$DUMP_PATH"

if [[ ! -s "$DUMP_PATH" ]]; then
  echo "[backup] Erro crítico: arquivo '$DUMP_PATH' gerado está vazio!" >&2
  rm -f "$DUMP_PATH"
  exit 1
fi

echo "[backup] Validando sumário binário do dump via pg_restore --list..."
docker compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE" exec -T db \
  pg_restore --list < "$DUMP_PATH" > /dev/null

FILE_SIZE_BYTES="$(wc -c < "$DUMP_PATH" | tr -d ' ')"
echo "[backup] Dump íntegro salvo em: ${DUMP_PATH} (${FILE_SIZE_BYTES} bytes)"

echo "[backup] Removendo backups locais com mais de ${RETENTION_DAYS} dias..."
find "$BACKUP_DIR" -maxdepth 1 -type f -name "studio_crm_*.dump" -mtime "+${RETENTION_DAYS}" -print -delete

if [[ -n "${BACKUP_REMOTE_TARGET:-}" ]]; then
  if command -v rclone >/dev/null 2>&1; then
    echo "[backup] Enviando cópia off-site via rclone para '${BACKUP_REMOTE_TARGET}'..."
    rclone copy "$DUMP_PATH" "$BACKUP_REMOTE_TARGET"
    echo "[backup] Upload off-site concluído com sucesso."
  else
    echo "[backup] Aviso: BACKUP_REMOTE_TARGET definido, mas binário 'rclone' não está instalado na VPS." >&2
    exit 1
  fi
fi

echo "[backup] Processo finalizado com sucesso."
