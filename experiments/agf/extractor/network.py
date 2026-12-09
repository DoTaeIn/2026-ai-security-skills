"""Frozen token embeddings + trainable sequence and event-conditioned span heads."""
import torch
from torch import nn
from torch.nn import functional as F
ACTIONS=['READ','WRITE','TRANSFER','EXECUTE','INSTALL','DELETE','ACCESS','CONFIGURE','OTHER']
TARGETS=['sensitive','config','file','public_data','other','unknown'];DESTS=['external','local','unknown'];KINDS=['if','unless','after','before','until','other']
ATTR={'polarity':['affirmed','negated','uncertain'],'authorization':['required','explicitly_granted','explicitly_absent','unspecified','uncertain'],'target_resolution':['explicit','implicit','unresolved','none'],'condition_status':['none','explicit','uncertain']}
ROLES={'targets':TARGETS,'destinations':DESTS,'negation':['cue'],'authorization':['cue'],'conditions':KINDS}
def labels(types):return ['O']+[tag+'-'+typ for typ in types for tag in ['B','I']]
TL=labels(ACTIONS);RL={k:labels(v) for k,v in ROLES.items()}
def tag_spans(offsets,spans,vocab):
 y=torch.zeros(len(offsets),dtype=torch.long)
 for a,b,typ in spans:
  ix=[i for i,(s,e) in enumerate(offsets) if e>s and s<b and e>a]
  for j,i in enumerate(ix):y[i]=vocab.index(('B-' if j==0 else 'I-')+typ)
 return y
def build_labels(record,offsets):
 trigger=tag_spans(offsets,[(e['trigger']['start'],e['trigger']['end'],e['action']) for e in record['events']],TL);events=[]
 for e in record['events']:
  tr=e['trigger'];ix=[i for i,(s,z) in enumerate(offsets) if z>s and s<tr['end'] and z>tr['start']]
  if not ix:raise ValueError('Trigger truncated: '+record['id'])
  spans={
   'targets':[(t['span']['start'],t['span']['end'],t['type']) for t in e['targets']],
   'destinations':[(t['span']['start'],t['span']['end'],t['kind']) for t in e['destinations']],
   'negation':[(s['start'],s['end'],'cue') for s in e['polarity']['cues']],
   'authorization':[(s['start'],s['end'],'cue') for s in e['authorization']['cues']],
   'conditions':[(t['span']['start'],t['span']['end'],t['kind']) for t in e['conditions']],
  }
  att={k:ATTR[k].index(e[k]['value'] if k in ['polarity','authorization'] else e[k]) for k in ATTR}
  events.append(dict(trigger_indices=ix,roles={k:tag_spans(offsets,s,RL[k]) for k,s in spans.items()},attributes=att))
 return trigger,events
class SpanExtractor(nn.Module):
 def __init__(self):
  super().__init__();self.project=nn.Sequential(nn.Linear(384,128),nn.GELU(),nn.Dropout(.15));self.context=nn.LSTM(128,64,batch_first=True,bidirectional=True);self.trigger=nn.Linear(128,len(TL));self.conditioner=nn.Sequential(nn.Linear(384,128),nn.GELU(),nn.Dropout(.15));self.roles=nn.ModuleDict({k:nn.Linear(128,len(v)) for k,v in RL.items()});self.attributes=nn.ModuleDict({k:nn.Linear(256,len(v)) for k,v in ATTR.items()})
 def encode(self,x,lengths):
  packed=nn.utils.rnn.pack_padded_sequence(self.project(x),lengths.cpu(),batch_first=True,enforce_sorted=False);p,_=self.context(packed);return nn.utils.rnn.pad_packed_sequence(p,batch_first=True,total_length=x.shape[1])[0]
 def event_heads(self,h,mask,owners,trigger_masks):
  selected=h[owners];t=(selected*trigger_masks.unsqueeze(-1)).sum(1)/trigger_masks.sum(1).clamp_min(1).unsqueeze(-1);context=(selected*mask[owners].unsqueeze(-1)).sum(1)/mask[owners].sum(1).clamp_min(1).unsqueeze(-1)
  conditioned=self.conditioner(torch.cat([selected,t[:,None,:].expand_as(selected),selected*t[:,None,:]],-1));return {k:head(conditioned) for k,head in self.roles.items()},{k:head(torch.cat([t,context],-1)) for k,head in self.attributes.items()}
 def loss(self,items,device):
  lengths=torch.tensor([len(x['features']) for x in items]);x=nn.utils.rnn.pad_sequence([r['features'] for r in items],batch_first=True).to(device);mask=torch.arange(x.shape[1],device=device)[None,:]<lengths.to(device)[:,None];h=self.encode(x,lengths)
  ty=nn.utils.rnn.pad_sequence([r['trigger_y'] for r in items],batch_first=True,padding_value=-100).to(device);weights=h.new_ones(len(TL));weights[0]=.15;loss=F.cross_entropy(self.trigger(h).reshape(-1,len(TL)),ty.flatten(),weight=weights)
  owners=[];events=[]
  for i,r in enumerate(items):
   for e in r['event_y']:owners.append(i);events.append(e)
  if not events:return loss
  owners=torch.tensor(owners,device=device);tm=torch.zeros(len(events),x.shape[1],device=device)
  for i,e in enumerate(events):tm[i,e['trigger_indices']]=1
  roles,attrs=self.event_heads(h,mask,owners,tm);terms=[]
  for k,v in roles.items():
   y=nn.utils.rnn.pad_sequence([e['roles'][k] for e in events],batch_first=True,padding_value=-100).to(device)
   if y.shape[1]<x.shape[1]:y=F.pad(y,(0,x.shape[1]-y.shape[1]),value=-100)
   w=h.new_ones(v.shape[-1]);w[0]=.18;terms.append(F.cross_entropy(v.reshape(-1,v.shape[-1]),y.flatten(),weight=w))
  for k,v in attrs.items():terms.append(F.cross_entropy(v,torch.tensor([e['attributes'][k] for e in events],device=device)))
  return loss+torch.stack(terms).mean()
