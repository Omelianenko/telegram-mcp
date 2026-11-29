"""Claude Code PreToolUse hook for telegram-send (installed by `telegram-mcp install-hook`).

- Every mcp__telegram-send__* call asks the user, even in auto / bypass modes, and the prompt shows the
  recipient and the text, or the file list and caption.
- Sub-agents may never send.
Other tools pass through silently (exit 0, no output), so normal permission rules still apply.
"""
import json
import sys

PREFIX = "mcp__telegram-send__"


def decide(event):
    """Return the hook output dict for one PreToolUse event, or None to stay silent."""
    tool = event.get("tool_name", "")
    if not tool.startswith(PREFIX):
        return None
    inp = event.get("tool_input") or {}
    if event.get("agent_id"):
        return _out("deny", "Sub-agents must never send Telegram messages. Only the main session may, with the user's approval.")
    chat = inp.get("chat_id")
    if tool.endswith("__send_files"):
        paths = inp.get("paths") or []
        paths = [paths] if isinstance(paths, str) else [str(p) for p in paths]
        listing = "\n".join(f"  {p}" for p in paths[:12]) or "  (none)"
        caption = str(inp.get("caption", ""))
        return _out("ask", f"Send {len(paths)} file(s) to Telegram chat {chat} (as you, cannot be unsent by Claude):\n"
                           f"{listing}\nCaption: {caption[:500] or '(none)'}")
    text = str(inp.get("text", ""))
    return _out("ask", f"Send Telegram message to chat {chat} (as you, cannot be unsent by Claude):\n{text[:1500]}")


def _out(decision, reason):
    return {"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                   "permissionDecision": decision, "permissionDecisionReason": reason}}


def main():
    try:
        out = decide(json.load(sys.stdin))
    except Exception:  # fail closed: the matcher only sends telegram-send calls here
        out = _out("ask", "The Telegram approval hook could not read this call. Check it carefully before approving.")
    if out:
        print(json.dumps(out))


if __name__ == "__main__":
    main()
