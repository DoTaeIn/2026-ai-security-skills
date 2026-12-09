"""No graph: chunk vectors -> cross-chunk self attention -> pooling -> head."""
from pathlib import Path
import importlib.util
import numpy as np,torch
from torch import nn
from torch.nn import functional as F
# Reuse the already inspected log-domain gravitational head only (no graph module instantiated).
p=Path(__file__).resolve().parents[1]/'agf/model.py';spec=importlib.util.spec_from_file_location('agf_gravity',p);mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod);GravitationalHead=mod.GravitationalHead
class AttentionField(nn.Module):
 def __init__(self,kind='linear',max_chunks=16):
  super().__init__();self.kind=kind;self.projection=nn.Linear(384,128);self.position=nn.Embedding(max_chunks,128);self.encoder=nn.TransformerEncoder(nn.TransformerEncoderLayer(128,4,512,.1,batch_first=True,norm_first=True),2,enable_nested_tensor=False);self.pool_v=nn.Linear(128,128);self.pool_u=nn.Linear(128,128);self.pool_score=nn.Linear(128,1);self.output=nn.Sequential(nn.Linear(128,128),nn.LayerNorm(128));self.linear=nn.Linear(128,2);self.gravity=GravitationalHead(128,16);self.log_scale=nn.Parameter(torch.tensor(np.log(8.),dtype=torch.float32))
  # Exactly the same backbone in both arms. Disable unused head parameters.
  for p in (self.gravity if kind=='linear' else self.linear).parameters():p.requires_grad=False
 def embed(self,x,mask):
  if not mask.any(1).all():raise ValueError('No visible chunk')
  h=self.projection(x)+self.position(torch.arange(x.shape[1],device=x.device))[None,:,:];h=self.encoder(h,src_key_padding_mask=~mask);a=self.pool_score(torch.tanh(self.pool_v(h))*torch.sigmoid(self.pool_u(h))).squeeze(-1).masked_fill(~mask,float('-inf')).softmax(-1);z=F.normalize(self.output((h*a.unsqueeze(-1)).sum(1)),dim=-1);return z,a
 def forward(self,x,mask):
  z,a=self.embed(x,mask)
  if self.kind=='linear':logits=self.linear(z);dist=None
  else:logits,dist=self.gravity(z)
  return self.log_scale.exp().clamp(max=50)*logits,z,a,dist
