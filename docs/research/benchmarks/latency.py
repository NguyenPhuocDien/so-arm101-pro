"""CSV input. A run is a single uninterrupted monotonic clock domain."""
import csv,sys
import numpy as np
from collections import defaultdict
runs=defaultdict(list)
with open(sys.argv[1]) as f:
    for row in csv.DictReader(f):
        runs[row['run']].append(row)
for run,rows in runs.items():
    print(run,'frames',len(rows),'timeouts',sum(r['timeout']=='1' for r in rows))
    for a,b in [('model_start_ms','model_done_ms'),('capture_ms','decision_ms')]:
        t=np.array([float(r[b])-float(r[a]) for r in rows if r[b] and r[a]])
        if len(t):
            assert np.all(t>=0)
            print(a,b,len(t),t.mean(),np.percentile(t,[50,95,99]))
    for key in ['capture_ms','decision_ms']:
        t=np.unique([float(r[key]) for r in rows if r[key]])
        if len(t)>1:print(key,'Hz',1000*(len(t)-1)/(t[-1]-t[0]))
