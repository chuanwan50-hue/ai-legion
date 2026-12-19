"""Offline tests for first launch. No real user configuration or installers."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parents[1]


@unittest.skipUnless(sys.platform == "darwin", "Mac startup")
class Startup(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(dir=HERE / "验证")
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name)
        self.data = self.base / "工坊数据"

    def ask(self, root):
        env = dict(HOME=str(root), TMPDIR=str(root), BEAVER_DATA=str(root),
                   PATH="/usr/bin:/bin", LANG="en_US.UTF-8")
        out = subprocess.check_output(
            [sys.executable, "-IB", HERE/"源码/core/panel.py"], env=env,
            input=b'{"id":17,"op":"state"}')
        reply = json.loads(out)
        self.assertEqual(reply["id"], 17, reply.get("error"))
        return reply

    def test_unwritable(self):
        if os.geteuid() == 0:
            self.skipTest("root can write to read-only directories")
        self.base.chmod(0o555)
        try:
            reply = self.ask(self.data)
            self.assertFalse(reply["ok"])
            self.assertIn("写入", reply["error"])
        finally:
            self.base.chmod(0o700)

    def test_blocked_by_file(self):
        self.data.write_text("keep")
        self.assertIn("同名", self.ask(self.data)["error"])
        self.assertEqual(self.data.read_text(), "keep")

    def test_link_and_bad_directory(self):
        self.data.symlink_to(self.base / "absent")
        for root in [self.data, self.base / "other"]:
            self.assertFalse(self.ask(root)["ok"])
        self.assertFalse((self.base/"absent").exists())

    def test_linked_database(self):
        self.data.mkdir()
        path = self.data / "legion.sqlite3"
        path.symlink_to(self.base / "absent")
        self.assertIn("数据库路径异常", self.ask(self.data)["error"])
        self.assertFalse((self.base/"absent").exists())

    def test_read_only_existing_store(self):
        if os.geteuid() == 0:
            self.skipTest("root can write to read-only files")
        self.assertTrue(self.ask(self.data)["ok"])
        db = self.data / "legion.sqlite3"
        before = db.read_bytes()
        for path,mode in [(db,0o400),(self.data,0o500)]:
            old = path.stat().st_mode
            path.chmod(mode)
            try:
                reply = self.ask(self.data)
                self.assertFalse(reply["ok"])
                self.assertIn("只读", reply["error"])
                self.assertEqual(db.read_bytes(), before)
            finally:
                path.chmod(old)

    def test_restart(self):
        first = self.ask(self.data)
        self.assertTrue(first["ok"], first.get("error"))
        db = self.data / "legion.sqlite3"
        inode = db.stat().st_ino
        self.assertTrue(self.ask(self.data)["ok"])
        self.assertEqual(inode, db.stat().st_ino)


if __name__ == "__main__":
    unittest.main()
