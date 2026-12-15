"""Registered project, ordinary work and loss of access. All clients are fake."""
import json, os, sys, tempfile, unittest, time
from pathlib import Path
from unittest.mock import patch
import test_team as team
import chat_link as C

L,do=team.L,team.do

class ChatLink(unittest.TestCase):
    def setUp(self):
        team.Team.setUp(self)
        self.p=self.base/'中文 项目';self.p.mkdir();self.cfg=self.p/'.codex/config.toml'
        self.root=self.base/'配置';self.root.mkdir();self.user=self.root/'config.toml'
        self.env=patch.dict(os.environ,LEGION_PANEL_SESSION='test',CODEX_HOME=str(self.root),HOME=str(self.base));self.env.start();self.addCleanup(self.env.stop)
        inventory=patch.object(C,'inventory',side_effect=self.listing);inventory.start();self.addCleanup(inventory.stop)
        do('select',role='prefer',id=self.main)
        with L.store() as d:
            m=L.by(d,'members',self.one);m.update(model='gemini-fixture',family='gemini');s=L.by(d,'sources',m['source']);s['kind']='agy';d['prefer']=self.one
        do('select', role='lead', id=self.main, leadMode='desktop')
        self.trust()
    def trust(self):self.user.write_text('[projects.'+json.dumps(str(self.p),ensure_ascii=False)+']\ntrust_level = "trusted"\n')
    def listing(self,_):
        ent=C.config(C.read(self.cfg)).get('mcp_servers',{}).get(C.NAME)
        if ent:return dict(enabled=True,transport=ent)
    def on(self):
        res=do('chat_on',folder=str(self.p));self.assertTrue(res['registered']);self.assertFalse(res['verified']);self.key=self.listing(None)['transport']['args'][-1]
    def rpc(self,tool,sid='a',turn='one',full=True,**kw):
        meta=dict(threadId=sid)
        if full:meta.update(sessionId=sid,callId=turn+tool,**{'x-codex-turn-metadata':dict(thread_id=sid,session_id=sid,turn_id=turn)})
        return C.call(L,self.key,dict(name='workshop_'+tool,arguments=kw,_meta=meta))
    def allow(self):
        result=self.rpc('status');v=do('chat_state');self.assertEqual(v['code'],result['code']);self.assertTrue(do('chat_allow',code=v['code'],worker=v['worker'])['allowed'])
    def test_switching_modes_requires_new_chat_authorization(self):
        self.on();self.allow()
        do('select',role='lead',id=self.main,leadMode='cli')
        self.assertFalse(self.rpc('status')['canDispatch'])
        state=do('chat_state');self.assertFalse(state['allowed']);self.assertFalse(state['worker'])
        self.assertRaises(ValueError, do, 'chat_allow', code=state['code'], worker='old')
        do('select',role='lead',id=self.main)
        self.assertRaises(ValueError,self.rpc,'check',material='旧授权')
        self.allow();self.assertTrue(self.rpc('status')['canDispatch']);self.call.assert_not_called()
    def test_missing_trust_no_config_created(self):
        self.user.write_text('');self.assertRaisesRegex(ValueError,'信任',self.on);self.assertFalse(self.cfg.parent.exists());self.assertFalse(self.user.read_text())
    def test_preserve_bytes_and_user_additions(self):
        self.cfg.parent.mkdir();data=b'# old\r\n[other]\r\nx = 1';self.cfg.write_bytes(data);self.on();addition=b'\n[more]\ny=2\n';self.cfg.write_bytes(self.cfg.read_bytes()+addition);do('chat_off');self.assertEqual(self.cfg.read_bytes(),data+addition)
    def test_conflicts_and_broken_config_never_replaced(self):
        self.cfg.parent.mkdir()
        for data in [b'[mcp_servers.beaver_workshop]\ncommand="existing"',b'[bad']:
            self.cfg.write_bytes(data);self.assertRaises(ValueError,self.on);self.assertEqual(self.cfg.read_bytes(),data)
    def test_failed_registration_restores_missing_path(self):
        with patch.object(C,'inventory',return_value=None):self.assertRaises(ValueError,self.on)
        self.assertFalse(self.cfg.parent.exists());self.assertFalse(do('chat_state')['pending'])
    def test_no_implicit_approval_or_different_chat(self):
        self.on();v=self.rpc('status',full=False);self.assertRaises(ValueError,do,'chat_allow',worker=do('chat_state')['worker'],code=v['code']);self.assertRaises(ValueError,self.rpc,'check',material='文字');self.allow();self.assertRaises(ValueError,self.rpc,'check',sid='b',material='文字');self.assertRaises(ValueError,self.rpc,'status',sid='b');self.call.assert_not_called()
    def test_one_job_and_assessment(self):
        self.on();self.allow();j=self.rpc('check',material='例子');ref=dict(job=j['job'],receipt=j['receipt']);self.assertRaises(ValueError,self.rpc,'deliver',**ref);self.assertRaises(ValueError,self.rpc,'check',material='例子');self.assertRaises(ValueError,self.rpc,'assess',sid='b',decision='accept',evidence='说明',**ref);self.rpc('assess',decision='accept',evidence='已核对样本',**ref);self.assertEqual(self.rpc('deliver',**ref)['answer'],'回执');self.assertEqual(self.call.call_count,1);self.assertNotIn('chatLink',do('state'))
    def test_disconnect_resume_requires_new_consent(self):
        self.on();self.allow();old=self.key;do('chat_off');self.assertFalse(self.cfg.parent.exists());self.assertRaises(ValueError,self.rpc,'status');self.on();self.assertEqual(old,self.key);self.assertFalse(self.rpc('status')['canDispatch']);self.assertRaises(ValueError,self.rpc,'check',material='未授权');self.call.assert_not_called()
    def test_pause_and_resume_forget_old_approval(self):
        self.on();self.allow();do('pause',paused=True);self.assertRaises(ValueError,self.rpc,'status');do('pause',paused=False);self.assertFalse(self.rpc('status')['canDispatch']);self.assertRaises(ValueError,self.rpc,'check',material='旧授权')
    def test_loss_of_trust(self):
        self.on();self.allow();self.user.write_text('');self.assertFalse(do('chat_state')['verified']);self.assertRaises(ValueError,self.rpc,'check',material='旧授权');do('chat_off');self.assertFalse(self.cfg.exists())
    def test_moved_registration_denies_and_preserves(self):
        self.on();self.allow();tamper=self.cfg.read_bytes().replace(b'540',b'500');self.cfg.write_bytes(tamper);self.assertRaises(ValueError,do,'chat_off');self.assertRaises(ValueError,self.rpc,'status');self.assertEqual(self.cfg.read_bytes(),tamper);self.assertFalse(do('chat_state')['registered'])
    def test_foreign_owner_after_revoke(self):
        self.on();self.allow();j=self.rpc('check',material='例子');do('chat_revoke');code=self.rpc('status',sid='b')['code'];do('chat_allow',code=code,worker=do('chat_state')['worker']);self.assertRaises(ValueError,self.rpc,'assess',sid='b',job=j['job'],receipt=j['receipt'],decision='accept',evidence='不能领取原单')
    def test_no_write_outside_project(self):
        self.cfg.parent.symlink_to(self.root);self.assertRaises(ValueError,self.on);self.assertNotIn(C.NAME,self.user.read_text());self.assertRaises(ValueError,do,'chat_on',folder=str(self.base))


class PanelLifetime(unittest.TestCase):
    def test_stop_between_calls_even_if_codex_keeps_stdin_open(self):
        rd,wr=os.pipe()
        self.addCleanup(os.close,rd);self.addCleanup(os.close,wr)
        os.write(wr,b'{"id":1}\n{"id":2}\n')
        it=C.panel_messages(rd,os.getpid())
        self.assertEqual(json.loads(next(it)),{'id':1})
        self.assertEqual(json.loads(next(it)),{'id':2})
        with patch.object(os,'kill',side_effect=ProcessLookupError):
            self.assertRaises(StopIteration,next,it)
