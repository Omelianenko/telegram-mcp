"""Offline tests for send_server.send_files: a fake Telegram client, no network, nothing is sent.

Run: python -m unittest discover -s tests -v
"""
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from telegram_mcp import readonly as server
from telegram_mcp import send as send_server
from mcp.server.mcpserver.exceptions import ToolError

CHAT = 111
OTHER = 222


class FakeClient:
    def __init__(self):
        self.calls = []
        self._next = 100

    async def send_file(self, ent, file, caption="", force_document=False):
        self.calls.append({"ent": ent, "file": file, "caption": caption, "force_document": force_document})
        n = len(file) if isinstance(file, list) else 1
        msgs = [SimpleNamespace(id=self._next + i) for i in range(n)]
        self._next += n
        return msgs if isinstance(file, list) else msgs[0]


class SendFilesTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()
        self.client = FakeClient()
        self.patches = [
            mock.patch.object(send_server, "SEND_ROOT", self.root),
            mock.patch.object(send_server, "_get_client", self._client),
            mock.patch.dict(server._chats, {CHAT: ("Saved Messages", "ME")}, clear=True),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        self.tmp.cleanup()

    async def _client(self):
        return self.client

    def make(self, rel, size=1000):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b"x" * size)
        return str(p)

    async def send(self, paths, caption="", chat=CHAT):
        return await send_server.send_files(chat, paths, caption)

    async def refused(self, paths, needle, caption="", chat=CHAT):
        with self.assertRaises(ToolError) as cm:
            await self.send(paths, caption, chat)
        self.assertIn(needle, str(cm.exception))
        self.assertEqual(self.client.calls, [], "nothing may be sent when a check fails")

    async def test_ten_photos_one_album_with_caption(self):
        paths = [self.make(f"flat/{i:02d}.jpg") for i in range(1, 11)]
        out = await self.send(paths, "Flat")
        self.assertEqual(len(self.client.calls), 1)
        call = self.client.calls[0]
        self.assertEqual(call["file"], paths)
        self.assertEqual(call["caption"], "Flat")
        self.assertFalse(call["force_document"])
        self.assertEqual(call["ent"], "ME")
        self.assertIn("10 photo(s) (album)", out)

    async def test_single_photo_not_album(self):
        p = self.make("a.png")
        await self.send([p])
        self.assertEqual(self.client.calls[0]["file"], p)

    async def test_photos_then_documents_caption_once(self):
        a, b, d = self.make("a.jpg"), self.make("b.webp"), self.make("c.pdf")
        out = await self.send([d, a, b], "hi")
        self.assertEqual(len(self.client.calls), 2)
        self.assertEqual(self.client.calls[0]["file"], [a, b])
        self.assertEqual(self.client.calls[0]["caption"], "hi")
        self.assertEqual(self.client.calls[1]["file"], d)
        self.assertTrue(self.client.calls[1]["force_document"])
        self.assertEqual(self.client.calls[1]["caption"], "")
        self.assertIn("1 document(s)", out)

    async def test_big_image_goes_as_document(self):
        p = self.make("big.jpg", send_server.MAX_PHOTO_BYTES + 1)
        await self.send([p])
        self.assertTrue(self.client.calls[0]["force_document"])

    async def test_tilde_path_expands(self):
        p = self.make("t.jpg")
        with mock.patch.dict(os.environ, {"HOME": str(self.root)}):
            await self.send(["~/t.jpg"])
        self.assertEqual(self.client.calls[0]["file"], p)

    async def test_chat_not_allowlisted(self):
        await self.refused([self.make("a.jpg")], "not in the allowlist", chat=OTHER)

    async def test_missing_file(self):
        await self.refused([str(self.root / "nope.jpg")], "File not found")

    async def test_url_refused(self):
        await self.refused(["https://example.com/a.jpg"], "not URLs")
        await self.refused(["file:///etc/hosts"], "not URLs")

    async def test_relative_and_dotdot_refused(self):
        self.make("a.jpg")
        await self.refused(["a.jpg"], "absolute path")
        await self.refused([str(self.root / "x" / ".." / "a.jpg")], "absolute path")

    async def test_outside_root_refused(self):
        with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as f:
            f.write(b"x")
        try:
            await self.refused([f.name], "Only files under")
        finally:
            os.unlink(f.name)

    async def test_symlink_out_of_root_refused(self):
        with tempfile.TemporaryDirectory() as other:
            target = Path(other) / "secret.pdf"
            target.write_bytes(b"x")
            link = self.root / "link.pdf"
            link.symlink_to(target)
            await self.refused([str(link)], "Only files under")

    async def test_hidden_folder_and_file_refused(self):
        await self.refused([self.make(".ssh/id.txt")], "hidden")
        await self.refused([self.make(".env.txt")], "hidden")

    async def test_symlink_into_hidden_refused(self):
        target = self.make(".config/x.pdf")
        link = self.root / "x.pdf"
        link.symlink_to(target)
        await self.refused([str(link)], "hidden")

    async def test_directory_refused(self):
        (self.root / "dir.jpg").mkdir()
        await self.refused([str(self.root / "dir.jpg")], "Not a regular file")

    async def test_bad_extension_refused(self):
        await self.refused([self.make("a.sh")], "not allowed")
        await self.refused([self.make("noext")], "not allowed")

    async def test_too_many_files(self):
        paths = [self.make(f"{i}.jpg") for i in range(send_server.MAX_FILES + 1)]
        await self.refused(paths, "over the 10 limit")

    async def test_empty_list_and_duplicates(self):
        await self.refused([], "No files")
        p = self.make("a.jpg")
        await self.refused([p, p], "twice")

    async def test_size_limits(self):
        await self.refused([self.make("empty.jpg", 0)], "empty")
        with mock.patch.object(send_server, "MAX_FILE_BYTES", 500):
            await self.refused([self.make("a.pdf", 501)], "over the 500 limit")
        with mock.patch.object(send_server, "MAX_TOTAL_BYTES", 1500):
            await self.refused([self.make("b.jpg"), self.make("c.jpg")], "total")

    async def test_caption_limit(self):
        await self.refused([self.make("a.jpg")], "Caption", caption="x" * (send_server.MAX_CAPTION + 1))

    async def test_one_bad_file_blocks_all(self):
        good = [self.make(f"{i}.jpg") for i in range(3)]
        await self.refused(good + [str(self.root / "missing.jpg")], "File not found")


if __name__ == "__main__":
    unittest.main()
