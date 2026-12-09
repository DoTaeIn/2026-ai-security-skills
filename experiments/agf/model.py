"""AGF computational prototype: token states -> relational graph -> paths -> gravity.
No text encoder is downloaded/selected here. Supply its token-level states and offsets.
"""
import math
import numpy as np
import torch
from torch import nn
from torch.nn import functional as F

def masked_pool(x,mask,scorer):
 safe=mask.clone();empty=~safe.any(1);safe[empty,0]=True
 scores=scorer(x).squeeze(-1).masked_fill(~safe,float('-inf'));w=scores.softmax(1)*mask
 return (x*w.unsqueeze(-1)).sum(1),w

class RelationalLayer(nn.Module):
 """Relation-specific messages normalized by incoming degree within each relation."""
 def __init__(self,dim,relations):
  super().__init__();self.own=nn.Linear(dim,dim);self.weights=nn.Parameter(torch.empty(relations,dim,dim));nn.init.xavier_uniform_(self.weights);self.norm=nn.LayerNorm(dim)
 def forward(self,x,edges,node_mask):
  batch,nodes,dim=x.shape;flat=x.reshape(-1,dim);out=self.own(flat)
  for rel,weight in enumerate(self.weights):
   valid=(edges[:,:,0]>=0)&edges[:,:,2].eq(rel)
   if not valid.any():continue
   bi=torch.arange(batch,device=x.device)[:,None].expand_as(valid)[valid];e=edges[valid];src=bi*nodes+e[:,0];dst=bi*nodes+e[:,1]
   msg=flat[src]@weight;aggregate=torch.zeros_like(flat).index_add(0,dst,msg);degree=flat.new_zeros(batch*nodes).index_add(0,dst,torch.ones_like(dst,dtype=flat.dtype)).clamp_min(1)
   out=out+aggregate/degree[:,None]
  return self.norm(F.gelu(out.reshape(batch,nodes,dim)))*node_mask.unsqueeze(-1)

class GravitationalHead(nn.Module):
 """Normalized class masses; stable log inverse-distance kernel mixture scores.
Logits/relative attraction are not calibrated security probabilities.
"""
 def __init__(self,dim=128,prototypes=16,epsilon=.05):
  super().__init__();self.prototypes=nn.Parameter(torch.randn(2,prototypes,dim));self.mass_logits=nn.Parameter(torch.zeros(2,prototypes));self.raw_alpha=nn.Parameter(torch.tensor(-.2876821));self.epsilon=epsilon
 @property
 def alpha(self):return .5+3.5*torch.sigmoid(self.raw_alpha)
 def forward(self,z):
  z=F.normalize(z,dim=-1);p=F.normalize(self.prototypes,dim=-1);d2=(z[...,None,None,:]-p).square().sum(-1)
  log_mass=F.log_softmax(self.mass_logits,dim=-1);scores=torch.logsumexp(log_mass-.5*self.alpha*torch.log(d2+self.epsilon**2),dim=-1)
  return scores,d2
 @torch.no_grad()
 def initialize_from_train(self,z,y,seed=42):
  """Caller must supply TRAIN embeddings only; never validation/test."""
  from sklearn.cluster import KMeans
  z=F.normalize(z,dim=-1).cpu().numpy();y=np.asarray(y);k=self.prototypes.shape[1]
  for c in [0,1]:
   rows=z[y==c]
   if len(rows)<k:raise ValueError('Need at least K training rows per class; reduce K before fitting.')
   centers=KMeans(k,random_state=seed,n_init=10).fit(rows).cluster_centers_;self.prototypes[c].copy_(torch.as_tensor(centers,device=self.prototypes.device));self.mass_logits[c].zero_()
 def diversity_loss(self,min_distance=.3):
  p=F.normalize(self.prototypes,dim=-1);d=torch.cdist(p,p);mask=~torch.eye(p.shape[1],device=p.device,dtype=torch.bool)
  return F.relu(min_distance-d[:,mask]).square().mean()

