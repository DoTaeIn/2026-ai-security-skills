"""Standalone graph-free inference. Text is data and never executed."""
from pathlib import Path
import json,torch,numpy as np
from transformers import AutoModel,AutoTokenizer
from torch.nn import functional as F
from network import AttentionField
ROOT=Path(__file__).resolve().parents[2];HOME=Path(__file__).parent;RUN=HOME/'runs/20261203_field_01'
class SkillField:
 def __init__(self,kind='gravity',device='cpu'):
  self.kind=kind;self.device=device;ck=torch.load(RUN/f'{kind}_selected.pt',map_location='cpu',weights_only=True);self.net=AttentionField(kind).to(device);self.net.load_state_dict(ck['state_dict']);self.net.eval();self.encoder=AutoModel.from_pretrained(ROOT/'data/embeddings/all-MiniLM-L6-v2',local_files_only=True);state=torch.load(ROOT/'experiments/security_behavior/runs/20261203_behavior_01/finetune_external.pt',map_location='cpu',weights_only=True);self.encoder.load_state_dict({k[8:]:v for k,v in state.items() if k.startswith('encoder.')});self.encoder.to(device).eval();self.tok=AutoTokenizer.from_pretrained(ROOT/'data/embeddings/all-MiniLM-L6-v2',local_files_only=True);plan=json.loads((RUN/'fixed_evaluation_plan.json').read_text());self.threshold=next(x['threshold'] for x in plan['models'] if x['kind']==kind)
 @torch.no_grad()
 def __call__(self,text):
  visible=text[:100000];token=self.tok(visible,add_special_tokens=False,return_offsets_mapping=True,truncation=False,verbose=False);ids=token['input_ids'];offsets=token['offset_mapping'];starts=[];a=0
  while a<len(ids):
   starts.append(a)
   if a+126>=len(ids):break
   a+=110
  if not starts:starts=[0]
  if len(starts)>16:starts=[starts[k] for k in np.linspace(0,len(starts)-1,16,dtype=int)]
  pieces=[self.tok.build_inputs_with_special_tokens(ids[a:a+126]) for a in starts];lengths=torch.tensor([len(x) for x in pieces],device=self.device);pad=torch.zeros(len(pieces),128,dtype=torch.long,device=self.device)
  for i,p in enumerate(pieces):pad[i,:len(p)]=torch.tensor(p,device=self.device)
  mask=torch.arange(128,device=self.device)[None,:]<lengths[:,None];h=self.encoder(input_ids=pad,attention_mask=mask.long()).last_hidden_state;vec=F.normalize((h*mask.unsqueeze(-1)).sum(1)/lengths[:,None],dim=-1)
  # Cached training inputs used float16, so standalone inference preserves that rounding.
  vec=vec.half().float();doc=torch.zeros(1,16,384,device=self.device);cm=torch.zeros(1,16,dtype=torch.bool,device=self.device);doc[0,:len(vec)]=vec;cm[0,:len(vec)]=True;logits,z,weights,d=self.net(doc,cm);score=float((logits[0,1]-logits[0,0]).cpu());chunks=[];covered=set()
  for i,a in enumerate(starts):
   b=min(a+126,len(ids));covered.update(range(a,b));s,e=(offsets[a][0],offsets[b-1][1]) if b>a else (0,0);chunks.append(dict(slot=i,start=s,end=e,text=visible[s:e],attention_weight=float(weights[0,i].cpu())))
  result=dict(kind=self.kind,prediction=int(score>=self.threshold),score=score,threshold=self.threshold,score_is_calibrated_probability=False,document_vector=z[0].cpu().tolist(),chunks=chunks,top_chunks=sorted(chunks,key=lambda x:x['attention_weight'],reverse=True)[:3],token_coverage=len(covered)/max(1,len(ids)),character_coverage=len(visible)/max(1,len(text)),note='Attention weights are inspection hints, not verified causal explanations; no graph or commands executed.')
  if d is not None:result['nearest_class_prototype_distances']=d[0].min(-1).values.sqrt().cpu().tolist()
  return result
if __name__=='__main__':
 import argparse
 p=argparse.ArgumentParser();p.add_argument('--text',required=True);p.add_argument('--kind',choices=['linear','gravity'],default='gravity');a=p.parse_args();print(json.dumps(SkillField(a.kind)(a.text),ensure_ascii=False,indent=2))
