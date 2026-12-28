import sys; sys.path.insert(0,sys.argv[1]); import hey_claude as hc,numpy as np,itertools
hc.log=lambda *a:None
rng=np.random.default_rng(3); E=hc.Ears(); bot=hc.Assistant(E)
def to16(a,r): x=a.astype("float32")/32768; return np.interp(np.arange(0,len(x),r/16000),np.arange(len(x)),x)
def room(x):
    n=6400; h=rng.normal(0,1,n)*10**(-3*np.arange(n)/n); h*=.7/np.sqrt((h**2).sum()); h[0]+=1; return np.convolve(x,h)
V=[]
for v in ("Microsoft David Desktop","Microsoft Zira Desktop","supertonic:M1","supertonic:F2","supertonic:M4"):
    hc.CFG["voice"]=v
    for t in ("Hey Jarvis, what time is it?","Hey Jarvis, how cold will it get tonight?"): V.append((t,room(to16(*hc.synthesize(t)))))
def go(x):
    pad=np.zeros(24000); a=np.concatenate([pad,x,pad]); a=(a+rng.normal(0,NOISE,len(a))).astype("float32")
    b=a[:len(a)//512*512].reshape(-1,512); E.spotter.reset()
    for s in E.segments(iter(b),peek=bot.peek):
        if s is not None: 
            r=E.request_in(s,E.crowded)
            if r is not None: return r
    return None
for NOISE in (.0001,.0004):
    for db in (-35,-50,-56,-62,-68):
        got=[go(x/np.sqrt((x**2).mean())*10**(db/20)) for _,x in V]
        ok=sum(bool(g) and any(w in g.lower() for w in ("time","cold")) for g in got); woke=sum(g is not None for g in got)
        print(f"room noise {20*np.log10(NOISE):.0f} dB, voice {db} dB: woke {woke}/10, understood {ok}/10",flush=True)
