#!/usr/bin/env bash
# One-time setup of an Oracle Cloud Always Free Ubuntu 24.04 (Arm) server for AfterCare (ADR-0067).
#
#   sudo bash setup_server.sh aftercare-demo.duckdns.org
#
# Safe to run again: each step checks before it changes anything. It never writes a secret. You
# fill in /etc/aftercare/aftercare.env afterwards; the two AfterCare services start only once the
# Google and Anthropic values are there. Synthetic data only, also on the server.
set -euo pipefail

DOMAIN="${1:?usage: sudo bash setup_server.sh <domain, for example aftercare-demo.duckdns.org>}"
REPO_URL="${REPO_URL:-https://github.com/NikhilChoudhari9916/aftercare.git}"
BRANCH="${BRANCH:-main}"
ROOT=/srv/aftercare
APP="$ROOT/app"
ENV_FILE=/etc/aftercare/aftercare.env
EMBEDDING_MODEL=sentence-transformers/all-MiniLM-L6-v2

if [[ $EUID -ne 0 ]]; then
  echo "Please run with sudo." >&2
  exit 1
fi
if [[ ! "$DOMAIN" =~ ^[a-z0-9.-]+$ ]]; then
  echo "The domain may only hold lowercase letters, digits, dots and dashes." >&2
  exit 1
fi
# From / : the caller's folder (for example /root) may be unreadable for the app user.
as_app() { (cd / && sudo -u aftercare -H "$@"); }

echo "== 1. System updates and packages"
export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get -y upgrade
apt-get -y install python3.12-venv python3-dev build-essential git sqlite3 curl gnupg \
  unattended-upgrades netfilter-persistent iptables-persistent \
  debian-keyring debian-archive-keyring apt-transport-https
# Security updates install themselves.
dpkg-reconfigure -f noninteractive unattended-upgrades

echo "== 2. Caddy, from its official apt repository (caddyserver.com/docs/install)"
if ! command -v caddy >/dev/null; then
  curl -1sLf https://dl.cloudsmith.io/public/caddy/stable/gpg.key \
    | gpg --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
  curl -1sLf https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt \
    > /etc/apt/sources.list.d/caddy-stable.list
  chmod o+r /usr/share/keyrings/caddy-stable-archive-keyring.gpg /etc/apt/sources.list.d/caddy-stable.list
  apt-get update
  apt-get -y install caddy
fi

echo "== 3. A service user and the folders (data lives outside the code folder)"
id aftercare >/dev/null 2>&1 || useradd --system --create-home --home-dir "$ROOT/home" \
  --shell /usr/sbin/nologin aftercare
mkdir -p "$ROOT"/data/{storage,outbox,nicegui} "$ROOT"/cache "$ROOT"/backups
chown -R aftercare:aftercare "$ROOT"
chmod 750 "$ROOT/data" "$ROOT/backups"

echo "== 4. The code and its Python environment"
if [[ ! -d "$APP/.git" ]]; then
  as_app git clone --branch "$BRANCH" "$REPO_URL" "$APP"
fi
[[ -x "$ROOT/venv/bin/python" ]] || as_app python3.12 -m venv "$ROOT/venv"
as_app "$ROOT/venv/bin/pip" install --upgrade pip
as_app "$ROOT/venv/bin/pip" install -r "$APP/requirements.txt" -r "$APP/requirements-embeddings.txt"
# Download the embedding model once, so the first question never waits for it. No patient data.
as_app env HF_HOME="$ROOT/cache/huggingface" "$ROOT/venv/bin/python" -c \
  "from sentence_transformers import SentenceTransformer; SentenceTransformer('$EMBEDDING_MODEL')"
# The readability check (textstat) needs NLTK's pronunciation dictionary. The service may not
# download it at run time, so it is fetched here into a folder the service can read.
install -d -o aftercare -g aftercare "$ROOT/cache/nltk_data"
as_app "$ROOT/venv/bin/python" -c \
  "import nltk; [nltk.download(p, download_dir='$ROOT/cache/nltk_data', quiet=True) for p in ('cmudict', 'punkt', 'punkt_tab')]"

echo "== 5. Settings file (secrets are filled in by hand afterwards)"
install -d -m 750 -o root -g aftercare /etc/aftercare
if [[ ! -f "$ENV_FILE" ]]; then
  sed "s/AFTERCARE_DOMAIN/$DOMAIN/g" "$APP/deploy/aftercare.env.example" > "$ENV_FILE"
  chown root:aftercare "$ENV_FILE"
  chmod 640 "$ENV_FILE"
fi
# Settings files written before NLTK_DATA existed get it added.
grep -q '^NLTK_DATA=' "$ENV_FILE" || echo "NLTK_DATA=$ROOT/cache/nltk_data" >> "$ENV_FILE"
if grep -q '^LOGIN_STATE_SECRET=$' "$ENV_FILE"; then
  secret="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
  sed -i "s|^LOGIN_STATE_SECRET=$|LOGIN_STATE_SECRET=$secret|" "$ENV_FILE"
fi

echo "== 6. The UI server reaches the backend through this machine, not the internet"
# BACKEND_URL is the public address; this line keeps the UI's calls to the backend local.
line="127.0.0.1 $DOMAIN"
grep -qxF "$line" /etc/hosts || echo "$line" >> /etc/hosts
# cloud-init rewrites /etc/hosts at boot on these images; put the line in its template too.
for template in /etc/cloud/templates/hosts.debian.tmpl; do
  [[ -f "$template" ]] && { grep -qxF "$line" "$template" || echo "$line" >> "$template"; }
done

echo "== 7. Open ports 80 and 443 on the server (also open them in Oracle's security list)"
for port in 80 443; do
  iptables -C INPUT -p tcp --dport "$port" -m conntrack --ctstate NEW -j ACCEPT 2>/dev/null \
    || iptables -I INPUT -p tcp --dport "$port" -m conntrack --ctstate NEW -j ACCEPT
done
netfilter-persistent save

echo "== 8. Caddy: HTTPS and the path split"
sed "s/AFTERCARE_DOMAIN/$DOMAIN/g" "$APP/deploy/Caddyfile" > /etc/caddy/Caddyfile
caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile
systemctl reload caddy || systemctl restart caddy

echo "== 9. The AfterCare services and the nightly backup"
install -m 644 "$APP"/deploy/systemd/*.service "$APP"/deploy/systemd/*.timer /etc/systemd/system/
install -m 755 "$APP/deploy/scripts/backup.sh" /usr/local/bin/aftercare-backup
systemctl daemon-reload
systemctl enable --now aftercare-backup.timer

missing=()
for key in GOOGLE_CLIENT_ID GOOGLE_CLIENT_SECRET ANTHROPIC_API_KEY; do
  grep -q "^$key=.\+" "$ENV_FILE" || missing+=("$key")
done
if (( ${#missing[@]} )); then
  echo
  echo "Setup done. Before AfterCare can start, fill these in $ENV_FILE:"
  printf '  %s\n' "${missing[@]}"
  echo "Then run: sudo systemctl enable --now aftercare-backend aftercare-ui"
else
  # Started only now: without its secrets the backend would stop and restart in a loop.
  systemctl enable aftercare-backend aftercare-ui
  systemctl restart aftercare-backend aftercare-ui
  echo "Setup done. Check https://$DOMAIN/health"
fi
