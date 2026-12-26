"""12 offline probes. None of the values are motor commands."""
import json
import sys
from pathlib import Path
import numpy as np
root=Path(__file__).resolve().parents[1]
r=json.loads((root/'datasets_metadata/sample.json').read_text())
s=r['sample']
q,a=map(np.array,(s['observation.state'],s['action']))
def inspect_manifest(names):
    return sorted(set(['leader','follower','supply_label','servo_label'])-set(names))
def spark(values):
    v=np.array(values)
    return ''.join('▁▂▃▄▅▆▇█'[int(x)] for x in 7*(v-v.min())/max(np.ptp(v),1e-8))
def gap(a,q):
    return np.abs(a-q)
def encode(sample):
    return json.dumps(sample,allow_nan=False)
def project(P,K):
    h=np.asarray(K)@P
    assert h[2]>0
    return h[:2]/h[2]
def locate(mask,z,K):
    v,u=np.nonzero(mask)
    assert len(v) and z>0
    return z*np.linalg.solve(K,[u.mean(),v.mean(),1])
def simulate(events):
    state='table'
    for e in events:
        state={('table','grasp'):'held',('held','move'):'above',('above','release'):'box'}.get((state,e),'failed')
    return state
def counts(report):
    return sum(report['episode_counts'])
def fit_bc(x,y):
    return np.linalg.lstsq(x,y,rcond=None)[0]
def chunk(y,k):
    return np.stack([y[i:i+k] for i in range(len(y)-k+1)])
def privileged(rgb,depth):
    return np.concatenate((rgb,depth[...,None]),-1)
def changed(pred1,pred2,target1,target2):
    return target1!=target2 and pred1==target1 and pred2==target2
if __name__=='__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    K=np.array([[100.,0,1],[0,100.,1],[0,0,1]])
    x=np.eye(6)
    y=2*x
    result=[inspect_manifest(['leader']),spark([0,1,2,1]),gap(a,q).round(3).tolist(),
        json.loads(encode(s))==s,project([0,0,1],K).tolist(),locate(np.eye(3),.4,K).tolist(),
        simulate(['grasp','move','release']),counts(r),float(np.linalg.norm(x@fit_bc(x,y)-y)),
        chunk(y,3).shape,privileged(np.zeros((2,3,3)),np.ones((2,3))).shape,changed('red','blue','red','blue')]
    assert result[3:] == [True,[1.,1.],[0.,0.,.4],'box',2719,0.,(4,3,6),(2,3,4),True]
    assert not changed('red','red','red','blue')
    assert simulate(['release'])=='failed'
    for i,v in enumerate(result,1):print(i,v)
