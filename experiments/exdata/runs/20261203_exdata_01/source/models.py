"""Two actual trainable architectures, initialized before benchmark-label training."""
from pathlib import Path
import sys,torch
from torch import nn
ROOT=Path(__file__).resolve().parents[2];SEC=ROOT/'experiments/security_behavior';sys.path.insert(0,str(SEC))
from fasttext_model import FastTextSkillModel,attention_pool
from joint_model import JointSkillModel
FT_CHECKPOINT=SEC/'runs/20261203_fasttext_two_stage_01/security_pretrained.pt'
ML_CHECKPOINT=SEC/'runs/20261203_behavior_01/finetune_external.pt'

class FastTextExpanded(nn.Module):
 def __init__(self):
  super().__init__();self.core=FastTextSkillModel(torch.zeros(1,300).numpy());self.core.load_state_dict(torch.load(FT_CHECKPOINT,map_location='cpu',weights_only=True))
  for p in self.core.attributes.parameters():p.requires_grad=False
 def forward(self,embeddings,token_mask,slots,chunk_mask):
  body=self.core.body;x=body.projection(embeddings)+body.position(torch.arange(embeddings.shape[1],device=embeddings.device));x=x*token_mask.unsqueeze(-1)
  h=body.encoder(x,src_key_padding_mask=~token_mask);chunks,_=attention_pool(body.token_score,h,token_mask);batch,nslots=chunk_mask.shape;full=chunks.new_zeros((batch*nslots,128)).index_copy(0,slots,chunks).reshape(batch,nslots,128);document,_=attention_pool(body.chunk_score,full,chunk_mask);return body.head(document).squeeze(-1)
 def encoder(self):return self.core.body.encoder
 def optimizer_groups(self):return [{'params':self.core.body.parameters(),'lr':3e-4}]

class MiniLMExpanded(nn.Module):
 def __init__(self):
  super().__init__();self.core=JointSkillModel('security_backbone_384','attention',ML_CHECKPOINT,None)
  # Same initial final classifier head in both arms; encoders/context layers differ by design.
  ft=torch.load(FT_CHECKPOINT,map_location='cpu',weights_only=True);self.core.document.head.load_state_dict({k.replace('body.head.',''):v for k,v in ft.items() if k.startswith('body.head.')})
 def forward(self,ids,attention,chunk_mask):return self.core(ids,attention,chunk_mask)
 def encoder(self):return self.core.behavior.encoder
 def optimizer_groups(self):return [{'params':self.core.behavior.encoder.parameters(),'lr':1e-5},{'params':self.core.document.parameters(),'lr':3e-4}]

def build(kind):
 torch.manual_seed(42)
 return FastTextExpanded() if kind=='fasttext_original' else MiniLMExpanded() if kind=='minilm384' else None
