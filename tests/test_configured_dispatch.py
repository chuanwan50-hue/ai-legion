"""Regular dispatch uses the saved team. Exceptions still require a decision."""
from unittest import TestCase
from unittest.mock import patch
import os
import test_team as team

L,do=team.L,team.do


class ConfiguredDispatch(TestCase):
    setUp=team.Team.setUp

    def host(self):
        with L.store() as d:
            return patch.dict(os.environ,LEGION_LAUNCH=d['leadLaunch'],CODEX_THREAD_ID='qa')

    def test_assigned_client_subjobs_and_rework_skip_confirmation(self):
        do('select', role='prefer', id=self.main)
        with patch.object(L.clients,'WIN',False), self.host(), patch.object(L.clients,'confirm',return_value=False) as ask:
            do('guidance')
            a=do('dispatch',prompt='检查正文',member=self.main)
            job=do('state')['jobs'][0]
            do('assess',id=a['id'],decision='rework',evidence='补正',receipt=job['receipt'])
            do('dispatch_retry',id=a['id'])
            ask.assert_not_called()
            self.assertEqual(self.call.call_count,2)
            self.assertRaisesRegex(ValueError,'没有授权',do,'dispatch',prompt='换人',member=self.two)
            ask.assert_called_once()
            self.assertEqual(self.call.call_count,2)

    def test_local_only_or_adopted_and_no_new_billing(self):
        with patch.object(L.clients,'WIN',False):
            with L.store() as d:
                m=L.by(d,'members',self.one); s=L.by(d,'sources',self.s)
                t=dict(kind='work',output='',parallel=False,replaces='',retryOf='')
                s.update(kind='ollama',endpoint='http://127.0.0.1:11434')
                self.assertTrue(L.configured_dispatch(d,t,m,s))
                for key,val in [('output','folder'),('parallel',True),('replaces','id'),('kind','critic'),('kind','blind')]:
                    self.assertFalse(L.configured_dispatch(d,{**t,key:val},m,s))
                self.assertFalse(L.configured_dispatch(d,t,m,{**s,'kind':'openai'}))
                self.assertFalse(L.configured_dispatch(d,t,m,{**s,'endpoint':'https://remote.invalid'}))
                self.assertFalse(L.configured_dispatch(d,t,{**m,'model':'qwen:cloud'},s))
                self.assertFalse(L.configured_dispatch(d,t,m,{**s,'refreshBlocked':True}))
                d['prefer']=self.one
                for kind,model,expected in [('codebuddy','workbuddy/qwen',True),('codebuddy','other/relay',False),('agy','gemini-4',True),('codex','gpt',True),('claude','claude-2/opus',False)]:
                    self.assertEqual(L.configured_dispatch(d,t,{**m,'model':model},{**s,'kind':kind}),expected)

    def test_paused_and_limit_block_before_sending(self):
        do('select',role='prefer',id=self.main)
        with self.host():
            do('guidance')
            self.assertRaisesRegex(ValueError,'金额上限',do,'dispatch',prompt='限额',member=self.main,budget='1')
        do('pause',paused=True)
        with self.host():
            self.assertRaisesRegex(ValueError,'暂停',do,'dispatch',member=self.main,prompt='停')
        self.call.assert_not_called()
