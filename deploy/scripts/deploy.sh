#!/usr/bin/env bash
# Put the latest main on the server (ADR-0067). Run on the server:  sudo bash deploy.sh
#
# Deploy only a main that passed CI. Data in /srv/aftercare/data is never touched. A failed
# health check prints the last log lines; roll back with: sudo bash deploy.sh <previous commit>
set -euo pipefail

TARGET="${1:-origin/main}"
ROOT=/srv/aftercare
APP="$ROOT/app"
ENV_FILE=/etc/aftercare/aftercare.env

if [[ $EUID -ne 0 ]]; then
  echo "Please run with sudo." >&2
  exit 1
fi
# From / : the caller's folder (for example /root) may be unreadable for the app user.
as_app() { (cd / && sudo -u aftercare -H "$@"); }

DOMAIN="$(sed -n 's|^BACKEND_URL=https://\(.*\)$|\1|p' "$ENV_FILE")"
[[ -n "$DOMAIN" ]] || { echo "BACKEND_URL is not set in $ENV_FILE" >&2; exit 1; }

before="$(as_app git -C "$APP" rev-parse --short HEAD)"
as_app git -C "$APP" fetch --prune origin
as_app git -C "$APP" checkout --detach "$TARGET"
after="$(as_app git -C "$APP" rev-parse --short HEAD)"
echo "Code: $before -> $after"

as_app "$ROOT/venv/bin/pip" install -r "$APP/requirements.txt" -r "$APP/requirements-embeddings.txt"
# The readability check (textstat) needs NLTK's pronunciation dictionary. The service may not
# download it at run time, so it is fetched here into a folder the service can read.
install -d -o aftercare -g aftercare "$ROOT/cache/nltk_data"
as_app "$ROOT/venv/bin/python" -c \
  "import nltk; [nltk.download(p, download_dir='$ROOT/cache/nltk_data', quiet=True) for p in ('cmudict', 'punkt', 'punkt_tab')]"
grep -q '^NLTK_DATA=' "$ENV_FILE" || echo "NLTK_DATA=$ROOT/cache/nltk_data" >> "$ENV_FILE"

# Service files, the backup script and the Caddy config may have changed with the code.
install -m 644 "$APP"/deploy/systemd/*.service "$APP"/deploy/systemd/*.timer /etc/systemd/system/
install -m 755 "$APP/deploy/scripts/backup.sh" /usr/local/bin/aftercare-backup
systemctl daemon-reload
sed "s/AFTERCARE_DOMAIN/$DOMAIN/g" "$APP/deploy/Caddyfile" > /etc/caddy/Caddyfile.new
caddy validate --config /etc/caddy/Caddyfile.new --adapter caddyfile
mv /etc/caddy/Caddyfile.new /etc/caddy/Caddyfile
systemctl reload caddy

systemctl restart aftercare-backend aftercare-ui

for attempt in $(seq 1 30); do
  if curl -fsS -o /dev/null "https://$DOMAIN/health" && curl -fsS -o /dev/null "https://$DOMAIN/"; then
    echo "Deployed $after: backend and UI answer at https://$DOMAIN"
    exit 0
  fi
  sleep 2
done
echo "Health check failed after deploying $after. Last log lines:" >&2
journalctl -u aftercare-backend -u aftercare-ui -n 40 --no-pager >&2
exit 1
