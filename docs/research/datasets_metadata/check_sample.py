"""Chạy ngoại tuyến với tệp Parquet đầu tiên. Không tải dữ liệu."""
from pathlib import Path
import json, sys
import pyarrow.parquet as pq
import numpy as np
import matplotlib.pyplot as plt
root=Path(__file__).resolve().parent
t=pq.read_table(sys.argv[1]).to_pylist()
assert t[0]['episode_index']==0
ep=np.array([i['episode_index'] for i in t])
first=[x for x in t if x['episode_index']==0]
s,a,ts=[np.array([r[k] for r in first]) for k in ('observation.state','action','timestamp')]
assert np.isfinite(s).all() and np.isfinite(a).all()
assert np.allclose(ts,np.arange(len(s))/30,atol=1e-6)
d=dict(source='ProxyCausal/pick_and_place_SO101/data/chunk-000/file-000.parquet',
 sample=t[0],rows=len(t),episode_counts=np.bincount(ep).tolist(),
 mean_abs_gap=np.abs(a-s).mean(0).tolist(),equal_next=int((a[:-1]==s[1:]).all(1).sum()))
print(d)
(root/'sample.json').write_text(json.dumps(d,indent=2))
fig,axs=plt.subplots(4,2,figsize=(12,10),layout='constrained')
for j,(ax,k) in enumerate(zip(axs.flat,['Xoay vai','Nâng vai','Gập khuỷu','Gập cổ tay','Xoay cổ tay','Kẹp'])):
 ax.plot(ts,s[:,j],c='#06627c',label='Quan sát')
 ax.plot(ts,a[:,j],c='#d65b1c',linestyle='--',label='Hành động')
 ax.set_title(k,loc='left')
axs[0,0].legend(ncol=2)
axs[3,0].plot(ts,a[:,5]-s[:,5],c='#763779')
axs[3,0].set_title('Kẹp • hành động trừ quan sát',loc='left')
axs[3,0].set_xlabel('Thời gian danh định (s)')
axs[3,1].hist([r['action'][5] for r in t],bins=25,color='#06627c')
axs[3,1].set_title('Lệnh kẹp • số dòng theo giá trị trong tệp đầu',loc='left')
axs[3,1].set_xlabel('Giá trị lưu trong dataset')
for ax in axs.flat: ax.grid(alpha=.15)
fig.suptitle('ProxyCausal • SO101 • Episode 0 | Trục dọc theo đơn vị lưu, chưa xác minh là độ')
fig.savefig(root.parent/'figures'/'episode0.png',dpi=140)
