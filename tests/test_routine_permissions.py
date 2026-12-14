"""The opt-in is scoped to one managed Antigravity lead, never a worker."""
import json
import os
import subprocess
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

import test_setup as fixture
from clients import call as worker_call

L, do = fixture.L, fixture.do


class RoutinePermissions(TestCase):
    setUp = fixture.Setup.setUp

    def agy(self):
        path = self.root / 'agy'
        path.touch(mode=0o700)
        self.tools[:] = [dict(kind='agy', path=str(path), name='反重力')]
        self.models[:] = ['gemini-4-neon-high']
        return do('plan', online=True)

    def quote(self, plan, flag):
        return do('quote', token=plan['token'], pick=plan['pick'],
                  locked=plan['locked'], routineOps=flag)

    def test_first_use_draft_and_cancel(self):
        p = self.agy()
        self.assertTrue(p['agyLead'] and p['routineOps'])
        self.assertIn('逐单确认', p['summary'])
        self.assertRaises(ValueError, self.quote, p, 'false')
        q = self.quote(p, False)
        self.assertRaises(ValueError, do, 'apply_plan', token=p['token'])
        self.assertNotIn('routineOps', do('state'))
        do('save_plan', token=q['token'])
        self.assertNotIn('routineOps', do('state'))
        self.assertFalse(do('plan', mode='draft', online=True)['routineOps'])
        L.clients.activate.assert_not_called()
        L.clients.call.assert_not_called()

    def test_apply_switch_and_rebind(self):
        p = self.agy()
        do('apply_plan', token=p['token'])
        self.assertIs(L.clients.activate.call_args.args[-1], True)
        self.assertTrue(do('state')['routineOps'])
        with L.store() as d:
            old = d['leadLaunch']
        q = self.quote(do('plan', mode='manual'), False)
        self.assertIn('另启动', q['summary'])
        do('apply_plan', token=q['token'])
        self.assertFalse(do('state')['routineOps'])
        self.assertIs(L.clients.activate.call_args.args[-1], False)
        with L.store() as d:
            self.assertNotEqual(d['leadLaunch'], old)
        self.assertFalse(do('plan', reset=True)['routineOps'])
        do('select', role='lead', id=do('state')['lead'])
        self.assertIs(L.clients.activate.call_args.args[-1], False)

    def test_failed_activation_does_not_enable(self):
        p = self.quote(self.agy(), False)
        do('apply_plan', token=p['token'])
        L.clients.activate.side_effect = OSError()
        q = self.quote(do('plan'), True)
        self.assertRaises(ValueError, do, 'apply_plan', token=q['token'])
        self.assertFalse(do('state')['routineOps'])

    def test_non_agy_never_receives_permission(self):
        p = do('plan')
        self.assertFalse(p['agyLead'])
        do('apply_plan', token=p['token'])
        self.assertIs(L.clients.activate.call_args.args[-1], False)
        self.assertNotIn('routineOps', do('state'))
        for kind in ('claude', 'codebuddy', 'codex'):
            self.assertNotIn('--settings', L.clients.lead_start(kind, self.root, True))

    def test_allow_only_bundled_management_verbs(self):
        entry = self.root / 'legion-open'
        entry.touch(mode=0o700)
        with patch.object(L.clients, 'bundled_entry', return_value=entry):
            flags = L.clients.lead_start('agy', self.root, True)
            self.assertEqual(flags[0], '--settings')
            permissions = json.loads(flags[1])
            self.assertEqual(permissions, {'permissions': {'allow': [
                f'command({entry} {verb})' for verb in
                ('guidance', 'state', 'create_project', 'assess', 'accept_project')
            ]}})
            self.assertEqual(L.clients.lead_start('agy', self.root, False), [])
            other = self.root / 'other'
            other.touch()
            with patch.dict(os.environ, LEGION_BIN=str(other)):
                self.assertEqual(L.clients.lead_start('agy', self.root, True), [])
            entry.unlink()
            entry.symlink_to(other)
            self.assertFalse(L.clients.routine_settings(entry))

    def test_unsafe_install_path_falls_back(self):
        for name in ('file*', 'other)', 'test\nfolder', 'other;dir'):
            path = self.root / name
            path.touch()
            with patch.object(L.clients, 'bundled_entry', return_value=path):
                self.assertEqual(L.clients.routine_settings(path), [])

    def test_spaces_and_windows_keep_both_tokens(self):
        path = self.root / '中文 path' / 'legion-open.cmd'
        path.parent.mkdir()
        path.touch()
        with patch.object(L.clients, 'WIN', True), patch.object(L.clients, 'bundled_entry', return_value=path):
            settings = json.loads(L.clients.routine_settings(path)[1])
            for item in settings['permissions']['allow']:
                self.assertEqual(item.count(' '), 1)
                self.assertNotIn('*', item)
                self.assertIn(r'\x20', item)
                self.assertNotIn('dispatch', item)

    def test_no_settings_on_worker_or_short_test(self):
        with patch.object(L.clients, 'model_option', return_value='gemini-4-neon-high'), \
             patch.object(subprocess, 'Popen', side_effect=RuntimeError('captured')) as launch:
            for probe in (True, False):
                self.assertRaises(RuntimeError, worker_call, 'agy', '/test/agy',
                                  'gemini-4-neon-high', 'local', probe=probe)
                cmd = launch.call_args.args[0]
                data = json.loads(cmd[cmd.index('--settings') + 1])
                self.assertEqual(data['permissions']['allow'], [])
                self.assertIn('command(*)', data['permissions']['deny'])
