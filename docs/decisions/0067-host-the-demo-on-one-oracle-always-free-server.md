# ADR-0067: Host the demo on one Oracle Cloud Always Free server, behind Caddy

- **Status:** Accepted (review pending; directed by Nikhil 2026-12-11, teammates to review before the first deploy)
- **Date:** 2026-12-11
- **Deciders:** Nikhil (user-directed), drafted with Claude; Vinaya and Tirth to review
- **Supersedes:** the S3 part of ADR-0020 (local storage stays; no S3 backend is needed)

## Context

The team wants a hosted demo and wants it to cost nothing. AfterCare keeps its data on disk:
- SQLite (ADR-0013);
- uploaded PDFs and per-patient search indexes in `storage/`;
- an in-process job runner (ADR-0034).

ADR-0020 planned an S3 backend because most hosts wipe the disk. Checked on 2026-12-11:
- **Render's free plan:** sleeps after 15 idle minutes, loses local files on every restart, and allows no persistent disk.
- **Heroku:** resets its file system too.
- **Vercel:** functions and daemons lose disk writes when an instance stops.
- **Oracle Cloud's Always Free tier:** includes an Arm server (2 OCPU, 12 GB of memory in 2026) with 200 GB of block storage and no time limit.

## Decision

Run the whole app on one Oracle Cloud Always Free Arm server (Ubuntu 24.04), exactly as it runs on a laptop.

- **One web address.** Caddy serves HTTPS and splits paths:
  - `/auth/*`, `/me`, `/documents`, `/jobs/*`, `/invites/*`, `/patients/*` and `/health` go to the backend (uvicorn, 127.0.0.1:8000);
  - everything else goes to the NiceGUI UI (127.0.0.1:8080).

  Both must share one address because the UI server reads the backend's sign-in cookie (ADR-0033). This is the "one domain" demo CLAUDE.md section 10 already describes.
- **Address:** a free DuckDNS name. Its certificate comes from Let's Encrypt through Caddy.
- **Data:** in `/srv/aftercare/data`, outside the code folder, so updates never touch it. Local storage stays as it is (ADR-0013); no S3 backend is built.
- **Search:** meaning-based search is on (ADR-0028, ADR-0043). The embedding model runs on the server, so no patient text leaves it.
- **Programs:** two `systemd` services, hardened so each can write only to its data and cache folders. Secrets live only in `/etc/aftercare/aftercare.env` on the server.
- **Production settings:** `APP_ENV=production`, so the app refuses to start without its secrets or with test sign-in or patient-text logging on. The 30-day cleanup runs every 24 hours (ADR-0062), and the model defaults to Haiku.
- **Backups:** a nightly SQLite backup plus `storage/`, kept 7 days, so deleted or expired data leaves the backups within a week.
- **Files:** `deploy/` holds the Caddyfile, the service files, the settings template and the setup, deploy and backup scripts. `tests/test_deploy_config.py` checks that every backend route is routed and that the template starts the app only once its secrets are set.
- **Timing:** the new UI (`docs/ui-mockup/`) is built and tested locally first, and the team ships everything to the server together.

## Alternatives considered

- **Render, Heroku or Vercel free plans:** files and SQLite are lost on restart. Staying would mean Postgres, object storage and a queue: a backend rewrite.
- **Azure for Students ($100 credit):** works the same way on a small VM, but the credit runs out. This is the fallback if the Oracle server can't be created.
- **S3 and a stateless host (ADR-0020's plan):** more moving parts, and still not free.
- **Docker:** optional later. Plain services keep the first deployment simple.

## Consequences

- Free indefinitely. The model calls still cost money, so the server gets its own Anthropic key with a spending cap.
- We run the server ourselves: updates (unattended security upgrades are on), certificates (Caddy renews them) and backups.
- Oracle may reclaim an Always Free server it sees as idle for a long time, so keep a recent backup copied off the server.
- One server is one point of failure. The Ask limit is per process (ADR-0064); this is fine for a demo.
- Synthetic data only, as before. The open items in `docs/assignment5/security-review.md` still apply:
  - no encryption at rest;
  - the outbox isn't cleaned up.

  This setup is for a demo, not real patients.
