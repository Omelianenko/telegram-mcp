"""`telegram-mcp` command: setup, login, allowlist, Claude Code registration and the approval hook."""
import argparse
import asyncio
import json
import logging
import os
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

SERVERS = {"telegram-readonly": "telegram_mcp.readonly", "telegram-send": "telegram_mcp.send"}
SEND_TOOLS = ["mcp__telegram-send__send_message", "mcp__telegram-send__send_files"]
HOOK_MODULE = "telegram_mcp.claude_hook"
HOOK_MATCHER = "mcp__telegram-send__.*"
EXCLUDE = {777000}  # Telegram service notifications


def _yes(question, default=True, assume=None):
    if assume is not None:
        return assume
    hint = "[Y/n]" if default else "[y/N]"
    answer = input(f"{question} {hint} ").strip().lower()
    return default if not answer else answer.startswith("y")


def _settings_path():
    return Path(os.environ.get("CLAUDE_CONFIG_DIR", Path.home() / ".claude")) / "settings.json"


# ---------- allowlist ----------

def _read_allowlist():
    from .readonly import CONFIG
    if not CONFIG.exists():
        return None
    return [int(x) for x in json.loads(CONFIG.read_text()).get("chat_ids", [])]


def _write_allowlist(ids):
    from .readonly import CONFIG
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    tmp = CONFIG.with_suffix(".tmp")
    tmp.write_text(json.dumps({"chat_ids": sorted(set(ids))}, indent=2))
    os.chmod(tmp, 0o600)
    tmp.replace(CONFIG)
    return CONFIG


async def _dialogs():
    from .auth import connect_stored
    client = await connect_stored()
    me = (await client.get_me()).id
    out = [(d.id, d.name) async for d in client.iter_dialogs() if d.id not in EXCLUDE | {me}]
    await client.disconnect()
    return out


def cmd_allowlist(args):
    from .readonly import CONFIG
    current = _read_allowlist() or []
    if args.all:
        ids = [cid for cid, _ in asyncio.run(_dialogs())]
        _write_allowlist(ids)
        print(f"Allowlisted all {len(ids)} chats (Saved Messages are always available). File: {CONFIG}")
        return
    if args.add or args.remove:
        ids = (set(current) | set(args.add or [])) - set(args.remove or [])
        _write_allowlist(ids)
        print(f"Allowlist now has {len(ids)} chats. File: {CONFIG}")
        return
    allowed = set(current)
    dialogs = asyncio.run(_dialogs())
    for cid, name in dialogs[: args.limit]:
        print(f"{'*' if cid in allowed else ' '} {cid:>16}  {name}")
    print(f"\n* = allowlisted ({len(allowed)} of {len(dialogs)} chats). Saved Messages are always available.\n"
          f"Change it: telegram-mcp allowlist --add ID [ID...] | --remove ID [...] | --all.  File: {CONFIG}")


# ---------- login ----------

def cmd_login(args):
    from .auth import login
    asyncio.run(login(ask_credentials=args.new_credentials))


# ---------- Claude Code registration ----------

def _claude():
    return shutil.which("claude")


def _server_command(name):
    return [sys.executable, "-m", SERVERS[name]]


def cmd_register(args):
    claude = _claude()
    if not claude:
        print("The `claude` CLI is not on PATH. Run these yourself once it is:")
        for name in SERVERS:
            print("  claude mcp add --scope user " + name + " -- " + " ".join(_server_command(name)))
        return False
    for name in SERVERS:
        subprocess.run([claude, "mcp", "remove", "--scope", args.scope, name], capture_output=True)
        res = subprocess.run([claude, "mcp", "add", "--scope", args.scope, name, "--", *_server_command(name)],
                             capture_output=True, text=True)
        if res.returncode:
            print(f"Could not register {name}: {(res.stderr or res.stdout).strip()}")
            return False
        print(f"Registered {name} ({args.scope} scope): {' '.join(_server_command(name))}")
    return True


# ---------- approval hook ----------

def _hook_command():
    return f'"{sys.executable}" -I -m {HOOK_MODULE}'


def _send_hooks(settings):
    """PreToolUse entries whose matcher covers telegram-send."""
    for entry in settings.get("hooks", {}).get("PreToolUse", []):
        if "telegram-send" in entry.get("matcher", ""):
            yield entry


def cmd_install_hook(args):
    path = _settings_path()
    settings = json.loads(path.read_text()) if path.exists() else {}
    changed = False
    ours = [e for e in _send_hooks(settings)
            if any(HOOK_MODULE in h.get("command", "") for h in e.get("hooks", []))]
    if ours:
        for e in ours:
            for h in e["hooks"]:
                if HOOK_MODULE in h.get("command", "") and h["command"] != _hook_command():
                    h["command"], changed = _hook_command(), True
    else:
        settings.setdefault("hooks", {}).setdefault("PreToolUse", []).append(
            {"matcher": HOOK_MATCHER, "hooks": [{"type": "command", "command": _hook_command()}]})
        changed = True
    ask = settings.setdefault("permissions", {}).setdefault("ask", [])
    for tool in SEND_TOOLS:
        if tool not in ask:
            ask.append(tool)
            changed = True
    if not changed:
        print(f"Approval hook already installed in {path}.")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        backup = path.with_name(f"settings.json.bak-telegram-mcp-{datetime.now():%Y%m%d-%H%M%S}")
        shutil.copy2(path, backup)
        print(f"Backup: {backup}")
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(settings, indent=2, ensure_ascii=False) + "\n")
    tmp.replace(path)
    print(f"Installed the approval hook and permissions.ask entries for telegram-send in {path}.")


