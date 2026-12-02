# Runbook Operacional de Deploy em Produção — Studio Flow SaaS

Guia objetivo do zero até o ar para implantação comercial segura do **Studio Flow SaaS** em uma **VPS Linux Ubuntu 22.04 LTS ou 24.04 LTS** (ex.: Hetzner, DigitalOcean, Linode, AWS Lightsail, Vultr; mínimo recomendado: 2 vCPUs, 2–4 GB RAM, 40 GB SSD NVMe).

---

## Visão Rápida da Topologia de Produção

```mermaid
flowchart LR
    Users["Navegador Desktop / Mobile"] -->|HTTPS 443 / HTTP 80| UFW["Firewall UFW\n(22, 80, 443)"]
    UFW --> Caddy["Caddy 2 Edge\n(Let's Encrypt TLS + SPA + CSP)"]

    subgraph EdgeNet["Rede Bridge: crm_edge_net (172.28.0.0/24)"]
        Caddy -->|/api/* e /health*| Backend["FastAPI + Gunicorn\n(appuser não-root • sem porta no host)"]
    end

    subgraph DbNet["Rede Isolada: crm_db_net (internal: true)"]
        Backend -->|TCP 5432 interno| Postgres[("PostgreSQL 16\nVolume postgres_prod_data")]
    end

    Backend -->|STARTTLS 587| SMTP["SMTP Transacional\n(Resend / Brevo / SES)"]
    Postgres -.->|Cron 03:00 BRT| Backup["backup_postgres.sh\nLocal + Cloudflare R2 (rclone)"]
```

---

## 1. Provisionamento Inicial da VPS (Docker + Firewall UFW)

Conecte via SSH na VPS recém-criada e execute:

```bash
# 1. Atualize pacotes básicos e fuso horário do servidor (facilita agendamento do cron)
sudo apt-get update && sudo apt-get upgrade -y
sudo apt-get install -y ca-certificates curl gnupg git ufw rclone
sudo timedatectl set-timezone America/Sao_Paulo

# 2. Instale o Docker Engine oficial + Docker Compose Plugin
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker "$USER"

# 3. Configure o Firewall UFW liberando APENAS SSH (22), HTTP (80) e HTTPS (443 TCP/UDP)
sudo ufw default deny incoming
sudo ufw default allow outgoing
sudo ufw allow OpenSSH
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
sudo ufw allow 443/udp
sudo ufw --force enable
sudo ufw status verbose
```

> **Importante:** As portas `5432` (PostgreSQL) e `8000` (FastAPI) **não** são publicadas no `docker-compose.prod.yml`, evitando qualquer exposição direta mesmo que o Docker manipule regras `iptables`. Encerre e reconecte sua sessão SSH para aplicar o grupo `docker`.

---

## 2. Configuração de DNS

No painel DNS do seu domínio (ex.: Cloudflare, Registro.br, Route53):

1. Crie um registro do tipo **`A`**:
   - **Nome / Host:** `app` (resultando em `app.seudominio.com.br`)
   - **Valor / Destino:** `<IP_PUBLICO_IPV4_DA_VPS>`
   - **TTL:** `Auto` ou `300` segundos.
2. *(Caso use Cloudflare)*: mantenha a nuvem como **DNS Only (cinza)** para que o **Caddy 2** emita e renove automaticamente o certificado TLS Let's Encrypt diretamente na VPS (incluindo suporte nativo a HTTP/3).
3. Teste a propagação antes de subir o Caddy:
   ```bash
   dig +short app.seudominio.com.br
   ```

---

## 3. Clone do Repositório e Preenchimento Seguro do `.env.prod`

```bash
sudo mkdir -p /opt/studio-crm
sudo chown "$USER:$USER" /opt/studio-crm
git clone https://github.com/GabrielAndradeNovaes/studio-crm.git /opt/studio-crm
cd /opt/studio-crm

cp .env.prod.example .env.prod
chmod 600 .env.prod
```

Gere segredos criptográficos exclusivos para o seu ambiente:

```bash
# Senha do PostgreSQL (48 caracteres hex)
openssl rand -hex 24

# Chave secreta de assinatura JWT (64 caracteres hex)
openssl rand -hex 32
```

Edite `/opt/studio-crm/.env.prod` (`nano .env.prod`) conferindo os blocos críticos:

1. **Domínio e Origem:**
   ```ini
   APP_DOMAIN=app.seudominio.com.br
   FRONTEND_BASE_URL=https://app.seudominio.com.br
   CORS_ORIGINS=https://app.seudominio.com.br
   COOKIE_SECURE=true
   TRUSTED_PROXY_IPS=172.28.0.0/24
   ```
2. **Provedor SMTP Real (para e-mails de redefinição de senha):**
   - **Resend (Recomendado — simples e alta entregabilidade):**
     - Cadastre e verifique o domínio `seudominio.com.br` (DKIM/SPF) no Resend.
     - Configure: `MAIL_PROVIDER=smtp`, `SMTP_HOST=smtp.resend.com`, `SMTP_PORT=587`, `SMTP_USER=resend`, `SMTP_PASSWORD=re_...`, `SMTP_FROM=nao-responda@seudominio.com.br`, `SMTP_USE_TLS=true`.
   - **Brevo / Amazon SES:** basta apontar `SMTP_HOST` (`smtp-relay.brevo.com` ou `email-smtp.sa-east-1.amazonaws.com`), `SMTP_PORT=587` e as credenciais SMTP correspondentes.
