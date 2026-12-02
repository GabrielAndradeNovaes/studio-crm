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

# Leitura segura de chaves KEY=VALUE sem usar `source`/`eval` (previne execução de comandos e preserva `$` literais)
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

BACKUP_DIR="$(read_env_var "BACKUP_DIR" "./backups")"
RETENTION_DAYS="$(read_env_var "BACKUP_RETENTION_DAYS" "14")"
DB_USER="$(read_env_var "POSTGRES_USER" "")"
DB_NAME="$(read_env_var "POSTGRES_DB" "crm_saas")"
BACKUP_REMOTE_TARGET="$(read_env_var "BACKUP_REMOTE_TARGET" "")"

if [[ -z "$DB_USER" ]]; then
  echo "[backup] Erro: POSTGRES_USER ausente no '$ENV_FILE'." >&2
  exit 1
fi

if ! [[ "$RETENTION_DAYS" =~ ^[0-9]+$ ]]; then
  echo "[backup] Erro: BACKUP_RETENTION_DAYS deve ser um inteiro positivo." >&2
  exit 1
fi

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

if [[ -n "$BACKUP_REMOTE_TARGET" ]]; then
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