class AGF(nn.Module):
 def __init__(self,token_dim=768,node_types=14,relations=14,dim=128,prototypes=16):
  super().__init__();self.token_projection=nn.Linear(token_dim,dim);self.text_score=nn.Linear(dim,1);self.type_embedding=nn.Embedding(node_types,dim);self.attribute_projection=nn.Linear(5,dim,bias=False)
  self.graph_layers=nn.ModuleList([RelationalLayer(dim,relations) for _ in range(2)]);self.graph_score=nn.Linear(dim,1)
  self.fusion=nn.Sequential(nn.Linear(dim*2,dim),nn.GELU(),nn.Linear(dim,dim));self.path_projection=nn.Linear(dim,dim);self.gravity=GravitationalHead(dim,prototypes);self.raw_path_mix=nn.Parameter(torch.tensor(-2.))
 def forward(self,token_states,token_mask,g):
  token_h=self.token_projection(token_states);text,_=masked_pool(token_h,token_mask,self.text_score)
  b,v,s=g['node_token_indices'].shape;index=g['node_token_indices'];valid=index>=0;safe=index.clamp_min(0);bi=torch.arange(b,device=token_h.device)[:,None,None]
  node_tokens=token_h[bi,safe];node_mean=(node_tokens*valid.unsqueeze(-1)).sum(2)/valid.sum(2).clamp_min(1).unsqueeze(-1)
  nodes=(node_mean+self.type_embedding(g['node_types'])+self.attribute_projection(g['node_attributes']))*g['node_mask'].unsqueeze(-1)
  for layer in self.graph_layers:nodes=layer(nodes,g['edges'],g['node_mask'])
  graph,_=masked_pool(nodes,g['node_mask'],self.graph_score);document=F.normalize(self.fusion(torch.cat([text,graph],-1)),dim=-1);doc_logits,distances=self.gravity(document)
  path_indices=g['paths'];path_valid=path_indices>=0;path_nodes=nodes[torch.arange(b,device=nodes.device)[:,None,None],path_indices.clamp_min(0)]
  path=(path_nodes*path_valid.unsqueeze(-1)).sum(2)/path_valid.sum(2).clamp_min(1).unsqueeze(-1);path=F.normalize(self.path_projection(path),dim=-1);path_logits,_=self.gravity(path)
  pm=g['path_mask'];safe_pm=pm.clone();empty=~pm.any(1);safe_pm[empty,0]=True
  # Weak document MIL: do NOT label every path malicious in a malicious document.
  risk=(path_logits[:,:,1]-path_logits[:,:,0]).masked_fill(~safe_pm,float('-inf'));pw=risk.softmax(1)*pm;pooled=(path_logits*pw.unsqueeze(-1)).sum(1)
  mix=torch.sigmoid(self.raw_path_mix)*pm.any(1).to(doc_logits.dtype);logits=(1-mix[:,None])*doc_logits+mix[:,None]*pooled
  return dict(logits=logits,document_embedding=document,path_embeddings=path,path_logits=path_logits,path_weights=pw,document_logits=doc_logits,nearest_prototype_distance=distances.min(-1).values.min(-1).values.sqrt(),log_score_gap=(logits[:,1]-logits[:,0]).abs(),path_mix=mix)

def semantic_triplet_loss(anchor,positive,negative,margin=.2):
 a,p,n=(F.normalize(x,dim=-1) for x in [anchor,positive,negative]);return F.relu(margin+(a*n).sum(-1)-(a*p).sum(-1)).mean()

def three_way_decision(output,max_known_distance,min_log_score_gap):
 """Thresholds must be chosen on validation. This is abstention, not OOD certification."""
 reject=(output['nearest_prototype_distance']>max_known_distance)|(output['log_score_gap']<min_log_score_gap);pred=output['logits'].argmax(-1);return pred.masked_fill(reject,-1)

def selective_metrics(y,decisions,closed_set_predictions):
 from sklearn.metrics import f1_score
 y=np.asarray(y);p=np.asarray(decisions);closed=np.asarray(closed_set_predictions);answered=p!=-1;n0=(y==0).sum();n1=(y==1).sum()
 return dict(coverage=float(answered.mean()),benign_coverage=float(answered[y==0].mean()) if n0 else None,malicious_coverage=float(answered[y==1].mean()) if n1 else None,automatic_tpr=float(((p==1)&(y==1)).sum()/n1) if n1 else None,automatic_fpr=float(((p==1)&(y==0)).sum()/n0) if n0 else None,unknown_benign=int(((p==-1)&(y==0)).sum()),unknown_malicious=int(((p==-1)&(y==1)).sum()),closed_set_macro_f1=float(f1_score(y,closed,average='macro',labels=[0,1],zero_division=0)),answered_macro_f1=float(f1_score(y[answered],p[answered],average='macro',labels=[0,1],zero_division=0)) if answered.any() else None)
