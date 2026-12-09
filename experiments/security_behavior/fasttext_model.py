"""Original custom Transformer over frozen fastText, with batched padding support.
No MiniLM or other pretrained Transformer is loaded.
"""
from pathlib import Path
import sys,torch
from torch import nn
from torch.nn import functional as F
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT/'scripts'))
from skill_model import SkillClassifier,attention_pool

class FastTextSkillModel(nn.Module):
 def __init__(self,word_vectors):
  super().__init__();self.register_buffer('word_vectors',torch.tensor(word_vectors,dtype=torch.float32),persistent=False)
  self.body=SkillClassifier()
  self.attributes=nn.ModuleDict({k:nn.Linear(128,n) for k,n in [('polarity',2),('authority',3),('target',3),('action',6),('injection',2)]})
 def forward(self,token_ids,token_mask,flat_document_slots,chunk_mask):
  # Only real chunks are encoded; trimmed masked padding is equivalent in eval mode.
  x=F.embedding(token_ids,self.word_vectors,padding_idx=0)
  positions=torch.arange(x.shape[1],device=x.device)
  x=self.body.projection(x)+self.body.position(positions);x=x*token_mask.unsqueeze(-1)
  h=self.body.encoder(x,src_key_padding_mask=~token_mask)
  chunks,_=attention_pool(self.body.token_score,h,token_mask)
  batch,slots=chunk_mask.shape
  full=chunks.new_zeros((batch*slots,128)).index_copy(0,flat_document_slots,chunks).reshape(batch,slots,128)
  doc,_=attention_pool(self.body.chunk_score,full,chunk_mask)
  return self.body.head(doc).squeeze(-1),doc
