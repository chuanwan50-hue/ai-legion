"""Offline regression tests for the single-dispatch approval contract."""
import os
from unittest import TestCase
from unittest.mock import patch
import test_team as team

L, do = team.L, team.do


class ApprovalContract(TestCase):
    setUp = team.Team.setUp

    def test_single_card_shows_destination_full_payload_and_no_price_guarantee(self):
        text = '字' * 1600 + '最后一行不能漏'
        p = do('preview', member=self.one, prompt=text)
        self.assertIn(p['ticket'][:8], p['summary'])
        self.assertIn('具体账号', p['summary'])
        self.assertIn('金额', p['summary'])
        self.assertIn('x/deepseek-v4', p['summary'])
        team.run(p['ticket'])
        message = self.call.call_args.args[3]
        self.assertIn(f'实际发送共 {len(message)} 字', p['summary'])
        self.assertTrue(p['summary'].endswith(message))
        self.assertTrue(message.endswith(text))

    def test_mutations_fail_closed(self):
        for k in ('prompt', 'source', 'model', 'expires', 'rules', 'output'):
            with self.subTest(field=k):
                ticket = team.pre('只发原稿', member=self.one)
                with L.store() as d:
                    t = d['tickets'][-1]
                    if k == 'source':
                        L.by(d, 'sources', self.s)['endpoint'] += '-edited'
                    elif k == 'model':
                        L.by(d, 'members', self.one)['model'] += '-changed'
                    elif k == 'expires':
                        t['expires'] += 600
                    elif k == 'rules':
                        d.setdefault('rules', {})['work'] = '改变随单规则'
                    else:
                        t[k] += '改动'
                with self.assertRaisesRegex(ValueError, '重新预览'):
                    team.run(ticket)
        self.call.assert_not_called()

    def test_panel_restart_and_explicit_decline(self):
        with patch.dict(os.environ, LEGION_PANEL_SESSION='original'):
            first = team.pre('未发')
            second = team.pre('取消')
            do('discard_preview', ticket=second)
            self.assertRaises(ValueError, team.run, second)
        with patch.dict(os.environ, LEGION_PANEL_SESSION='restart'):
            self.assertRaises(ValueError, team.run, first)
        self.call.assert_not_called()

    def test_expiry_and_pause_resume(self):
        p = team.pre('过期')
        with patch.object(L.time, 'time', return_value=L.time.time() + 301):
            self.assertRaises(ValueError, team.run, p)
        p = team.pre('旧授权')
        do('pause', paused=True)
        do('pause', paused=False)
        self.assertRaises(ValueError, team.run, p)
        self.call.assert_not_called()

    def test_three_similar_jobs_cannot_cross_or_replay(self):
        ids = [team.pre('核对相似文本末尾' + i, member=self.one) for i in '甲乙丙']
        do('discard_preview', ticket=ids[1])
        team.run(ids[2])
        self.assertRaises(ValueError, team.run, ids[1])
        team.run(ids[0])
        self.assertRaises(ValueError, team.run, ids[2])
        self.assertEqual([c.args[3][-1] for c in self.call.call_args_list], ['丙', '甲'])

    def test_denied_save_recovers_locally_without_redelivery(self):
        from pathlib import Path
        dest = self.base / '桌面'
        dest.mkdir()
        ticket = team.pre('本地另存', folder=str(dest), output='留稿.md')
        with patch.object(Path, 'open', side_effect=PermissionError('拒绝')):
            self.assertRaisesRegex(ValueError, '未写入', team.run, ticket)
        j = do('state')['jobs'][0]
        self.assertTrue(j['savePending'])
        self.assertNotIn('unsavedReply', j)
        with patch.dict(os.environ, LEGION_LAUNCH='test'):
            self.assertRaises(ValueError, do, 'save_reply', id=j['id'])
        (dest / '留稿.md').write_text('旧文件')
        self.assertRaisesRegex(ValueError, '未覆盖', do, 'save_reply', id=j['id'])
        self.assertEqual((dest / '留稿.md').read_text(), '旧文件')
        do('save_reply', id=j['id'], folder=str(self.base.resolve()))
        self.assertEqual((self.base / '留稿.md').read_text(), '回执')
        self.assertRaises(ValueError, do, 'save_reply', id=j['id'])
        self.assertEqual(do('state')['jobs'][0]['phase'], '待验收')
        self.assertEqual(self.call.call_count, 1)

    def test_pause_while_loading_api_key_is_not_sent(self):
        with L.store() as d:
            s = L.by(d, 'sources', self.s)
            s.update(kind='openai', name='测试接口', endpoint='http://localhost:45678/v1')
        p = do('preview', prompt='不可重发', member=self.one)
        self.assertIn('按量扣费', p['summary'])
        def pause_during_unlock(_):
            do('pause', paused=True)
            do('pause', paused=False)
            return ''
        with patch.object(L, 'read_key', side_effect=pause_during_unlock), \
             patch.object(L.network(), 'complete') as send:
            self.assertRaisesRegex(ValueError, '重新预览', team.run, p['ticket'])
            send.assert_not_called()
        self.assertFalse(do('state')['jobs'])