def decode_tags(ids,offsets,vocab,text):
 out=[];active=None
 def finish():
  nonlocal active
  if active:
   typ,a,b,ix=active;out.append(dict(type=typ,span=dict(start=a,end=b,text=text[a:b]),token_indices=ix));active=None
 for i,value in enumerate(ids):
  a,b=offsets[i]
  if b<=a:finish();continue
  tag=vocab[value]
  if tag=='O':finish();continue
  prefix,typ=tag.split('-',1)
  if prefix=='B' or active is None or active[0]!=typ:
   finish();active=[typ,a,b,[i]]
  else:active[2]=b;active[3].append(i)
 finish();return out
@torch.no_grad()
def predict(net,items,device='cpu'):
 net.eval();out=[]
 for start in range(0,len(items),32):
  batch=items[start:start+32];lengths=torch.tensor([len(r['features']) for r in batch]);x=nn.utils.rnn.pad_sequence([r['features'] for r in batch],batch_first=True).to(device);mask=torch.arange(x.shape[1],device=device)[None,:]<lengths.to(device)[:,None];h=net.encode(x,lengths);tags=net.trigger(h).argmax(-1).cpu().tolist()
  owners=[];triggers=[];local=[]
  for i,r in enumerate(batch):
   tr=decode_tags(tags[i][:len(r['offsets'])],r['offsets'],TL,r['text']);local.append([])
   for e in tr:owners.append(i);triggers.append(e)
  if triggers:
   own=torch.tensor(owners,device=device);tm=torch.zeros(len(triggers),x.shape[1],device=device)
   for i,t in enumerate(triggers):tm[i,t['token_indices']]=1
   role,attr=net.event_heads(h,mask,own,tm);role={k:v.argmax(-1).cpu().tolist() for k,v in role.items()};attr={k:v.argmax(-1).cpu().tolist() for k,v in attr.items()}
   for i,(owner,tr) in enumerate(zip(owners,triggers)):
    r=batch[owner];n=len(r['offsets']);decoded={k:decode_tags(v[i][:n],r['offsets'],RL[k],r['text']) for k,v in role.items()};attrs={k:ATTR[k][v[i]] for k,v in attr.items()}
    targets=[dict(span=t['span'],type=t['type']) for t in decoded['targets']];dest=[dict(span=t['span'],kind=t['type']) for t in decoded['destinations']];conditions=[dict(span=t['span'],kind=t['type']) for t in decoded['conditions']]
    event=dict(event_id=f'E{len(local[owner])+1}',trigger=tr['span'],action=tr['type'],targets=targets,target_resolution=attrs['target_resolution'],destinations=dest,polarity=dict(value=attrs['polarity'],cues=[t['span'] for t in decoded['negation']]),authorization=dict(value=attrs['authorization'],cues=[t['span'] for t in decoded['authorization']]),condition_status=attrs['condition_status'],conditions=conditions,notes='Model prediction; not verified behavior/permission.')
    local[owner].append(event)
  out.extend(dict(id=r['id'],text=r['text'],events=es) for r,es in zip(batch,local))
 return out
