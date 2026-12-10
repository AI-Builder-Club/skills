#!/usr/bin/env python3
#
# floo_box.py — front-door wrapper around the floo-sandbox SDK.
#
# The Floo counterpart to crabbox-setup's cbx.sh: one isolated sandbox per
# agent, so parallel loops never collide. A sandbox's files live in a
# workspace (no machine needed to sync them); a micro-VM attaches only while
# a command runs.
#
#   python3 floo_box.py up   <name>            # create + sync + setup.sh → STACK READY
#   python3 floo_box.py run  <name> -- <cmd>   # run a command in the box
#   python3 floo_box.py get  <name> <remote> <local>   # pull a file off the box
#   python3 floo_box.py down <name>            # terminate the sandbox
#
# Auth: the SDK reads FLOO_API_KEY from the environment (and FLOO_ORG_ID for
# a person's key). Never hard-code a key here.
import os
import sys
from pathlib import Path

import floo_sandbox as modal  # the SDK mirrors Modal's Sandbox API under this import

# ── EDIT: project config ────────────────────────────────────────────────────
APP_NAME = "myapp-box"          # Floo app the sandboxes are created under
APP_PORT = 3000                 # dev server port inside the box
TIMEOUT_SECONDS = 3600          # sandbox lifetime cap; `down` ends it sooner
READY_MARKER = "STACK READY"    # printed by setup.sh when the stack is up
SYNC_EXCLUDE = {                # EDIT: build/dep dirs + secrets for your stack
    ".git", "node_modules", ".next", "dist", "build", ".turbo",
    "evidence", ".floo-box-state",
}
FORWARD_ENV = [                 # EDIT: exact secret var NAMES the app needs.
    # "MY_API_KEY",             # values are forwarded from your shell at create
]                               # time — never synced, never written to git.
SETUP_CMD = "bash setup.sh"     # EDIT: if your boot script lives elsewhere
# ────────────────────────────────────────────────────────────────────────────

ROOT = Path(__file__).resolve().parent


def _idfile(name: str) -> Path:
    return ROOT / f".floo-{name}.id"


def _attach(name: str):
    idfile = _idfile(name)
    if not idfile.exists() or not idfile.read_text().strip():
        sys.exit(f"✗ no box for '{name}' (run: python3 floo_box.py up {name})")
    return modal.Sandbox.from_id(idfile.read_text().strip())


def _excluded(path: Path) -> bool:
    rel = path.relative_to(ROOT)
    if any(part in SYNC_EXCLUDE for part in rel.parts):
        return True
    return path.name.startswith(".env")  # secrets travel via FORWARD_ENV only


def _sync(sandbox) -> None:
    for path in sorted(ROOT.rglob("*")):
        if path.is_file() and not _excluded(path):
            rel = path.relative_to(ROOT).as_posix()
            sandbox.filesystem.copy_from_local(str(path), f"/root/app/{rel}")


def _run(sandbox, cmd: str) -> tuple[int, str]:
    process = sandbox.exec("bash", "-lc", f"cd /root/app && {cmd}")
    out = process.stdout.read()
    return process.wait(), out


def up(name: str) -> int:
    if not os.environ.get("FLOO_API_KEY"):
        sys.exit("✗ FLOO_API_KEY is not set (see floo-box-setup Step 1)")
    print("▸ creating sandbox…")
    app = modal.App.lookup(APP_NAME, create_if_missing=True)
    env = {k: os.environ[k] for k in FORWARD_ENV if k in os.environ}
    sandbox = modal.Sandbox.create(
        app=app,
        image=modal.Image.debian_slim(),
        timeout=TIMEOUT_SECONDS,
        env=env or None,
        workdir="/root/app",
    )
    _idfile(name).write_text(sandbox.object_id)
    print(f"  (sandbox {sandbox.object_id})")

    print("▸ syncing tree…")
    _sync(sandbox)

    print(f"▸ running setup.sh (waiting for {READY_MARKER})…")
    code, out = _run(sandbox, SETUP_CMD)
    print(out)
    if code != 0 or READY_MARKER not in out:
        print("✗ setup failed (sandbox kept for debugging; `down` to release)")
        return 1
    print(f"✓ {READY_MARKER} — app in the box at localhost:{APP_PORT}")
    return 0


def run(name: str, cmd: str) -> int:
    code, out = _run(_attach(name), cmd)
    print(out, end="")
    return code


def get(name: str, remote: str, local: str) -> int:
    _attach(name).filesystem.copy_to_local(remote, local)
    print(f"✓ pulled {remote} → {local} ({Path(local).stat().st_size} bytes)")
    return 0


def down(name: str) -> int:
    _attach(name).terminate()
    _idfile(name).unlink(missing_ok=True)
    print(f"✓ sandbox for '{name}' terminated")
    return 0


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        sys.exit("usage: python3 floo_box.py {up|run|get|down} <name> [-- <cmd>]")
    cmd, name = argv[0], argv[1]
    if cmd == "up":
        return up(name)
    if cmd == "run":
        rest = argv[2:]
        if rest and rest[0] == "--":
            rest = rest[1:]
        if not rest:
            sys.exit("usage: python3 floo_box.py run <name> -- <cmd>")
        return run(name, " ".join(rest))
    if cmd == "get":
        if len(argv) != 4:
            sys.exit("usage: python3 floo_box.py get <name> <remote> <local>")
        return get(name, argv[2], argv[3])
    if cmd == "down":
        return down(name)
    sys.exit("usage: python3 floo_box.py {up|run|get|down} <name> [-- <cmd>]")


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
