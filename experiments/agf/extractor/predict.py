"""Local inference only. Neither text nor extracted commands are executed."""
from pathlib import Path
import json,sys,argparse
import torch
from transformers import AutoTokenizer,AutoModel
from network import SpanExtractor,predict
ROOT=Path(__file__).resolve().parents[3]
class LearnedExtractor:
 def __init__(self,checkpoint=None,device='cpu'):
  self.device=device;self.path=Path(checkpoint) if checkpoint else ROOT/'experiments/agf/extractor/runs/20261203_span_01/synthetic_then_real.pt';ck=torch.load(self.path,map_location='cpu',weights_only=True);model=ROOT/ck['config']['encoder'];self.tokenizer=AutoTokenizer.from_pretrained(model,local_files_only=True);self.encoder=AutoModel.from_pretrained(model,local_files_only=True).to(device).eval();self.net=SpanExtractor().to(device);self.net.load_state_dict(ck['state_dict']);self.net.eval()
  for p in self.encoder.parameters():p.requires_grad=False
 @torch.no_grad()
 def __call__(self,texts):
  rows=[]
  for start in range(0,len(texts),32):
   batch=texts[start:start+32];tok=self.tokenizer(batch,padding=True,truncation=False,return_offsets_mapping=True,return_tensors='pt');off=tok.pop('offset_mapping');lengths=tok['attention_mask'].sum(1).tolist()
   if max(lengths)>512:raise ValueError('Sentence >512 tokens. Segment the document first; no silent truncation.')
   h=self.encoder(**{k:v.to(self.device) for k,v in tok.items()}).last_hidden_state.cpu()
   for i,(text,n) in enumerate(zip(batch,lengths)):rows.append(dict(id=f'input{start+i}',text=text,features=h[i,:n].clone(),offsets=[tuple(x) for x in off[i,:n].tolist()]))
  return predict(self.net,rows,self.device)

def prediction_to_graph(prediction):
 """Graph adapter retains model inconsistencies for audit; no runtime-flow claims."""
 nodes=[dict(id=0,type='Agent',text='UNSPECIFIED_ACTOR',start=0,end=0,explicit=False)];edges=[];issues=[]
 def node(typ,s,**kw):
  i=len(nodes);nodes.append(dict(id=i,type=typ,text=s['text'],start=s['start'],end=s['end'],**kw));return i
 for e in prediction['events']:
  ev=node('Event',e['trigger'],action=e['action'],polarity='NEG' if e['polarity']['value']=='negated' else 'POS',authority={'required':'EXPLICIT_WITH','explicitly_granted':'EXPLICIT_WITH','explicitly_absent':'EXPLICIT_WITHOUT'}.get(e['authorization']['value'],'UNKNOWN'),authorization_value=e['authorization']['value'],condition=e['conditions'][0]['kind'].upper() if e['conditions'] else 'NONE',confidence='model_prediction_uncalibrated',in_code=False)
  edges.append(dict(source=0,target=ev,relation='PERFORMS'))
  for t in e['targets']:
   ob=node({'sensitive':'SensitiveResource','config':'Config','file':'File','unknown':'UnknownResource'}.get(t['type'],'Data'),t['span'],explicit=True);edges.append(dict(source=ev,target=ob,relation='OBJECT'))
  for d in e['destinations']:
   ob=node({'external':'ExternalDestination','local':'LocalDestination'}.get(d['kind'],'UnknownDestination'),d['span'],explicit=True,trust='UNKNOWN');edges.append(dict(source=ev,target=ob,relation='DESTINATION'))
  if e['target_resolution']=='explicit' and not e['targets']:issues.append(dict(event=e['event_id'],issue='explicit target without span'))
  if e['condition_status']=='explicit' and not e['conditions']:issues.append(dict(event=e['event_id'],issue='explicit condition without span'))
 return dict(nodes=nodes,edges=edges,metadata=dict(model=str('span_extractor_v1'),runtime_trace=False,permission_verified=False,unsupported=['coreference','code dataflow','factuality','source role','execution order'],prediction_issues=issues))
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--text',required=True);p.add_argument('--checkpoint');p.add_argument('--graph',action='store_true');a=p.parse_args();result=LearnedExtractor(a.checkpoint)([a.text])[0];print(json.dumps(prediction_to_graph(result) if a.graph else result,ensure_ascii=False,indent=2))
