# AGENTS.md: telegram-mcp

This file is for coding agents (Claude Code, Codex, Cursor, …) that work on this repo. User docs are in [README.md](README.md). If you only want to *use* the servers, read the "For AI agents" section there instead.

## Layout

| Path | What |
|---|---|
| `src/telegram_mcp/readonly.py` | `telegram-readonly` server. Also holds the shared core: keyring client, allowlist, `_tool` wrapper (timeouts, dead-session and flood handling, idle disconnect), `ALLOWED_EXT`, `UNTRUSTED` banner |
| `src/telegram_mcp/send.py` | `telegram-send` server: `send_message`, `send_files`, `_check_files` (all path checks) |
| `src/telegram_mcp/cli.py` | `telegram-mcp` command: setup, status, login, relogin, allowlist, register, install-hook |
| `src/telegram_mcp/auth.py` | QR login, keyring read/write, `connect_stored`, `is_logged_in` |
| `src/telegram_mcp/claude_hook.py` | Claude Code PreToolUse hook: `ask` on every telegram-send call, `deny` for sub-agents, fail-closed |
| `tests/` | offline unittest suite (fake client, temp dirs, `CLAUDE_CONFIG_DIR` pointed at a temp dir) |

## Commands

```bash
uv tool install --editable .                                              # dev install
~/.local/share/uv/tools/telegram-mcp/bin/python -m unittest discover -s tests -v   # tests
```

After you change a server, restart the MCP servers in Claude Code (`/mcp` → Reconnect, or open a new session).

## Invariants (do not break)

1. **Allowlist.** Every tool resolves `chat_id` through `_entity()` and refuses chats outside the allowlist. Saved Messages are the only exception.
2. **Read and send stay split.** `readonly.py` never sends, edits, deletes or forwards. Send tools live only in `send.py`.
3. **Untrusted content.** Any result that contains message text starts with the `UNTRUSTED` banner.
4. **`send_files` checks run before connecting, and on every file:**
   - absolute path only, no URL, no `..`;
   - must exist and be a regular file;
   - after resolving symlinks, must be under `SEND_ROOT`;
   - no path part starting with `.`, checked on both the given path and the resolved one;
   - extension in `ALLOWED_EXT`;
   - not empty, no duplicates, size caps per file and in total.

   If any file fails, the whole call fails and nothing is sent.
5. **Hook.**
   - Every `mcp__telegram-send__*` call gets `ask`, and the prompt shows the full content.
   - Sub-agent calls (`agent_id` set) get `deny`.
   - A parse error gets `ask`, never silence.
6. **Secrets.**
   - The API ID, API hash and session live only in the keyring (service `telegram-mcp`).
   - Never print them, log them or write them to files, tests or fixtures.
7. **Stable names.** Keep the server names `telegram-readonly` and `telegram-send` and the tool names exactly as they are. Users reference them in permission rules and hooks.
8. **Offline tests.** Tests must never connect to Telegram or the network, and never read the real `~/.claude` or the real keyring.

New tools need a test for each refusal path. A new send-like capability (edit, forward, react…) needs an explicit hook rule and a README update.

## Style

- Python 3.11+, standard library plus `mcp`, `telethon`, `keyring` and `segno`. Don't add dependencies without a strong reason.
- Tool docstrings are the model-facing spec. Keep them precise: limits, defaults, and when the tool may be used.
- Errors are raised as `ValueError` or `RuntimeError` with a message that says what to do next (for example "Run `telegram-mcp relogin`"). `_tool` turns them into `ToolError`.