3. **Primeiro `SuperAdmin` e Governança Comercial:**
   - Em produção (`.env.prod.example`), `ALLOW_PUBLIC_ONBOARDING=false`, `AUTO_SEED_SUPERADMIN=false` e `RATE_LIMIT_BACKEND=postgres` vêm ativados por padrão (Swagger `/docs` e `/openapi.json` também ficam desabilitados automaticamente em `APP_ENV=production`).
   - Após subir os containers na seção 4, crie o `SuperAdmin` inicial de forma explícita via CLI (o comando recusa promover contas comuns existentes para evitar escalação acidental):
     ```bash
     docker compose -f docker-compose.prod.yml --env-file .env.prod exec backend \
       python -m app.cli seed-superadmin --email admin@seudominio.com.br --password "SuaSenhaSuperForte2026!"
     ```

---

## 4. Subida Inicial e Validação Operacional

```bash
cd /opt/studio-crm
chmod +x infra/scripts/*.sh

# Valida configuração do Compose
docker compose -f docker-compose.prod.yml --env-file .env.prod config -q

# Compila imagens hardened e inicia toda a stack em background
docker compose -f docker-compose.prod.yml --env-file .env.prod up --build -d
```

Verifique que todos os containers estão `healthy` e que o HTTPS + banco responderam `200 OK`:

```bash
docker compose -f docker-compose.prod.yml --env-file .env.prod ps
curl -fsS https://app.seudominio.com.br/health/live
curl -fsS https://app.seudominio.com.br/health/ready
```

Resposta esperada de `/health/ready`:
```json
{"status":"ready","database":"ok"}
```

---

## 5. Backup Diário (`cron`), Cópia Off-Site (Cloudflare R2) e Teste de Restore

### 5.1 Configurar Backup Off-Site no Cloudflare R2 (10 GB grátis/mês, zero egress)
1. No painel da Cloudflare -> **R2 Object Storage**, crie um bucket privado (ex.: `studio-crm-backups`) e gere um **R2 API Token** com permissão *Object Read & Write*.
2. Na VPS, configure o `rclone`:
   ```bash
   rclone config
   # n (New remote) -> name: r2 -> Storage: s3 -> Provider: Cloudflare
   # Informe Access Key ID, Secret Access Key e Endpoint S3 da sua conta R2.
   ```
3. Defina no `.env.prod`:
   ```ini
   BACKUP_DIR=/opt/studio-crm/backups
   BACKUP_RETENTION_DAYS=14
   BACKUP_REMOTE_TARGET=r2:studio-crm-backups/postgres
   ```
4. Execute um teste imediato de backup manual:
   ```bash
   /opt/studio-crm/infra/scripts/backup_postgres.sh
   ```

### 5.2 Agendar Execução Diária às 03:00 BRT via `cron`
Abra `crontab -e` e adicione:

```cron
0 3 * * * cd /opt/studio-crm && /opt/studio-crm/infra/scripts/backup_postgres.sh >> /var/log/studio_crm_backup.log 2>&1
```

### 5.3 Rotina Recomendada: Teste Mensal de Restore
Uma vez por mês, valide a recuperabilidade real dos seus backups (idealmente em uma VPS temporária de homologação):

```bash
# Lista backups disponíveis
ls -lh /opt/studio-crm/backups/

# Restaura validando integridade, parando conexões concorrentes e checando contagens
/opt/studio-crm/infra/scripts/restore_postgres.sh /opt/studio-crm/backups/studio_crm_YYYYMMDD_HHMMSS.dump
```

---

## 6. Atualização Contínua (`deploy.sh`) e Procedimento de Rollback

### 6.1 Atualização Padrão sem Perda de Dados
Sempre que novos commits forem aprovados pelo GitHub Actions na branch `main`:

```bash
cd /opt/studio-crm
./infra/scripts/deploy.sh
```

O script `deploy.sh` executa automaticamente:
1. **Backup preventivo** do PostgreSQL antes de qualquer mudança;
2. `git pull --ff-only`;
3. Build multi-stage das imagens `Dockerfile.prod`;
4. `docker compose up -d --remove-orphans` (aplicando migrations com *advisory lock* no PostgreSQL e preservando todos os volumes);
5. Verificação automática de `GET /health/ready` (`200 OK`).

### 6.2 Rollback em Caso de Emergência

1. **Rollback apenas de Aplicação (sem migration destrutiva):**
   ```bash
   cd /opt/studio-crm
   git log -n 5 --oneline
   git checkout <COMMIT_ANTERIOR_ESTAVEL>
   RUN_MIGRATIONS_ON_STARTUP=false docker compose -f docker-compose.prod.yml --env-file .env.prod up --build -d
   ```
2. **Rollback Completo (Código + Banco de Dados usando o backup pré-deploy):**
   ```bash
   cd /opt/studio-crm
   git checkout <COMMIT_ANTERIOR_ESTAVEL>
   ./infra/scripts/restore_postgres.sh ./backups/studio_crm_<TIMESTAMP_PRE_DEPLOY>.dump
   docker compose -f docker-compose.prod.yml --env-file .env.prod up --build -d
   ```
