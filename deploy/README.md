# Deploying AfterCare (Oracle Cloud Always Free)

The decision and its reasons are in [ADR-0067](../docs/decisions/0067-host-the-demo-on-one-oracle-always-free-server.md). **Synthetic data only**, also on the server.

```
Browser ──HTTPS──▶ Caddy (80/443)
                     ├─ /auth/* /me /documents /jobs/* /invites/* /patients/* /health ─▶ backend 127.0.0.1:8000
                     └─ everything else (pages, /static, websocket)                  ─▶ UI      127.0.0.1:8080
/srv/aftercare/app      the code (a git clone)
/srv/aftercare/data     aftercare.db, storage/, outbox/, nicegui/   ← never touched by an update
/srv/aftercare/backups  nightly backups, kept 7 days
/etc/aftercare/aftercare.env   the settings and secrets (root:aftercare, 640)
```

| File | What it is |
|---|---|
| `Caddyfile` | HTTPS and the path split. `AFTERCARE_DOMAIN` is replaced by the real name. |
| `aftercare.env.example` | The settings template. No real value is ever committed. |
| `systemd/aftercare-backend.service`, `systemd/aftercare-ui.service` | The two programs, hardened, listening on 127.0.0.1 only |
| `systemd/aftercare-backup.service`, `.timer` | The nightly backup |
| `scripts/setup_server.sh` | One-time server setup (safe to run again) |
| `scripts/deploy.sh` | Put the latest `main`, or a given commit, on the server |
| `scripts/backup.sh` | The backup itself |

`tests/test_deploy_config.py` fails if a backend route is missing from the Caddyfile, or if the settings template would start the app without its secrets.

## Done so far
- Oracle Cloud account (Free Tier), MFA on, a $1 budget alert (2026-12-11).

## First-time setup (we do these together)

1. **Create the server.** In the Oracle console: Compute → Instances → Create.
   - Image: Ubuntu 24.04.
   - Shape: `VM.Standard.A1.Flex`, 2 OCPU, 12 GB (the free Arm allowance).
   - Boot volume: 50 GB.
   - Add your SSH public key, and note the public IP. "Out of capacity" means try again later or use another availability domain; the home region can't change.
   - Under Networking → Reserved public IPs, reserve the IP, so it never changes.
2. **Open the ports in Oracle's network.** In the subnet's security list, add ingress rules for TCP 80 and 443 from anywhere, and TCP 22 from your own IP only. The setup script opens them on the server itself; Oracle's Ubuntu images block them twice.
3. **Get a free name.** Sign in at duckdns.org, create a subdomain (for example `aftercare-demo`), and point it at the server's IP.
4. **Run the setup on the server:**
   ```bash
   ssh ubuntu@<server-ip>
   curl -fsSLO https://raw.githubusercontent.com/NikhilChoudhari9916/aftercare/main/deploy/scripts/setup_server.sh
   sudo bash setup_server.sh aftercare-demo.duckdns.org
   ```
   It installs the updates, Python 3.12, Caddy and the app with meaning-based search (PyTorch). It also downloads the embedding model, writes `/etc/aftercare/aftercare.env` with a new sign-in secret, opens the firewall and enables the nightly backup. The first run takes a while.
5. **Make a Google sign-in client for the server.** In Google Cloud Console → Credentials, create an OAuth client (Web).
   - Redirect URI: `https://aftercare-demo.duckdns.org/auth/callback`.
   - Keep the consent screen in Testing, and add the team and test participants as test users. Identity scopes only (ADR-0021).
6. **Make an Anthropic key for the server only,** and set its monthly spending limit in the Anthropic Console to whatever remains of the team's $2.
7. **Fill in the secrets and start:**
   ```bash
   sudo nano /etc/aftercare/aftercare.env     # GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET, ANTHROPIC_API_KEY
   sudo systemctl enable --now aftercare-backend aftercare-ui
   ```
8. **Check it.**
   - `https://aftercare-demo.duckdns.org/health` returns 200.
   - Sign in with Google, upload `data/synthetic/patient1_discharge_summary.pdf`, confirm it and ask one question.
   - On the server, this shows what that cost:
     ```bash
     sudo -u aftercare bash -c 'set -a; . /etc/aftercare/aftercare.env; cd /srv/aftercare/app && /srv/aftercare/venv/bin/python -m app.usage_report'
     ```

## Updating
Only from a `main` that passed CI:
```bash
sudo bash /srv/aftercare/app/deploy/scripts/deploy.sh            # latest main
sudo bash /srv/aftercare/app/deploy/scripts/deploy.sh <commit>   # roll back to a commit
```
It pulls the code, installs requirements, refreshes the service and Caddy files, restarts both programs, and checks `/health` and the home page.

## Everyday commands
```bash
systemctl status aftercare-backend aftercare-ui caddy
journalctl -u aftercare-backend -n 100           # logs hold IDs and error types, never patient text
sudo systemctl start aftercare-backup            # a backup now
ls -lh /srv/aftercare/backups
```
Copy a recent backup off the server now and then (`scp`), because Oracle may reclaim a server it sees as idle.

## Rules that still apply
- **Test sign-in is off:** `DEV_LOGIN=0`, and the app refuses to start with it on in production. `LOG_PATIENT_TEXT=0` likewise.
- **No secrets in git:** they live only in `/etc/aftercare/aftercare.env`.
- **The model costs money,** even though the server is free. Keep Haiku as the default, and keep the key capped.
- **Still open from the security review:** no encryption at rest, and the alert outbox isn't cleaned up. This setup is fine for synthetic data and not for real patients.
