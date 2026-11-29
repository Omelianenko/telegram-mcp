"""Offline tests for the approval hook and the settings/allowlist parts of the CLI. No network, no Claude CLI."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from telegram_mcp import claude_hook, cli, readonly


def run_hook(event):
    res = subprocess.run([sys.executable, "-I", "-m", "telegram_mcp.claude_hook"], input=json.dumps(event),
                         capture_output=True, text=True, check=True)
    return json.loads(res.stdout) if res.stdout.strip() else None


class HookTest(unittest.TestCase):
    def decision(self, out):
        return out["hookSpecificOutput"]["permissionDecision"]

    def test_send_message_asks_with_text(self):
        out = run_hook({"tool_name": "mcp__telegram-send__send_message", "tool_input": {"chat_id": 5, "text": "hello"}})
        self.assertEqual(self.decision(out), "ask")
        self.assertIn("hello", out["hookSpecificOutput"]["permissionDecisionReason"])

    def test_send_files_asks_with_paths_and_caption(self):
        out = run_hook({"tool_name": "mcp__telegram-send__send_files",
                        "tool_input": {"chat_id": 5, "paths": ["/x/a.jpg", "/x/b.jpg"], "caption": "cap"}})
        reason = out["hookSpecificOutput"]["permissionDecisionReason"]
        self.assertEqual(self.decision(out), "ask")
        for part in ("2 file(s)", "/x/a.jpg", "/x/b.jpg", "cap"):
            self.assertIn(part, reason)

    def test_subagent_denied(self):
        out = run_hook({"tool_name": "mcp__telegram-send__send_files", "agent_id": "a1", "tool_input": {}})
        self.assertEqual(self.decision(out), "deny")

    def test_other_tools_silent(self):
        self.assertIsNone(run_hook({"tool_name": "mcp__telegram-readonly__list_chats", "tool_input": {}}))
        self.assertIsNone(claude_hook.decide({"tool_name": "Bash"}))

    def test_garbage_input_asks(self):
        res = subprocess.run([sys.executable, "-I", "-m", "telegram_mcp.claude_hook"], input="not json",
                             capture_output=True, text=True, check=True)
        self.assertEqual(self.decision(json.loads(res.stdout)), "ask")


class InstallHookTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": self.tmp.name})
        self.env.start()
        self.path = Path(self.tmp.name) / "settings.json"

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def test_fresh_install_and_idempotent(self):
        cli.cmd_install_hook(None)
        s = json.loads(self.path.read_text())
        entries = s["hooks"]["PreToolUse"]
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["matcher"], cli.HOOK_MATCHER)
        self.assertIn(cli.HOOK_MODULE, entries[0]["hooks"][0]["command"])
        self.assertEqual(s["permissions"]["ask"], cli.SEND_TOOLS)
        before = self.path.read_text()
        cli.cmd_install_hook(None)
        self.assertEqual(self.path.read_text(), before)
        self.assertEqual(len(list(Path(self.tmp.name).glob("settings.json.bak-*"))), 0)

    def test_keeps_existing_settings_and_backs_up(self):
        orig = {"model": "x", "permissions": {"ask": ["Bash(git push:*)"], "deny": ["Read(.env)"]},
                "hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "guard"}]}]}}
        self.path.write_text(json.dumps(orig))
        cli.cmd_install_hook(None)
        s = json.loads(self.path.read_text())
        self.assertEqual(s["model"], "x")
        self.assertEqual(s["permissions"]["deny"], ["Read(.env)"])
        self.assertEqual(s["permissions"]["ask"], ["Bash(git push:*)", *cli.SEND_TOOLS])
        self.assertEqual(s["hooks"]["PreToolUse"][0]["matcher"], "Bash")
        self.assertEqual(len(s["hooks"]["PreToolUse"]), 2)
        backups = list(Path(self.tmp.name).glob("settings.json.bak-telegram-mcp-*"))
        self.assertEqual(len(backups), 1)
        self.assertEqual(json.loads(backups[0].read_text()), orig)


class AllowlistFileTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = Path(self.tmp.name) / "sub" / "allowlist.json"
        self.patch = mock.patch.object(readonly, "CONFIG", self.cfg)
        self.patch.start()

    def tearDown(self):
        self.patch.stop()
        self.tmp.cleanup()

    def test_add_remove_and_permissions(self):
        self.assertIsNone(cli._read_allowlist())
        cli.cmd_allowlist(mock.Mock(all=False, add=[3, 1], remove=None))
        cli.cmd_allowlist(mock.Mock(all=False, add=[2], remove=[3]))
        self.assertEqual(cli._read_allowlist(), [1, 2])
        self.assertEqual(self.cfg.stat().st_mode & 0o777, 0o600)

    def test_empty_allowlist_is_valid(self):
        cli._write_allowlist([])
        self.assertEqual(readonly._allowlist(), set())

    def test_missing_allowlist_tells_what_to_run(self):
        with self.assertRaises(RuntimeError) as cm:
            readonly._allowlist()
        self.assertIn("telegram-mcp setup", str(cm.exception))


class RegisterTest(unittest.TestCase):
    def test_without_claude_prints_commands(self):
        with mock.patch.object(cli, "_claude", return_value=None), mock.patch("builtins.print") as p:
            self.assertFalse(cli.cmd_register(mock.Mock(scope="user")))
        printed = "\n".join(str(c.args[0]) for c in p.call_args_list)
        self.assertIn("claude mcp add --scope user telegram-send -- " + sys.executable + " -m telegram_mcp.send", printed)

    def test_with_claude_runs_remove_then_add(self):
        calls = []
        def fake_run(cmd, **kw):
            calls.append(cmd)
            return mock.Mock(returncode=0, stdout="", stderr="")
        with mock.patch.object(cli, "_claude", return_value="/bin/claude"), \
             mock.patch.object(cli.subprocess, "run", fake_run), mock.patch("builtins.print"):
            self.assertTrue(cli.cmd_register(mock.Mock(scope="user")))
        self.assertEqual(calls[0], ["/bin/claude", "mcp", "remove", "--scope", "user", "telegram-readonly"])
        self.assertEqual(calls[1], ["/bin/claude", "mcp", "add", "--scope", "user", "telegram-readonly", "--",
                                    sys.executable, "-m", "telegram_mcp.readonly"])
        self.assertEqual(len(calls), 4)


if __name__ == "__main__":
    unittest.main()
