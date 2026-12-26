"""Offline shape demonstration only. Random parameters, no robot interface."""
import torch
from torch import nn
torch.manual_seed(7)
B,K,D = 2,8,64
rgb=torch.rand(B,3,64,64)
q=torch.randn(B,6)
a=torch.randn(B,K,6)
pad=torch.zeros(B,K,dtype=torch.bool)
pad[1,-2:]=True
vision=nn.Conv2d(3,D,16,stride=16)
state=nn.Linear(6,D)
embed=nn.Linear(6,D)
posterior=nn.TransformerEncoderLayer(D,4,batch_first=True)
cls=torch.zeros(B,1,D)
p=torch.cat([cls,state(q)[:,None],embed(a)],1)
mask=torch.cat([torch.zeros(B,2,dtype=torch.bool),pad],1)
mu,logvar=nn.Linear(D,32)(posterior(p,src_key_padding_mask=mask)[:,0]).chunk(2,-1)
latent=nn.Linear(16,D)
net=nn.Transformer(D,4,1,1,128,batch_first=True)
queries=nn.Parameter(torch.randn(1,K,D))
head=nn.Linear(D,6)
pos=nn.Parameter(torch.randn(1,18,D))
def decode(z):
    v=vision(rgb).flatten(2).transpose(1,2)
    src=torch.cat([latent(z)[:,None],state(q)[:,None],v],1)+pos
    return head(net(src,queries.expand(B,-1,-1)))
pred=decode(mu+torch.randn_like(mu)*(logvar/2).exp())
kl=.5*(mu.square()+logvar.exp()-1-logvar).sum(-1).mean()
loss=((pred-a).abs()*(~pad[:,:,None])).mean()+10*kl
loss.backward()
net.eval()
with torch.no_grad():
    out=decode(torch.zeros_like(mu))
    assert out.shape==a.shape
    print(out.shape,loss.item())
