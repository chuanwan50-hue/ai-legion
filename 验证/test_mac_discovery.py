"""Synthetic Mac installation and discovery tests. No accounts or real tools."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE / "源码/core"))
import clients, panel, native_hosts, desktop_link


@unittest.skipUnless(sys.platform == "darwin", "Mac installation")
class Discovery(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=HERE / "验证", prefix="用户 空格")
        self.addCleanup(temp.cleanup)
        self.user = Path(temp.name)
        self.data = self.user / "工坊数据"
        self.data.mkdir()
        self.enterContext(patch.dict(os.environ, {"HOME": str(self.data), "PATH": "",
                          "BEAVER_CLIENT_HOME": str(self.user)}, clear=True))
        self.enterContext(patch.object(native_hosts, "_extra_bin_candidates", return_value={}))
        original = Path.is_file
        self.enterContext(patch.object(Path, "is_file", lambda p: p.is_relative_to(self.user) and original(p)))

    def fake(self, name, x=True):
        path = self.user / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('#!/bin/sh\nexit 9\n')
        path.chmod(0o700 if x else 0o600)
        return path

    def test_empty_and_gui_only(self):
        self.fake("Applications/Claude.app/Contents/MacOS/Claude")
        self.assertEqual(panel.scan(), {})

    def test_all_and_recheck(self):
        paths = {k: self.fake(".local/bin/"+k) for k in clients.TOOLS}
        self.assertEqual(panel.scan(), {k:str(p) for k,p in paths.items()})
        paths["agy"].chmod(0o600)
        self.assertNotIn("agy", panel.scan())
        paths["agy"].chmod(0o700)
        self.assertIn("agy", panel.scan())

    def test_invalid(self):
        self.fake(".local/bin/agy", False)
        (self.user / ".local/bin/claude").symlink_to("gone")
        (self.user / ".local/bin/codebuddy").mkdir()
        self.fake(".local/bin/wrong")
        self.assertEqual(panel.scan(), {})

    def test_two_valid_entries(self):
        first = self.fake("bin/claude")
        self.fake(".npm-global/bin/claude")
        os.environ["PATH"] = str(first.parent)
        self.assertEqual(panel.scan(), {"claude":str(first)})

    def test_user_folders(self):
        cases = [".antigravity/antigravity/bin/agy", ".claude/local/claude",
                 ".npm-global/bin/codebuddy", ".nvm/current/bin/codebuddy",
                 ".volta/bin/claude", ".opencode/bin/opencode",
                 "Applications/ChatGPT.app/Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS/codex",
                 "Applications/Codex.app/Contents/Resources/codex"]
        for rel in cases:
            with self.subTest(rel=rel):
                p = self.fake(rel)
                self.assertEqual(native_hosts._detect_client(p.name), str(p))
                if p.name in clients.TOOLS:
                    self.assertEqual(panel.scan().get(p.name), str(p))
                p.chmod(0o600)

    def test_no_execution_or_model_access(self):
        self.fake(".antigravity/antigravity/bin/agy")
        with patch("subprocess.Popen", side_effect=AssertionError), patch.object(Path,"read_text",side_effect=AssertionError):
            self.assertIn("agy", panel.scan())
        self.assertEqual(Path.home(), self.data)

    def test_broken_unrelated_symlink(self):
        folder = self.data/"运行"
        folder.mkdir()
        (folder/"无关文件").symlink_to("missing")
        self.assertEqual(desktop_link.jobs(self.data), [])

    def test_damaged_archive(self):
        db = self.data/"运行/duo-000000000/workshop/legion.sqlite3"
        db.parent.mkdir(parents=True)
        db.write_bytes(b"invalid"*60)
        self.assertEqual(desktop_link.jobs(self.data), [])
        self.assertEqual(db.read_bytes(), b"invalid"*60)


if __name__ == "__main__":
    unittest.main()
