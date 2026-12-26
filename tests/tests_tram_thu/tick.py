import sys,time,shutil
sys.path.insert(0,"Q:/SO-ARM101_Pro/ai_data")
from pathlib import Path
import numpy as np, collector
W=Path(sys.argv[1]).resolve()/"tick"; shutil.rmtree(W,ignore_errors=True); collector.SIM_RAW_DIR=W
T={}
def timed(o,n):
    f=getattr(o,n)
    def g(*a,**k):
        t=time.perf_counter(); r=f(*a,**k); T.setdefault(n,[]).append((time.perf_counter()-t)*1000); return r
    setattr(o,n,g)
c=collector.Collector(True); c.connect(); timed(c.follower,"get_observation"); timed(c,"_record_frame"); timed(c,"_remember")
c.start_session("pick_cube","T"); c.engage("leader")
while not c.synced: time.sleep(.05)
c.start_episode(1); timed(c.dataset,"add_frame"); T.clear(); time.sleep(8); c.stop_episode()
for k,v in T.items(): v=np.array(v[1:]); print(f"{k:16s} n={len(v)} mean {v.mean():.1f} p95 {np.percentile(v,95):.1f} max {v.max():.1f} ms")
t=np.array(c.episode["times"]); print("fps %.1f"%((len(t)-1)/t[-1]), c.episode["problems"]); c.discard_episode(); c.disconnect()
