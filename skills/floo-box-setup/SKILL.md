---
name: floo-box-setup
description: >
  Scaffold an isolated Floo sandbox per agent for any codebase — the Floo
  counterpart to crabbox-setup (Daytona). Each agent gets its own sandbox (own
  files + a micro-VM only while a command runs) via the floo-sandbox Python SDK,
  so concurrent loops never collide on ports/state and no box bills while idle.
  Sets up a floo_box.py wrapper (up/run/get/down), an idempotent setup.sh that
  boots the stack inside the sandbox, and a floo-box config block. Use when the
  user says "set up a Floo box", "give each agent its own Floo sandbox", "run
  this in a Floo sandbox", "add Floo sandbox testing", or when crabbox-setup's
  Daytona path is unavailable and Floo is the sandbox provider.
user_invocable: true
---

# floo-box-setup — an isolated Floo sandbox per agent

`dev-local-setup` gives you **one** local stack, and `crabbox-setup` gives you a
cloud box per agent on Daytona. This skill is the same pattern on **Floo**:
a **fresh isolated sandbox per agent**, created through the `floo-sandbox`
Python SDK (PyPI: `pip install floo-sandbox`). A Floo sandbox's files live in a
workspace, so reading and editing them needs no machine; a micro-VM attaches
only while a command runs and lets go when the sandbox goes idle — the sandbox
keeps its files, env, and id between machines, so an idle box costs nothing in
compute. It **composes** with the rest of the harness:

- reuse `dev-local-setup`'s service/port discovery — don't re-discover.
- run the `e2e-setup` specs **in the sandbox** as the verification.
- the in-sandbox boot script is the same idempotent `setup.sh` shape
  `crabbox-setup` uses, so local, crabbox, and Floo stay in sync.

You are SCAFFOLDING files into the target repo. Templates live in `assets/`
(next to this skill); copy them in and ADAPT (every one has `# EDIT:` markers).

---

## Step 0 — Discover (reuse dev-local, don't re-derive)
If `scripts/dev-local.sh` exists, read it: it already encodes the services,
ports, infra deps, and start commands. The sandbox's `setup.sh` should mirror
it so local and cloud stay in sync. Otherwise discover the same facts (package
manager, dev cmd + **port**, backing services, secrets) — see
`dev-local-setup` Step 1.

## Step 1 — Credentials (user supplies the key)
The SDK reads its key from the environment — never write it into the repo:
```sh
export FLOO_API_KEY=<your Floo API key>   # a key that belongs to one org acts in it
export FLOO_ORG_ID=<org id>               # only for a person's key: the org to act in
pip install floo-sandbox                  # Python 3.10+, no dependencies
```
If `FLOO_API_KEY` is unset, ask the user to set it in their shell; do not
prompt them to paste it into a file.

## Step 2 — `setup.sh` (boots the stack inside the sandbox AND locally)
Copy `assets/setup.sh` → repo root as `setup.sh`; adapt the EDIT block
(install/dev/migrate cmds, port, services) to **match `scripts/dev-local.sh`**.
It's idempotent (check-before-act), so it's a no-op on what's already up — run
`bash setup.sh` locally too. End it with `STACK READY` (the marker
`floo_box.py up` waits for).

## Step 3 — `floo_box.py` wrapper
Copy `assets/floo_box.py` → repo root as `floo_box.py`; set the config block
(`APP_NAME`, `APP_PORT`, `TIMEOUT_SECONDS`, `SYNC_EXCLUDE`, `FORWARD_ENV`).
It wraps the SDK so the gotchas are handled:
```sh
python3 floo_box.py up   <name>            # create sandbox + sync tree + run setup.sh → STACK READY
python3 floo_box.py run  <name> -- <cmd>   # run a command in the box (e.g. the e2e suite)
python3 floo_box.py get  <name> <remote> <local>   # pull a file (screenshot/video) off the box
python3 floo_box.py down <name>            # terminate the sandbox
```
The sandbox id is kept in `.floo-<name>.id` (gitignore it, plus `evidence`),
and re-attached with `Sandbox.from_id` — so `down` after `up` always targets
the right box, and a box survives the wrapper process exiting.

How it maps to the SDK (verified against floo-sandbox 0.2.0):
- create: `App.lookup(APP_NAME, create_if_missing=True)`, then
  `Sandbox.create(app=app, image=Image.debian_slim(), timeout=…, env=…)`.
- sync + file pull: `sandbox.filesystem.copy_from_local` /
  `copy_to_local` — file operations need no machine.
- run: `sandbox.exec("bash", "-lc", cmd)` → `process.stdout.read()`,
  `process.wait()`.
- secrets: only the variable **names** in `FORWARD_ENV` are forwarded from
  your shell into the sandbox `env` at create time — never synced, never
  written to git (same rule as crabbox's `env.allow`).

## Step 4 — Reach the app
Floo sandboxes expose ports through tunnels instead of an SSH tunnel:
`sandbox.tunnels()` returns `{port: Tunnel}` for the ports the sandbox was
created with. For browser e2e, drive the app from **inside** the box (the
`e2e-setup` specs run there via `floo_box.py run`), and pull proof out with
`floo_box.py get` — the same in-box pattern `crabbox-setup` uses on Daytona.

## Step 5 — Verify (run the e2e suite in the sandbox)
```sh
python3 floo_box.py up demo                            # → ✓ STACK READY
python3 floo_box.py run demo -- <your e2e cmd>         # specs from e2e-setup, against the box's stack
python3 floo_box.py get demo /tmp/<artifact> evidence/<artifact>   # pull proof
python3 floo_box.py down demo
```
Parallel check: `python3 floo_box.py up demo2` in another shell — separate
sandbox, zero collisions. This is exactly what the `/verify` skill's verifier
needs when the stack is single-instance.

---

## Gotchas — the Floo differences from the Daytona path
- **Auth env var is `FLOO_API_KEY`** (plus `FLOO_ORG_ID` for a person's key).
  It is not `FLOO_KEY` — that name belongs to Floo's MCP server config.
- **Idle is free, forgotten is not:** the micro-VM lets go when the sandbox
  goes idle, but the sandbox itself lives until `terminate()` or its
  `timeout` — always `floo_box.py down` when a loop finishes.
- **No snapshot image step:** there is no `daytona snapshot create` equivalent
  to run first; the box starts from `Image.debian_slim()` (or
  `Image.from_registry(...)`) and `setup.sh` installs the rest at `up` time.
  Keep `setup.sh` fast and idempotent — it is the cold-start cost.
- **Files outlive machines:** don't treat a sandbox as disposable scratch for
  its filesystem — files persist across commands and idle periods under the
  same sandbox id. Use a fresh `up <name>` per agent, not a shared name.
- **Secrets via `FORWARD_ENV`, never sync.** `SYNC_EXCLUDE` must keep
  `**/.env*` out of the tree copy (the template does by default).

## Other providers (brief)
Daytona via crabbox is the snapshot-based path — see `crabbox-setup`, which
also covers SSH-lease providers (Hetzner/AWS). Pick Floo when you want
per-agent isolation without managing snapshots or a crabbox lease: one SDK
call per box, files that need no machine, and compute only while a command
runs. Keep `setup.sh` the same across providers so the paths stay in sync.
