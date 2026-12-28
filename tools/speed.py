import sys,time; sys.path.insert(0,sys.argv[1]); import hey_claude as hc
b=hc.Assistant(); b.brain=hc.OpenClaude(b.brain_args(),hc.HERE/"assistant-chat"); time.sleep(6)
for q in sys.argv[2:]:
    t=time.time(); got=[]
    out=b.think(q,lambda x:got.append((time.time()-t,x)))[0]
    said="".join(x for _,x in got); skip=said.lower().startswith("let me check")
    first=got[0][0]; n=0; real=first
    if skip:
        for at,x in got:
            n+=len(x)
            if n>len("Let me check. "): real=at; break
    print(f"answer begins {real:.1f}s, done {time.time()-t:.1f}s | {q} -> {said[:420]}",flush=True)
b.brain.close()
