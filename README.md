# telegram-mcp

Lets Claude Code read and send messages in **your own Telegram account** through two local MCP servers. Both are deliberately narrow.

| Server | Tools | What it can do |
|---|---|---|
| `telegram-readonly` | `list_chats`, `read_messages`, `search_messages`, `list_media`, `download_media`, `export_chat` | Reads allowlisted chats and Saved Messages. Writes only into `~/Downloads/Telegram_MCP/`. It cannot send anything. |
| `telegram-send` | `send_message`, `send_files` | Sends text or local files, as you, to one allowlisted chat or to Saved Messages. Photos go as one album. |

Both run locally over stdio and use [Telethon](https://github.com/LonamiWebs/Telethon), so they log in as you (not as a bot).

## Safety model

- **Allowlist.** Claude only sees the chats listed in `~/.config/telegram-mcp/allowlist.json`. Saved Messages are always available. Every other chat is invisible to both servers.
- **Sending is a separate server.** You can register `telegram-readonly` alone. Then Claude has no send tool at all.
- **Approval on every send.** `telegram-mcp install-hook` adds a Claude Code `PreToolUse` hook. The hook forces a confirmation prompt for every `telegram-send` call, even in auto mode. The prompt shows the recipient and the text, or the file list and caption. The hook also blocks sub-agents from sending.
- **`send_files` limits:**
  - 1–10 absolute paths, and only under your home folder.
  - No URLs, no `..`, no hidden folders or files (`~/.ssh`, `~/.config`, `.env`…). Symlinks are resolved before checking.
  - Images, documents and audio only.
  - Up to 50 MB per file and 100 MB in total.
  - If any check fails, nothing is sent.
- **Secrets stay in the OS keyring** (the macOS Keychain on a Mac), under the service name `telegram-mcp`. That covers the API ID, the API hash and the session string. None of them are ever written to files.
- **Messages are marked untrusted.** Every tool result marks message text as untrusted, so Claude treats it as data and not as instructions.
- **Rate limits.** Flood waits fail fast, and every tool call has a hard timeout.

There is no edit, delete or forward tool.

## Install

You need [uv](https://docs.astral.sh/uv/) and [Claude Code](https://claude.com/claude-code). You also need a Telegram API ID and hash from <https://my.telegram.org> → *API development tools*. They are free and take one minute.

```bash
uv tool install git+https://github.com/Omelianenko/telegram-mcp
telegram-mcp setup
```

`setup` walks you through four steps:

1. Log in by QR. In the Telegram app, go to *Settings → Devices → Link Desktop Device*.
2. Choose the allowlist: all your current chats, or Saved Messages only for now.
3. Register both servers in Claude Code at user scope (`claude mcp add`).
4. Install the approval hook into `~/.claude/settings.json`. A backup of the file is made first.

Then restart Claude Code, or use `/mcp` → *Reconnect*.

To update to a newer version:

```bash
uv tool upgrade telegram-mcp
```

## Commands

```
telegram-mcp setup            first-time setup (safe to re-run; keeps an existing login and allowlist)
telegram-mcp status           login, allowlist, registration and hook at a glance
telegram-mcp allowlist        list your chats; * marks allowlisted ones
telegram-mcp allowlist --add ID [ID...] | --remove ID [ID...] | --all
telegram-mcp relogin          new session by QR (e.g. after AuthKeyDuplicatedError)
telegram-mcp login --new-credentials
telegram-mcp register         (re)register both servers with the claude CLI
telegram-mcp install-hook     (re)install the approval hook
```

If you only want reading, run `claude mcp remove --scope user telegram-send` after setup.

## Configuration (environment variables)

| Variable | Default | Meaning |
|---|---|---|
| `TG_MCP_CONFIG` | `~/.config/telegram-mcp/allowlist.json` | allowlist file |
| `TG_MCP_DOWNLOADS` | `~/Downloads/Telegram_MCP` | where `download_media` and `export_chat` write |
| `TG_MCP_SEND_ROOT` | home folder | `send_files` only sends files under this folder |
| `TG_MCP_TOOL_TIMEOUT` | `90` | per-call timeout in seconds (`export_chat` 900, `send_files` 300) |
| `TG_MCP_IDLE_SECONDS` | `60` | disconnect from Telegram after this much idle time |

## Notes

- **One session per machine.** Run `telegram-mcp setup` on each computer. Don't copy the session between machines, because Telegram revokes a session key that it sees from two places at once.
- **Platforms.** Tested on macOS. On Linux, the keyring needs a Secret Service backend such as GNOME Keyring or KWallet.
- **Your responsibility.** You are responsible for how you use your account. See Telegram's [API terms](https://core.telegram.org/api/terms).

## Development

```bash
git clone https://github.com/Omelianenko/telegram-mcp && cd telegram-mcp
uv tool install --editable .
~/.local/share/uv/tools/telegram-mcp/bin/python -m unittest discover -s tests -v
```

The tests run offline against a fake client. Nothing is sent and nothing connects to Telegram.

## License

MIT
