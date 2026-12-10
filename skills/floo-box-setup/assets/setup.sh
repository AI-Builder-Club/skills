#!/usr/bin/env bash
# Brings the whole stack up: services → env → deps → migrate → dev server.
#
# Dual-use:
#   • in the Floo sandbox — `floo_box.py up` syncs the tree, then runs this
#     and waits for STACK READY.
#   • locally             — `bash setup.sh` boots the same stack on your machine.
# IDEMPOTENT (check-before-act at every step), so it's safe to re-run and to run
# locally where some things are already up. Same shape as crabbox-setup's
# setup.sh, so the local / crabbox / Floo paths stay in sync.
set -euo pipefail
cd "$(dirname "$0")"

# ── EDIT: your project's commands + ports ───────────────────────────────────
APP_PORT=3000                      # dev server port
INSTALL_CMD="pnpm install"
DEV_CMD="pnpm dev"
MIGRATE_CMD="pnpm run db:migrate"  # runs on EVERY setup, incl. LOCALLY (see header) → keep it
                                   # NON-destructive & idempotent; "" if none. Do NOT default this
                                   # to a `db:reset`: it would wipe your local dev DB on every
                                   # re-run. If a fresh box needs seed data, point this at an
                                   # idempotent migrate-then-seed, not a destructive reset.
NEEDS_DOCKER=0                     # EDIT: 1 only if you run containers (DB) AND the
                                   # sandbox image provides Docker; most stacks should
                                   # point at managed services instead of docker-in-sandbox.
# ────────────────────────────────────────────────────────────────────────────

_T0=$(date +%s); _TL=$_T0
phase() { local now=$(date +%s); echo "[t] +$((now-_TL))s (total $((now-_T0))s) — $*"; _TL=$now; }

# ── docker (no-op locally if it's already running) ──────────────────────────
if [ "$NEEDS_DOCKER" = 1 ]; then
  if docker info >/dev/null 2>&1; then
    echo "[setup] docker already up"
  else
    echo "[setup] starting docker daemon…"
    sudo dockerd >/tmp/dockerd.log 2>&1 &
    for i in $(seq 1 40); do docker info >/dev/null 2>&1 && break; sleep 1; done
    docker info >/dev/null 2>&1 || { echo "[setup] dockerd failed"; tail -30 /tmp/dockerd.log; exit 1; }
  fi
  sudo chmod 666 /var/run/docker.sock 2>/dev/null || true
  phase "docker up"
fi

# ── env: ensure .env exists; forwarded secrets arrive as process env ────────
# EDIT: match your env file + secret var(s). In the sandbox, floo_box.py
# forwards the FORWARD_ENV names at create time; locally .env already exists.
if [ ! -f .env.local ] && [ -f .env.local.example ]; then cp .env.local.example .env.local; fi
# example secret injection (repeat per forwarded var):
# if [ -n "${MY_API_KEY:-}" ]; then
#   grep -q '^MY_API_KEY=' .env.local \
#     && sed -i "s|^MY_API_KEY=.*|MY_API_KEY=${MY_API_KEY}|" .env.local \
#     || echo "MY_API_KEY=${MY_API_KEY}" >> .env.local
# fi

# ── services: start your DB/etc., idempotently ──────────────────────────────
# EDIT: replace with your stack, or point DATABASE_URL etc. at a managed
# service (e.g. Floo Postgres) and skip local services entirely.
phase "services up"

# ── deps + migrate ──────────────────────────────────────────────────────────
echo "[setup] install…"; $INSTALL_CMD
phase "install"
if [ -n "$MIGRATE_CMD" ]; then echo "[setup] migrate…"; $MIGRATE_CMD; phase "migrate"; fi

# ── dev server (skip if already serving) ────────────────────────────────────
if curl -sf "http://127.0.0.1:${APP_PORT}" >/dev/null 2>&1; then
  echo "[setup] dev server already up"
else
  echo "[setup] starting dev server on :${APP_PORT}…"
  nohup $DEV_CMD >/tmp/dev.log 2>&1 &
  for i in $(seq 1 60); do curl -sf "http://127.0.0.1:${APP_PORT}" >/dev/null 2>&1 && break; sleep 2; done
  curl -sf "http://127.0.0.1:${APP_PORT}" >/dev/null 2>&1 || { echo "[setup] dev server not up"; tail -20 /tmp/dev.log; exit 1; }
fi
phase "dev server up"

echo "STACK READY"
