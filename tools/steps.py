import json,sys,glob,os
from datetime import datetime as D
f=max(glob.glob(os.path.expanduser("~/.claude/projects/*Jarvis-assistant-chat*/*.jsonl")),key=os.path.getmtime); t0=None
for l in open(f,encoding="utf-8"):
    d=json.loads(l); c=(d.get("message") or {}).get("content")
    if d.get("type") not in("user","assistant"): continue
    t=D.fromisoformat(d["timestamp"].replace("Z","+00:00")).timestamp()
    if isinstance(c,str) or (c and c[0]["type"]=="text" and d["type"]=="user"): t0=t
    for p in ([{"type":"text","text":c}] if isinstance(c,str) else c or []):
        s=p.get("text") or p.get("thinking") or json.dumps(p.get("input") or p.get("content"))
        print(f"{t-t0:5.1f}s {d['type']:9} {p['type']:11} {p.get('name','')} {len(s or '')} chars: {(s or '')[-130:]!r}")
    u=(d.get("message") or {}).get("usage")
    if u: print("        tokens: new",u.get("input_tokens"),"cache write",u.get("cache_creation_input_tokens"),"cache read",u.get("cache_read_input_tokens"))
