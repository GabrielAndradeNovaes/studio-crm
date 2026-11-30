#!/usr/bin/env bash
set -Eeuo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT_DIR"

echo "[smoke] 1/3 Validando sintaxe do docker-compose.prod.yml..."
docker compose -f docker-compose.prod.yml --env-file .env.prod.example config -q

echo "[smoke] 2/3 Validando sintaxe do infra/caddy/Caddyfile..."
docker run --rm \
  -v "${ROOT_DIR}/infra/caddy/Caddyfile:/etc/caddy/Caddyfile:ro" \
  caddy:2.8-alpine \
  caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile

echo "[smoke] 3/3 Validando build multi-stage dos Dockerfiles de produção..."
docker compose -f docker-compose.prod.yml --env-file .env.prod.example build

echo "[smoke] Todos os artefatos de produção validados com sucesso!"
