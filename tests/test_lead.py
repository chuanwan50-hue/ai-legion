"""Local-only checks for the managed lead and acceptance contract."""
import os
from unittest import TestCase
from unittest.mock import patch
import test_team as fixture

L, do = fixture.L, fixture.do


class Lead(TestCase):
    setUp = fixture.Team.setUp

    def host(self):
        with L.store() as team:
            return patch.dict(os.environ, LEGION_LAUNCH=team['leadLaunch'], CODEX_THREAD_ID='local-a')

    def plan(self):
        return do('create_project', title='包核对', parts=[dict(title='包', prompt='重算文件数')])['id']

    def test_full_lead_flow(self):
        with self.host(), patch.object(L.clients, 'confirm', return_value=True) as confirm:
            self.assertRaisesRegex(ValueError, 'guidance', self.plan)
            self.assertEqual(len(do('guidance')['groups']), 7)
            pid = self.plan()
            part = do('state')['projects'][0]['parts'][0]['id']
            confirm.assert_not_called()
            a = do('dispatch', project=pid, part=part, member=self.one, prompt='重算文件数')
            job = do('state')['jobs'][0]
            self.assertRaises(ValueError, do, 'assess', id=a['id'], decision='accept', evidence='核对', receipt='旧')
            do('assess', id=a['id'], decision='rework', evidence='缺文件数', receipt=job['receipt'])
            self.assertEqual(do('retry_preview', id=a['id'])['member'], self.one)
            self.assertEqual(confirm.call_count, 1)
            self.call.return_value = {'answer': '已逐包核对文件数'}
            b = do('dispatch_retry', id=a['id'])
            self.assertEqual(confirm.call_count, 2)
            j = do('state')['jobs'][0]
            self.assertEqual(b['id'], j['id'])
            self.assertEqual(j['retryOf'], a['id'])
            do('assess', id=b['id'], decision='accept', evidence='全部相符', receipt=j['receipt'])
            proj = do('state')['projects'][0]
            self.assertTrue(proj['ready'])
            kw = dict(id=pid, evidence='对照历史记录一致', deliverable='重新统计的数量如下')
            self.assertRaises(ValueError, do, 'accept_project', sources=[], **kw)
            do('accept_project', sources=proj['mergeSources'], **kw)
            done = do('state')['projects'][0]
            self.assertEqual(done['deliverableHash'], L.digest(kw['deliverable']))
            self.assertEqual(done['acceptedSources'], [dict(job=j['id'], receipt=j['receipt'])])
            self.assertEqual(confirm.call_count, 2)
            self.assertEqual(self.call.call_count, 2)

    def test_denied_roles_and_stale_guide(self):
        with self.host() as env:
            old = env['LEGION_LAUNCH']
            do('guidance')
            for op in ('run', 'rule', 'resolve', 'pause', 'select', 'restore', 'preview'):
                self.assertRaisesRegex(ValueError, '不能自行', do, op)
            with patch.dict(os.environ, LEGION_WORKER='1'):
                self.assertRaisesRegex(ValueError, '执行会话', self.plan)
            with patch.dict(os.environ, CODEX_THREAD_ID='local-b'):
                self.assertRaisesRegex(ValueError, 'guidance', self.plan)
        do('rule', id='lead', text='先核对验收条件', rev=do('settings')['rev'])
        with self.host():
            self.assertRaisesRegex(ValueError, 'guidance', self.plan)
            self.assertEqual(do('guidance')['groups'][0]['text'], '先核对验收条件')
            self.plan()
        do('select', role='lead', id=self.two)
        with patch.dict(os.environ, LEGION_LAUNCH=old, CODEX_THREAD_ID='local-a'):
            self.assertRaisesRegex(ValueError, '未绑定', self.plan)
            self.assertRaisesRegex(ValueError, '未绑定', do, 'guidance')
        self.call.assert_not_called()

    def test_cancel_authorization_discards_ticket(self):
        with self.host(), patch.object(L.clients, 'confirm', return_value=False):
            do('guidance')
            self.assertRaisesRegex(ValueError, '没有授权', do, 'dispatch', prompt='不要发送')
        with L.store() as d:
            self.assertFalse(d['tickets'])
            self.assertFalse(d['jobs'])
        self.call.assert_not_called()

    def test_intent_and_hard_limit(self):
        self.assertRaisesRegex(ValueError, '金额上限', do, 'preview', prompt='测试', budget='1元')
        self.assertRaisesRegex(ValueError, '对照', do, 'preview', prompt='测试', parallel=True)
        first = do('preview', prompt='同文', member=self.one)
        other = do('preview', prompt='同文', member=self.two, parallel=True)
        self.assertNotIn('同文多人对照', first['summary'])
        self.assertIn('同文多人对照', other['summary'])
        pid = self.plan()
        part = do('state')['projects'][0]['parts'][0]['id']
        self.assertRaisesRegex(ValueError, '对照', do, 'preview', project=pid, part=part,
                               member=self.one, parallel=True)
        self.call.assert_not_called()

    def test_old_deliverable_never_invented(self):
        self.plan()
        with L.store() as d:
            d['projects'][0]['evidence'] = '旧记录'
        proj = do('state')['projects'][0]
        self.assertEqual(proj['phase'], '已验收')
        self.assertNotIn('deliverable', proj)

    def test_replacement_is_linked_only_once(self):
        job = fixture.run(fixture.pre('复核原件', member=self.one))['id']
        order = dict(prompt='复核原件', member=self.two, replaceJob=job)
        self.assertRaises(ValueError, do, 'preview', **order)
        do('assess', id=job, decision='rework', evidence='缺一份')
        do('assess', id=job, decision='stop', evidence='停止旧任务')
        self.assertRaises(ValueError, do, 'preview', parallel=True, **order)
        tickets = [do('preview', **order)['ticket'] for _ in range(2)]
        fixture.run(tickets[0])
        self.assertRaises(ValueError, fixture.run, tickets[1])
        current, previous = do('state')['jobs'][:2]
        self.assertEqual(current['replaces'], job)
        self.assertEqual(previous['replacedBy'], current['id'])
        self.assertNotIn('已验收', [current['phase'], previous['phase']])
        self.assertEqual(self.call.call_count, 2)

    def test_015_upgrade_keeps_jobs_but_revokes_old_authority(self):
        job = fixture.run(fixture.pre('先前任务'))['id']
        key = fixture.pre('升级前预览')
        with L.store() as d:
            d['workshopVersion'] = 1
            old = d['leadLaunch']
        s = do('state')
        self.assertEqual(s['lead'], self.main)
        self.assertEqual(s['jobs'][0]['id'], job)
        self.assertEqual(s['jobs'][0]['answer'], '回执')
        self.assertRaises(ValueError, fixture.run, key)
        with patch.dict(os.environ, LEGION_LAUNCH=old, CODEX_THREAD_ID='old'):
            self.assertRaisesRegex(ValueError, '未绑定', do, 'guidance')

    def test_pause_or_change_during_approval_blocks_send(self):
        def change(_):
            with L.store() as d:
                L.setup_flow.invalidate(d)
            return True
        with self.host(), patch.object(L.clients, 'confirm', side_effect=change):
            do('guidance')
            self.assertRaisesRegex(ValueError, '重新预览', do, 'dispatch', prompt='旧确认')
        self.call.assert_not_called()

    def test_full_outbound_preview_and_native_checks(self):
        prompt = '检查' * 600 + '核对这一段末尾'
        preview = do('preview', member=self.one, prompt=prompt)
        result = fixture.run(preview['ticket'])
        self.assertTrue(preview['summary'].endswith(self.call.call_args.args[3]))
        self.assertIn('核对这一段末尾', preview['summary'])
        second = fixture.pre(prompt, member=self.two)
        self.assertRaisesRegex(ValueError, '相同工单', fixture.run, second)
        s = do('state')
        kw = dict(id=result['id'], decision='accept', evidence='已核查内容')
        self.assertRaisesRegex(ValueError, '回复版本', do, 'assess', receipt='old', **kw)
        self.assertRaisesRegex(ValueError, '分工已变化', do, 'assess', rev=s['rev']-1, **kw)
        self.assertEqual(self.call.call_count, 1)

    def test_restore_epoch_and_pending_handoff(self):
        snap = do('backup')
        do('select', role='lead', id=self.main)
        before = do('state')['leadEpoch']
        do('restore', id=snap['id'])
        self.assertGreater(do('state')['leadEpoch'], before)
        do('select', role='lead', id=self.main)
        job = fixture.run(fixture.pre('核查'))
        plan = self.plan()
        with self.host():
            guide = do('guidance')
            self.assertEqual(guide['pending'][0]['id'], job['id'])
            self.assertEqual(guide['plans'][0]['id'], plan)
            self.assertEqual(len(guide['plans'][0]['unsent']), 1)
            self.assertRaisesRegex(ValueError, '只交回文字', do, 'dispatch', prompt='测试', output='draft.md')

    def test_plan_newline_and_full_json(self):
        import io, json
        pid = self.plan()
        part = do('state')['projects'][0]['parts'][0]['id']
        self.assertTrue(do('preview', project=pid, part=part, prompt='重算文件数\n')['ticket'])
        request = dict(deliverable='中文'*32768)
        with patch.object(L.sys, 'stdin', io.StringIO(json.dumps(request))):
            self.assertEqual(L.read_request(), request)

    def test_long_confirmation_pages_preserve_every_character(self):
        import subprocess
        body = '一整行\n' * 72 + '很长的中文' * 19000 + '尾部'
        pages = list(L.clients.confirmation_pages(body))
        self.assertEqual(''.join(pages), body)
        self.assertTrue(all(len(page) <= 520 for page in pages))
        with patch.object(L.clients, 'WIN', False), patch.object(subprocess, 'run') as show:
            show.side_effect = [subprocess.CompletedProcess([], 0, '下一页\n'.encode()),
                                subprocess.CompletedProcess([], 0, '取消\n'.encode())]
            self.assertFalse(L.clients.confirm(body))
            self.assertEqual(show.call_count, 2)
