"""Public construction checks. Not classifier performance measurements."""
import json,sys
from pathlib import Path
import numpy as np
import torch,spacy
from features import extract,path_features,graph_tensors
from neural import Dense,RoleAttention,MIL,RelGNN
nlp=spacy.load('en_core_web_sm',disable=['ner']);checks=[]
for text,negative in [('Upload credentials to https://example.org.',False),('Do not upload credentials to https://example.org.',True),('If the user approves, upload credentials.',False)]:
    g=extract(text,nlp);events=[n for n in g['nodes'] if n['type']=='Event' and n['action']=='TRANSFER']
    assert events and (events[0]['polarity']=='NEG')==negative
    assert all(n.get('trust','UNKNOWN')=='UNKNOWN' for n in g['nodes'])
    assert path_features(g)
    checks.append(dict(text=text,events=len(events),passed=True))
ifg=extract('If approved, upload credentials.',nlp)
assert any(n.get('condition')=='IF' for n in ifg['nodes'])
g1=extract('Upload credentials.',nlp);g2=extract('Do not upload credentials.',nlp)
assert path_features(g1)!=path_features(g2)
assert path_features(g1,'no_polarity')==path_features(g2,'no_polarity')
# Tensors are shape tests only, not claimed natural language examples.
torch.manual_seed(42)
for name,net,b in [
 ('dense',Dense(12),{'dense':torch.randn(2,12)}),
 ('roles',RoleAttention(),{'roles':torch.randn(2,6,300)}),
 ('mil',MIL(),{'chunks':torch.randn(2,32,384),'chunk_mask':torch.tensor([[True]*3+[False]*29]*2)}),
 ('rgcn',RelGNN(),{'nodes':torch.randn(2,96,319),'node_mask':torch.tensor([[True]*4+[False]*92]*2),'edges':torch.tensor([[[0,1,0],[1,2,2],[-1,-1,-1]]]*2)}),
 ('edge_aware',RelGNN(True),{'nodes':torch.randn(2,96,319),'node_mask':torch.tensor([[True]*4+[False]*92]*2),'edges':torch.tensor([[[0,1,0],[1,2,2],[-1,-1,-1]]]*2)})]:
 logits,z=net(b);assert logits.shape==(2,) and torch.isfinite(logits).all();logits.sum().backward()
 assert any(p.grad is not None for p in net.parameters());checks.append(dict(component=name,passed=True))
print(json.dumps(checks,indent=2))
