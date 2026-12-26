"""Offline diagnostic, verified first shard only. No image or communication."""
import sys,hashlib
from pathlib import Path
import numpy as np
import pyarrow.parquet as pq
path=Path(sys.argv[1])
if hashlib.sha256(path.read_bytes()).hexdigest()!='e2e2ac9f52702772359362df97a07f67cf838b9c8954697ca6da81394c1833e2':
    raise ValueError('Unexpected shard')
data=pq.read_table(path)
q,a,e=[np.asarray(data[k].to_pylist(),dtype=float) for k in ('observation.state','action','episode_index')]
assert np.isfinite(q).all() and np.isfinite(a).all()
X=np.column_stack((q,np.ones(len(q))))
gaps=[]
for ep in np.unique(e):
    test=e==ep
    w=np.linalg.lstsq(X[~test],a[~test],rcond=None)[0]
    gaps.append([np.mean(abs(pred-a[test]),axis=0) for pred in (q[test],X[test]@w)])
    print(int(ep),test.sum(),np.round(gaps[-1],3).tolist())
print('macro',np.round(np.mean(gaps,0),3).tolist())
dq=np.diff(q,axis=0,prepend=q[:1])
dq[np.r_[True,e[1:]!=e[:-1]]]=0
Z=np.column_stack((X,dq))
hist=[]
for ep in np.unique(e):
    test=e==ep
    w=np.linalg.lstsq(Z[~test],a[~test],rcond=None)[0]
    hist.append(np.mean(abs(Z[test]@w-a[test]),axis=0))
    print('history',int(ep),np.round(hist[-1],3).tolist())
print('macro history',np.round(np.mean(hist,0),3).tolist())
