"""Adapter for existing weak dependency graphs; NOT SRL/OpenIE or runtime dataflow.
Keeps text-order PRECEDES_TEXT distinct from verified execution order/flow.
"""
from pathlib import Path
import sys
import torch
ROOT=Path(__file__).resolve().parents[2];sys.path.insert(0,str(ROOT/'experiments/skillgate'))
from features import extract,TYPES
BASE_RELATIONS=['PERFORMS','OBJECT','ACTOR','SOURCE','DESTINATION','MENTIONS_DESTINATION','PRECEDES_TEXT']
RELATIONS=BASE_RELATIONS+['REVERSE_'+r for r in BASE_RELATIONS]

def pack_graphs(texts,offsets,nlp,max_nodes=96,max_edges=512,max_paths=32,max_span_tokens=32):
 graphs=[extract(t,nlp) for t in texts];batch=len(texts);nt=torch.full((batch,max_nodes,max_span_tokens),-1,dtype=torch.long);types=torch.zeros(batch,max_nodes,dtype=torch.long);attrs=torch.zeros(batch,max_nodes,5);mask=torch.zeros(batch,max_nodes,dtype=torch.bool);edges=torch.full((batch,max_edges,3),-1,dtype=torch.long);paths=torch.full((batch,max_paths,4),-1,dtype=torch.long);pm=torch.zeros(batch,max_paths,dtype=torch.bool);coverage=[]
 for b,g in enumerate(graphs):
  nodes=g['nodes'][:max_nodes];mask[b,:len(nodes)]=True;aligned=0;dropped_edges=0
  for i,n in enumerate(nodes):
   types[b,i]=TYPES.index(n['type']);attrs[b,i]=torch.tensor([n.get('polarity')=='NEG',n.get('authority')=='EXPLICIT_WITH',n.get('authority')=='EXPLICIT_WITHOUT',n.get('condition','NONE')!='NONE',n.get('in_code',False)],dtype=torch.float32)
   hits=[j for j,(a,z) in enumerate(offsets[b]) if z>a and n['end']>n['start'] and a<n['end'] and z>n['start']][:max_span_tokens]
   if hits:nt[b,i,:len(hits)]=torch.tensor(hits);aligned+=1
  ee=[];adj={i:[] for i in range(len(nodes))}
  for e in g['edges']:
   a,z=e['source'],e['target'];rel=e['relation']
   if a>=len(nodes) or z>=len(nodes):dropped_edges+=1;continue
   if rel not in BASE_RELATIONS:raise ValueError('Unknown relation; extend schema explicitly: '+rel)
   ri=BASE_RELATIONS.index(rel);ee.extend([(a,z,ri),(z,a,ri+len(BASE_RELATIONS))]);adj[a].append(z)
  if ee:edges[b,:min(len(ee),max_edges)]=torch.tensor(ee[:max_edges])
  # Enumerated candidate paths preserve original directed edges, not inferred dataflow.
  candidates=[]
  def walk(path):
   if len(path)>1:candidates.append(path)
   if len(path)>=4 or len(candidates)>=max_paths:return
   for nxt in adj[path[-1]]:
    if nxt not in path:walk(path+[nxt])
    if len(candidates)>=max_paths:break
  for n in nodes:
   if n['type']=='Event':walk([n['id']])
   if len(candidates)>=max_paths:break
  for j,p in enumerate(candidates[:max_paths]):paths[b,j,:len(p)]=torch.tensor(p);pm[b,j]=True
  coverage.append(dict(nodes=len(nodes),aligned_nodes=aligned,events=g['metadata']['events'],candidate_paths=int(pm[b].sum()),truncated=g['metadata']['clipped'] or len(g['nodes'])>max_nodes or len(ee)>max_edges,dropped_edges=dropped_edges,authority='text-stated claim only, not verified permission',parser='existing dependency+rules prototype; not SRL/OpenIE/coreference',text_order_is_runtime_flow=False))
 return {'node_token_indices':nt,'node_types':types,'node_attributes':attrs,'node_mask':mask,'edges':edges,'paths':paths,'path_mask':pm},graphs,coverage
