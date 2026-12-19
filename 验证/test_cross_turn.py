"""Run using only synthetic data. No traffic is sent."""
from pathlib import Path
import json, sqlite3, tempfile, time, unittest,sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'源码/core'))
from test_credential_ref import make_team
import beaver_live as live, beaver_register as reg, onboarding, panel, responsibility
import legion as L


class Conversation(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(dir=Path(__file__).parent)
        self.addCleanup(self.tmp.cleanup)
        home=Path(self.tmp.name).resolve()
        ctx=L.use_home(home);ctx.__enter__();self.addCleanup(ctx.__exit__,None,None,None)
        f=home/'fixture';f.write_text('unit')
        t=make_team(agy_enabled=True)
        conns={k:dict(family=fam,source=k,models=onboarding.slots(t,i),remaining=None,allow_unknown=True,limit=1,url='https://example.invalid/v1/chat/completions') for i,(k,fam) in enumerate([('codex','gpt'),('agy','gemini')])}
        self.g=dict(id='trial',expires=time.time()+500,installed=str(f),sha=reg.digest(f.read_bytes()),projects={str(home):dict(identity=reg.identity(home),scope='marked',handoff=False)},lead=dict(kind='codebuddy',family='deepseek',provider='fixture',model='deepseek-v4'),allow_rules=True,flags=t['flags'],manual=True,connections=conns,used=0,calls=5,old='none')
        self.d=dict(rev=1,beaverGrant=self.g,panelActive=t,paused=False,panelBook=0)
        self.db=sqlite3.connect(':memory:');self.addCleanup(self.db.close)
        self.x=dict(grant='trial',project=str(home),model='fixture/deepseek-v4',sid='alpha',rev=1,instance='fixture',turn='a',cid='call',text='可发：写一份书市文案',args=dict(action='work',parts=[dict(slot=0,lines=[1])]))
    def run_step(self):
        return live.reserve(self.d,self.db,self.x)
    def write(self):
        j,r,_=self.run_step()[0];self.assertEqual(r['family'],'gpt')
        self.assertEqual(r['_slot'],0)
        j.update(status='accepted',reply=dict(text='周日举办书市'))
        live.put(self.db,j)
        self.assertEqual(self.run_step()[0]['id'],j['id'])
        self.assertEqual(self.g['used'],1)
        self.x.update(turn='b',text='可发：请独立评审上轮 GPT 的作品：周日举办书市',args=dict(action='work',parts=[dict(slot=3,lines=[1])]))
        return j
    def test_cross_turn(self):
        j=self.write()
        r=self.run_step()[0];self.assertEqual(r[1]['family'],'gemini')
        self.assertEqual(r[1]['_slot'],3)
        self.assertIn('gpt',r[0]['authors'])
    def test_same_family(self):
        self.write();self.g['connections'].pop('agy')
        with self.assertRaisesRegex(ValueError,'回避'):self.run_step()
        self.assertEqual(self.g['used'],1)
    def test_unknown(self):
        self.write();self.x['text']='可发：评审这份无来源的新稿'
        with self.assertRaisesRegex(ValueError,'作者'):self.run_step()
    def test_other_chat(self):
        j=self.write();self.x['sid']='beta';self.x['args']['parts'][0]['source_jobs']=[j['id']]
        with self.assertRaisesRegex(ValueError,'作者'):self.run_step()
    def test_changed_book(self):
        self.g['bookKey']=responsibility.book_key(panel.read_book(self.d))
        self.x['guide']=True
        self.assertIn('先弄清要做什么',json.loads(self.run_step())['guide'])
        (L.home()/'分享版.md').write_text('修改后的手册')
        with self.assertRaisesRegex(ValueError,'手册来源'):self.run_step()
    def test_advisory_is_optional_and_private(self):
        msg='请找一位帮手核对术语'
        for i in ('a','b'):
            self.assertEqual(responsibility.reminder(self.d,self.db,'A',i,msg),'')
        self.d['coverageHints']=True
        self.assertFalse(responsibility.reminder(self.d,self.db,'A','a',msg))
        self.assertFalse(responsibility.reminder(self.d,self.db,'B','b','现在呢'))
        self.assertIn('没查到',responsibility.reminder(self.d,self.db,'A','b','核完了吗'))
        self.assertFalse(responsibility.reminder(self.d,self.db,'A','c','核完了吗'))
        self.assertNotIn(msg,str(self.d))
        self.assertEqual(self.g['used'],0)
    def test_brief(self):
        j=self.write()
        self.x['guide']=True
        self.assertIn(j['id'],json.loads(self.run_step())['guide'])
        self.x['sid']='beta'
        self.assertNotIn(j['id'],json.loads(self.run_step())['guide'])
        self.assertEqual(self.g['used'],1)


if __name__=='__main__':unittest.main()
