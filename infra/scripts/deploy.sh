#!/usr/bin/env bash
set -Eeuo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT_DIR"

ENV_FILE="${ENV_FILE:-.env.prod}"
COMPOSE_FILE="${COMPOSE_FILE:-docker-compose.prod.yml}"

if [[ ! -f "$ENV_FILE" ]]; then
  echo "[deploy] Erro: '$ENV_FILE' não encontrado. Crie a partir de '.env.prod.example' antes do deploy." >&2
  exit 1
fi

# Leitura segura de chaves KEY=VALUE sem `source`/`eval` (remove aspas externas antes de validar vazio)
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

for required_key in APP_DOMAIN POSTGRES_USER POSTGRES_PASSWORD JWT_SECRET_KEY CORS_ORIGINS FRONTEND_BASE_URL; do
  if [[ -z "$(read_env_var "$required_key")" ]]; then
    echo "[deploy] Erro: variável obrigatória '${required_key}' não definida em '$ENV_FILE'." >&2
    exit 1
  fi
done

chmod +x infra/scripts/*.sh

if docker compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE" ps --status running --services 2>/dev/null | grep -qx "db"; then
  echo "[deploy] 1/5 Gerando backup preventivo antes da atualização..."
  ENV_FILE="$ENV_FILE" COMPOSE_FILE="$COMPOSE_FILE" ./infra/scripts/backup_postgres.sh
else
  echo "[deploy] 1/5 Banco ainda não iniciado (primeiro deploy) — backup preventivo dispensado."
fi

echo "[deploy] 2/5 Atualizando código do repositório (git pull --ff-only)..."
git pull --ff-only

echo "[deploy] 3/5 Compilando imagens de produção..."
docker compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE" build --pull

echo "[deploy] 4/5 Subindo serviços de produção (preservando volumes de dados)..."
docker compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE" up -d --remove-orphans

echo "[deploy] 5/5 Aguardando healthcheck /health/ready da API..."
READY_OK=0
for attempt in $(seq 1 30); do
  if docker compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE" exec -T backend \
    python -c "import sys, urllib.request; r = urllib.request.urlopen('http://127.0.0.1:8000/health/ready', timeout=4); sys.exit(0 if r.status == 200 else 1)" >/dev/null 2>&1; then
    READY_OK=1
    echo "[deploy] /health/ready respondeu 200 OK na tentativa ${attempt}."
    break
  fi
  sleep 2
done

if [[ "$READY_OK" -ne 1 ]]; then
  echo "[deploy] ERRO: /health/ready não estabilizou em 60 segundos. Verifique 'docker compose -f $COMPOSE_FILE logs backend'." >&2
  exit 1
fi

docker image prune -f >/dev/null 2>&1 || true

echo "[deploy] Deploy concluído com sucesso! Status atual:"
docker compose -f "$COMPOSE_FILE" --env-file "$ENV_FILE" ps
