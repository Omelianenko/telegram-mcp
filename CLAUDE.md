# telegram-mcp — notes for coding agents

Two stdio MCP servers on Telethon plus a CLI. User docs: `README.md`.

- `src/telegram_mcp/readonly.py` → server `telegram-readonly`. Holds the shared pieces: keyring client, allowlist, `_tool` wrapper (timeouts, dead-session and flood handling, idle disconnect).
- `src/telegram_mcp/send.py` → server `telegram-send` (`send_message`, `send_files`).
- `src/telegram_mcp/cli.py` → `telegram-mcp` command (setup, login, allowlist, register, install-hook, status).
- `src/telegram_mcp/auth.py` → QR login; `claude_hook.py` → PreToolUse approval hook for telegram-send.

Rules when changing code:
- Never weaken the guards: allowlist (+ Saved Messages), read/send split, untrusted-content banner, `send_files` path checks (absolute, under `SEND_ROOT`, no hidden parts after resolving symlinks, allowed types, size caps, all-or-nothing), hook asks on every send and denies sub-agents.
- Never log or print credentials or the session string; they live only in the keyring (service `telegram-mcp`).
- Keep the server names `telegram-readonly` / `telegram-send` stable: tool names (`mcp__telegram-send__…`) are referenced by users' permission rules and hooks.
- Tests must stay offline (fake client, temp dirs): `python -m unittest discover -s tests -v`.
- After changing a server, restart MCP servers in Claude Code (`/mcp` → Reconnect, or a new session).