# ---------- status / setup ----------

def cmd_status(args):
    from .auth import is_logged_in, stored_credentials
    from .readonly import CONFIG
    api_id, _ = stored_credentials()
    try:
        logged = asyncio.run(is_logged_in()) if api_id else False
    except Exception as e:
        logged = f"error: {type(e).__name__}"
    allow = _read_allowlist()
    print(f"Login:      {'ok' if logged is True else ('no API credentials' if not api_id else logged or 'session missing or dead')}")
    print(f"Allowlist:  {'missing' if allow is None else f'{len(allow)} chats'} ({CONFIG})")
    claude = _claude()
    if claude:
        res = subprocess.run([claude, "mcp", "list"], capture_output=True, text=True)
        for name in SERVERS:
            line = next((l for l in res.stdout.splitlines() if l.startswith(name + ":")), None)
            print(f"{name + ':':<19} {line.split(':', 1)[1].strip() if line else 'not registered'}")
    else:
        print("Claude CLI: not on PATH")
    for name in SERVERS:
        print(f"Run {name}: {' '.join(_server_command(name))}  (for other MCP clients)")
    path = _settings_path()
    settings = json.loads(path.read_text()) if path.exists() else {}
    hooks = list(_send_hooks(settings))
    ours = any(HOOK_MODULE in h.get("command", "") for e in hooks for h in e.get("hooks", []))
    print(f"Send hook:  {'installed' if ours else ('another hook covers telegram-send' if hooks else 'NOT installed')} ({path})")


def cmd_setup(args):
    from .auth import is_logged_in, login
    assume = True if args.yes else None
    print("1/4 Telegram login")
    try:
        logged = asyncio.run(is_logged_in())
    except Exception as e:
        print(f"   Stored session check failed ({type(e).__name__}); logging in again.")
        logged = False
    if logged:
        print("   Already logged in; keeping the stored session.")
    else:
        asyncio.run(login())

    print("2/4 Allowlist (which chats Claude may read and send to; Saved Messages always allowed)")
    current = _read_allowlist()
    if current:
        print(f"   Keeping the existing allowlist ({len(current)} chats). Change it: telegram-mcp allowlist")
    elif _yes("   Allow ALL your current chats? (No = start with Saved Messages only)", default=False,
              assume=False if args.yes else None):
        cmd_allowlist(argparse.Namespace(all=True, add=None, remove=None, limit=0))
    else:
        path = _write_allowlist(current or [])
        print(f"   Saved Messages only for now. Add chats: telegram-mcp allowlist  (file {path})")

    print("3/4 Register both servers in Claude Code (user scope)")
    if args.no_register or not _yes("   Register now?", assume=assume):
        print("   Skipped. Later: telegram-mcp register")
    else:
        cmd_register(argparse.Namespace(scope="user"))

    print("4/4 Approval hook: every send asks you first; sub-agents can never send")
    if args.no_hook:
        print("   Skipped (--no-hook). Without it Claude may send without asking in auto mode.")
    elif _yes(f"   Install it into {_settings_path()}?", assume=assume):
        cmd_install_hook(args)
    else:
        print("   Skipped. Later: telegram-mcp install-hook")
    print("\nDone. Restart Claude Code (or /mcp > Reconnect) to load the servers. Check: telegram-mcp status")


def main(argv=None):
    logging.getLogger("telethon").setLevel(logging.WARNING)
    p = argparse.ArgumentParser(prog="telegram-mcp", description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("setup", help="first-time setup: login, allowlist, register in Claude Code, approval hook")
    s.add_argument("--yes", action="store_true", help="accept defaults (allowlist starts empty)")
    s.add_argument("--no-register", action="store_true")
    s.add_argument("--no-hook", action="store_true")
    s.set_defaults(fn=cmd_setup)
    s = sub.add_parser("login", help="log in by QR (keeps the stored API ID/hash)")
    s.add_argument("--new-credentials", action="store_true", help="ask for a new API ID and hash")
    s.set_defaults(fn=cmd_login)
    s = sub.add_parser("relogin", help="replace a dead session by QR (same as login)")
    s.set_defaults(fn=cmd_login, new_credentials=False)
    s = sub.add_parser("allowlist", help="show chats and which are allowlisted, or change the allowlist")
    g = s.add_mutually_exclusive_group()
    g.add_argument("--all", action="store_true", help="allowlist every current chat")
    g.add_argument("--add", type=int, nargs="+", metavar="ID")
    s.add_argument("--remove", type=int, nargs="+", metavar="ID")
    s.add_argument("--limit", type=int, default=300, help="how many chats to show")
    s.set_defaults(fn=cmd_allowlist)
    s = sub.add_parser("register", help="register both servers with the claude CLI")
    s.add_argument("--scope", default="user", choices=["user", "local", "project"])
    s.set_defaults(fn=cmd_register)
    s = sub.add_parser("install-hook", help="install the approval hook into ~/.claude/settings.json")
    s.set_defaults(fn=cmd_install_hook)
    s = sub.add_parser("status", help="check login, allowlist, registration and hook")
    s.set_defaults(fn=cmd_status)
    s = sub.add_parser("readonly", help="run the read-only MCP server (stdio)")
    s.set_defaults(fn=lambda a: __import__("telegram_mcp.readonly", fromlist=["main"]).main())
    s = sub.add_parser("send", help="run the send MCP server (stdio)")
    s.set_defaults(fn=lambda a: __import__("telegram_mcp.send", fromlist=["main"]).main())
    args = p.parse_args(argv)
    try:
        result = args.fn(args)
    except KeyboardInterrupt:
        raise SystemExit(130)
    if result is False:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
