from pathlib import Path
import torch
from torch import nn
from torch.nn import functional as F
from transformers import AutoModel,AutoTokenizer
ROOT=Path(__file__).resolve().parents[2]
class BehaviorEncoder(nn.Module):
 def __init__(self,frozen=False):
  super().__init__();self.encoder=AutoModel.from_pretrained(ROOT/'data/embeddings/all-MiniLM-L6-v2',local_files_only=True)
  self.frozen=frozen
  if frozen:
   for p in self.encoder.parameters():p.requires_grad=False
  self.projection=nn.Sequential(nn.Linear(384,256),nn.GELU(),nn.Dropout(.1),nn.Linear(256,128),nn.LayerNorm(128))
  self.heads=nn.ModuleDict({k:nn.Linear(128,n) for k,n in [('polarity',2),('authority',3),('target',3),('action',6),('injection',2)]})
 def forward(self,tokens):
  if self.frozen:self.encoder.eval()
  out=self.encoder(**tokens).last_hidden_state;mask=tokens['attention_mask'].unsqueeze(-1)
  base=(out*mask).sum(1)/mask.sum(1).clamp_min(1);h=self.projection(base)
  return F.normalize(h,dim=-1),{k:m(h) for k,m in self.heads.items()},F.normalize(base,dim=-1)
 def save(self,path,metadata):
  path=Path(path);path.mkdir(parents=True,exist_ok=True);self.encoder.save_pretrained(path/'encoder')
  torch.save({'projection':self.projection.state_dict(),'heads':self.heads.state_dict()},path/'behavior_heads.pt')
  import json
  (path/'metadata.json').write_text(json.dumps(metadata,ensure_ascii=False,indent=2)+'\n')
