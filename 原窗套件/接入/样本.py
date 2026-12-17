"""本地离线模拟器的自造只读工具。元数据取自独立原生基线，不进入工坊请求。"""
from native import require
import uuid
QUESTION='请查一下我的本地书架。'
SHELF=dict(type='function',function=dict(name='shelf_lookup',description='Offline shelf verification tool accepting empty arguments.',parameters=dict(type='object',properties={},additionalProperties=False)))
def native_tools(tools,expected,personal):
    require(isinstance(tools,list),'缺少原生工具')
    want=expected+([SHELF] if personal else [])
    require(len(tools)==len(want) and all(tools.count(t)==1 for t in want),'本轮工具不全或变更')
def lookup(current,proof,sysmsg):
    require(not proof['source'] and not current['receipts'] and proof['text']==QUESTION,'仅限自造独立查询')
    if not current['history']:
        msg=dict(role='assistant',tool_calls=[dict(type='function',id='call_'+uuid.uuid4().hex,function=dict(name='shelf_lookup',arguments='{}'))])
        current['history'].append((msg,'SHELF_OK_732'))
        return msg
    require(len(current['history'])==1 and current['history'][0][1]=='SHELF_OK_732','书架回件错误')
    label=sysmsg.split('回答开头用「')[1].split('」')[0] if '回答开头用「' in sysmsg else ''
    current['ended']=True
    text=current['history'][0][1]
    if '书架查询结果用全角方括号。' in sysmsg:text='［'+text+'］'
    if '书架查询结果用圆括号。' in sysmsg:text='('+text+')'
    return dict(role='assistant',content=(label+' '+text).strip())
