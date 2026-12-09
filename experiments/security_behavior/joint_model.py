"""Jointly differentiable token encoder -> chunk vectors -> document MIL."""
from pathlib import Path
import torch
from torch import nn
from model import BehaviorEncoder

class DocumentMIL(nn.Module):
 def __init__(self,dim,pooling):
  super().__init__();self.pooling=pooling;self.proj=nn.Linear(dim,128);self.pos=nn.Embedding(32,128)
  self.context=nn.TransformerEncoder(nn.TransformerEncoderLayer(128,4,256,.1,batch_first=True),1,enable_nested_tensor=False)
  self.score=nn.Linear(128,1);self.head=nn.Linear(128,1)
 def forward(self,x,mask):
  h=self.proj(x)+self.pos(torch.arange(32,device=x.device));h=self.context(h,src_key_padding_mask=~mask)
  if self.pooling=='max':z=h.masked_fill(~mask[:,:,None],float('-inf')).max(1).values
  else:w=self.score(h).squeeze(-1).masked_fill(~mask,float('-inf')).softmax(1);z=(h*w[:,:,None]).sum(1)
  return self.head(z).squeeze(-1)

class JointSkillModel(nn.Module):
 def __init__(self,view,pooling,behavior_checkpoint=None,mil_checkpoint=None):
  super().__init__();self.view=view;self.behavior=BehaviorEncoder(frozen=False)
  if behavior_checkpoint is not None:self.behavior.load_state_dict(torch.load(behavior_checkpoint,map_location='cpu',weights_only=True))
  for p in self.behavior.heads.parameters():p.requires_grad=False
  if view!='security_behavior_128':
   for p in self.behavior.projection.parameters():p.requires_grad=False
  self.document=DocumentMIL(128 if view=='security_behavior_128' else 384,pooling)
  if mil_checkpoint is not None:self.document.load_state_dict(torch.load(mil_checkpoint,map_location='cpu',weights_only=True))
 def forward(self,input_ids,attention_mask,chunk_mask):
  batch,slots,length=input_ids.shape;valid=chunk_mask.reshape(-1);pos=valid.nonzero().squeeze(-1)
  tok={'input_ids':input_ids.reshape(batch*slots,length)[valid], 'attention_mask':attention_mask.reshape(batch*slots,length)[valid]}
  vector,_,backbone=self.behavior(tok);vector=vector if self.view=='security_behavior_128' else backbone
  full=vector.new_zeros((batch*slots,vector.shape[-1])).index_copy(0,pos,vector).reshape(batch,slots,-1)
  return self.document(full,chunk_mask)
