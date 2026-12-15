"""New local profiles and pause boundaries. No real clients or credentials."""
import json, os, sys, unittest, tempfile, threading
from pathlib import Path
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
import test_team as team

L,do=team.L,team.do

class FirstRun(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(prefix='空白用户 ');self.addCleanup(tmp.cleanup)
        self.home=Path(tmp.name);self.bin=self.home/'bin';self.bin.mkdir();self.tools=[]
        for ctx in (patch.dict(os.environ, HOME=tmp.name, LEGION_HOME=str(self.home/'team')),
                    patch.object(L.clients,'paths',return_value=[self.bin]),
                    patch.object(L.clients,'scan',return_value=self.tools),
                    patch.object(L.clients,'call',side_effect=AssertionError('unexpected model request')),
                    patch.object(L.clients,'activate',side_effect=AssertionError('unexpected terminal'))):
            ctx.start();self.addCleanup(ctx.stop)
    def tool(self,kind):
        path=self.bin/kind;path.touch(mode=0o700);self.tools.append(dict(kind=kind,path=str(path),name=kind))
    def test_codex_only_needs_worker(self):
        self.tool('codex');p=self.home/'.codex/models_cache.json';p.parent.mkdir();p.write_text(json.dumps({'models':[{'slug':'gpt-test'}]}))
        plan=do('plan');self.assertFalse(any(plan['pick']));self.assertIn('成员管理',plan['summary']);self.assertIn('Codex',plan['summary']);self.assertIn('手动',plan['summary']);self.assertEqual(plan['items'][0]['selectable'],not L.clients.WIN);self.assertRaises(ValueError,do,'apply_plan',token=plan['token'])
    def test_codex_without_cache(self):
        self.tool('codex');p=do('plan');self.assertEqual(p['items'],[]);self.assertIn('Codex',p['summary']);self.assertIn('手动添加',p['summary'])
    def test_corrupt_list_repaired_after_rescan(self):
        self.tool('codebuddy');p=self.home/'.codebuddy/models.json';p.parent.mkdir();p.write_text('{')
        first=do('plan');self.assertFalse(first['items']);self.assertIn('重新扫描',first['summary'])
        p.write_text('[{"id":"workbuddy/qwen"}]');second=do('plan');self.assertTrue(all(second['pick']));self.assertRaises(ValueError,do,'apply_plan',token=first['token'])
    def test_online_read_not_promised_for_unknown_path(self):
        self.tool('agy');other=self.home/'unknown';other.mkdir();exe=other/'agy';exe.touch(mode=0o700);self.tools[0]['path']=str(exe)
        p=do('plan');self.assertNotIn('同时查询在线名单',p['summary']);self.assertIn('手动添加',p['summary'])
    def test_no_local_tools(self):
        p=do('plan');self.assertIn('未找到',p['summary']);self.assertIn('重新扫描',p['summary']);self.assertFalse(any(p['pick']))
    def test_agy_offline(self):
        self.tool('agy');p=do('plan');self.assertFalse(any(p['pick']));self.assertIn('在线',p['summary']);self.assertIn('反重力',p['summary'])
    def test_broken_cache_does_not_hide_valid_models(self):
        self.tool('codebuddy');self.tool('codex');p=self.home/'.codex/models_cache.json';p.parent.mkdir();p.write_text(json.dumps({'models':[None,{'slug':'gpt-test'},{'slug':'gpt-hidden','visibility':'hide'}]}));q=self.home/'.codebuddy/models.json';q.parent.mkdir();q.write_text('{')
        config=do('plan');self.assertEqual([x['model'] for x in config['items']],['gpt-test']);self.assertTrue(any('读取失败' in x for x in config['notes']))
    def test_disabled_draft_cannot_be_adopted(self):
        self.tool('codebuddy');p=self.home/'.codebuddy/models.json';p.parent.mkdir();p.write_text('[{"id":"workbuddy/qwen"}]');plan=do('plan');do('save_plan',token=plan['token']);p.write_text('[{"id":"workbuddy/qwen","enabled":false}]');draft=do('plan',mode='draft');self.assertFalse(any(draft['pick']));self.assertTrue(do('settings')['draft']);self.assertRaises(ValueError,do,'apply_plan',token=draft['token'])

class ExitBoundary(unittest.TestCase):
    setUp=team.Team.setUp
    def test_running_job_finishes_others_wait_for_manual_resume(self):
        ready=threading.Event();release=threading.Event()
        def slow(*args,**kwargs):
            ready.set();self.assertTrue(release.wait(5));return {'answer':'原单完成'}
        self.call.side_effect=slow;first=team.pre('原单',member=self.one);pending=team.pre('待确认',member=self.two)
        with ThreadPoolExecutor(1) as pool:
            task=pool.submit(team.run,first)
            try:
                self.assertTrue(ready.wait(3));do('pause',paused=True)
                self.assertTrue(do('settings')['paused']);self.assertRaises(ValueError,team.run,pending);self.assertRaises(ValueError,team.pre,'新单')
            finally:release.set()
            self.assertEqual(task.result(timeout=3)['answer'],'原单完成')
        self.assertEqual(self.call.call_count,1);self.assertTrue(do('state')['paused']);do('pause',paused=False);self.assertRaises(ValueError,team.run,pending);self.assertEqual(self.call.call_count,1);self.assertTrue(team.pre('手动恢复后的新单'))
