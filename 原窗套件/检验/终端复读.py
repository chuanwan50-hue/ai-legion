"""仅复核本次 OpenCode 45 行、260 列的终端记录。遇到未知控制序列拒绝判断。"""
import re,unicodedata
def verify_display(raw,expected,tool):
    grid=[[' ']*260 for _ in range(45)]
    row=col=0;bottom=45
    data=raw.decode('utf8')
    if tool:
        if ' completed · ' not in data:raise ValueError('缺工具完成标记')
        data=data.rsplit(' completed · ',1)[1]
    for tok in re.findall(r'\x1b\[[0-9;?]*[a-zA-Z]|.',data,re.S):
        if tok.startswith('\x1b'):
            if tok.endswith('H'):row,col=[int(n)-1 for n in tok[2:-1].split(';')]
            elif tok=='\x1b[1S':
                grid.pop(0);grid.insert(bottom-1,[' ']*260)
            elif tok in ('\x1b[K','\x1b[2K'):
                start=0 if tok=='\x1b[2K' else col
                grid[row][start:]=[' ']*(260-start)
            elif tok in ('\x1b[r','\x1b[1;41r'):bottom=41 if ';' in tok else 45;row=col=0
            elif not re.fullmatch(r'\x1b\[(?:[0-9;]*m|\?(?:25|2026)[hl])',tok):raise ValueError('未知终端控制')
        elif tok=='\r':col=0
        elif tok=='\n':
            if row==bottom-1:grid.pop(0);grid.insert(row,[' ']*260)
            else:row+=1
        else:
            if not tok.isprintable() or col>=260 or not 0<=row<45:raise ValueError('超出复核范围')
            width=2 if unicodedata.east_asian_width(tok) in 'WF' else 1
            grid[row][col:col+width]=[tok]+['']*(width-1);col+=width
    lines=[(i+1,''.join(s).rstrip(' ')) for i,s in enumerate(grid) if ''.join(s).strip()]
    footer,=[i for i,(_,x) in enumerate(lines) if x.startswith('▣ Build · ')]
    need=[s for s in expected.splitlines() if s.strip()]
    if not need or [s for _,s in lines[footer-len(need):footer]]!=need:raise ValueError('正文不符')
    if sum([s for _,s in lines[k:k+len(need)]]==need for k in range(len(lines)))!=1:raise ValueError('重复正文')
    return lines[footer-len(need):footer]
