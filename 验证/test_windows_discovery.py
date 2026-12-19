"""Offline Win32 search order with synthetic files, no external commands."""
from pathlib import Path
import tempfile, sys, os, unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'源码/core'))
import clients

class WindowsDiscovery(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(dir=Path(__file__).parent,prefix='用户 空格')
        self.addCleanup(tmp.cleanup)
        self.a=Path(tmp.name)/'first'
        self.b=self.a.parent/'second'
        self.a.mkdir()
        self.b.mkdir()
        self.enterContext(patch.object(clients,'WIN',True))
        self.enterContext(patch.object(clients,'paths',return_value=[]))
        self.enterContext(patch.dict(os.environ,{'PATH':os.pathsep.join([str(self.a),str(self.b)])}))
    def fake(self,p):
        p.write_bytes(b'MZ');p.chmod(0o700)
    def test_script_does_not_hide_exe(self):
        self.fake(self.a/'claude.cmd')
        self.fake(self.b/'claude.exe')
        self.assertEqual(clients.search('claude'),str(self.b/'claude.exe'))
    def test_cmd_only(self):
        self.fake(self.a/'codebuddy.cmd')
        self.assertFalse(clients.search('codebuddy'))
    def test_directory(self):
        (self.a/'agy.exe').mkdir()
        self.assertFalse(clients.search('agy'))
    def test_first_exe(self):
        for folder in [self.a,self.b]:self.fake(folder/'codex.exe')
        self.assertEqual(clients.search('codex'),str(self.a/'codex.exe'))
