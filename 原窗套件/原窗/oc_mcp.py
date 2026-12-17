"""Offline local MCP stdio server for persistent OpenCode host station.
Serves tools/list from <r>/tools.json and forwards tools/call to http://127.0.0.1:<r/port>/stub.
"""
from pathlib import Path
import http.client
import json
import sys
import time


def main(local_port,paused=False) -> None:
    r = Path(sys.argv[1]).resolve()
    for line in sys.stdin:
        if not line.strip():
            continue
        q = json.loads(line)
        m = q.get('method')
        p = q.get('params') or {}
        with (r / 'mcp.jsonl').open('a', encoding='utf-8') as f:
            f.write(
                json.dumps(
                    {'at': time.time_ns(), 'method': m, 'name': p.get('name')},
                    ensure_ascii=False,
                    separators=(',', ':'),
                )
                + '\n'
            )
        if 'id' not in q:
            continue
        if m == 'initialize':
            res = {
                'protocolVersion': p.get('protocolVersion', '2024-11-05'),
                'capabilities': {'tools': {}},
                'serverInfo': {'name': 'beaver', 'version': '1.0'},
            }
        elif m == 'tools/list':
            tools = [] if paused else json.loads((r / 'tools.json').read_text(encoding='utf-8'))
            res = {'tools': tools}
        elif m == 'tools/call':
            name = p.get('name')
            raw_args = p.get('arguments')
            args = {} if raw_args is None else raw_args
            if paused or name not in ('team_guide', 'team_steps') or not isinstance(args, dict):
                token = 'invalid-mcp-call'
            else:
                port = local_port
                conn = http.client.HTTPConnection('127.0.0.1', port, timeout=30)
                try:
                    body = json.dumps({'name': name, 'args': args}, ensure_ascii=False, separators=(',', ':'))
                    conn.request('POST', '/stub', body.encode('utf-8'), {'Content-Type': 'application/json'})
                    resp = conn.getresponse()
                    raw = resp.read().decode('utf-8', errors='replace')
                    token = raw if resp.status == 200 else f'stub-http-{resp.status}:{raw}'
                except Exception as exc:
                    token = f'stub-exc:{exc}'
                finally:
                    conn.close()
            res = {'content': [{'type': 'text', 'text': token}]}
        elif m == 'ping':
            res = {}
        else:
            print(
                json.dumps(
                    {'jsonrpc': '2.0', 'id': q['id'], 'error': {'code': -32601, 'message': 'unknown method'}},
                    ensure_ascii=False,
                ),
                flush=True,
            )
            continue
        print(json.dumps({'jsonrpc': '2.0', 'id': q['id'], 'result': res}, ensure_ascii=False), flush=True)


