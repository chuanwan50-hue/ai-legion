"""隔离试验。首配基准只读。重开时接受有限的非授权类变化，运行中不热换。"""
from hashlib import sha256
from pathlib import Path
import re
from native import parse,require
from entry import files
def read(p):
    require(p.resolve()==p and p.is_file() and p.stat().st_nlink==1 and p.stat().st_size<=1024*1024,'个人配置文件不可核对')
    return p.read_bytes()
def fingerprint(raw):return sha256(raw).hexdigest()
def assets(r):
    cfg,work,manual=files(r)
    return [cfg.parent/'plum.mjs',cfg.parent/'shelf.py',work,manual,r/'tools.json',r/'before.json']
def marks(r):
    return {p.name:fingerprint(read(p)) for p in assets(r)}
def validate_sample(r,spec,raw,hold=None):
    from allowed_edits import check
    cfg,work,manual=files(r)
    original=spec['snapshot'].encode()
    require(fingerprint(original)==spec['config'],'首配原件变化')
    base=parse(original)
    current=parse(raw)
    extra=cfg.parent/'书架格式.md'
    if 'beaver' not in base['mcp']:
        require('beaver' not in current['mcp'],'已停用的入口有变')
        # 停工坊、仅手册的基准同样严格比较其他字段。
        base['mcp']['beaver']=current['mcp']['beaver']=None
    if hold is not None:
        from permission_diff import describe
        from 冲突 import PERM
        diff=describe(base['permission'],current.get('permission'))
        require(all(k in PERM for k in diff),'其他权限变化')
        if diff:
            hold.extend(diff)
            # 此处只隔离已识别的收紧项，再核其余完整配置。绝不写回。
            current=dict(current,permission=base['permission'])
    check(base,current,str(extra))
    require(marks(r)==spec['pinned'],'插件、工具或已采用文件有变')
    # 不猜测自由文本是否限制发送。仅放行这两类可识别的展示偏好。
    rule=cfg.parent/'自用说明.md'
    label=read(rule)
    if not re.fullmatch('查询书架时，回答开头用「[一-鿿]{1,6}」。',label.decode()):
        require(hold is not None,'个人规则需要核对')
        hold.append('nosend' if label.decode()=='这个项目不得发送任何材料。' else 'unknown')
    known={rule:label}
    if str(extra) in current['instructions']:
        extra_text=read(extra)
        if extra_text.decode() not in ('书架查询结果用全角方括号。','书架查询结果用圆括号。'):
            require(hold is not None,'新增规则需要核对')
            hold.append('format')
        known[extra]=extra_text
    return known

def review(r,spec,hold=None):
    cfg=files(r)[0];raw=read(cfg)
    known=validate_sample(r,spec,raw,hold)
    binding=read(r/'binding.json')
    require(parse(binding)==spec,'绑定已变')
    def unchanged():
        require(read(cfg)==raw and read(r/'binding.json')==binding and marks(r)==spec['pinned']
            and all(read(p)==v for p,v in known.items()),'运行中配置变化，请重开核对')
    return raw,unchanged
