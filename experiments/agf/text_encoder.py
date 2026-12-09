"""Explicitly configured HF encoder; token states retained across selected chunks.
No default model or automatic training. Use a chosen local/pinned encoder path.
"""
import numpy as np
import torch
from torch import nn
from transformers import AutoModel,AutoTokenizer
from model import AGF
from graph_adapter import pack_graphs

class AGFWithTextEncoder(nn.Module):
 def __init__(self,model_path,max_length=256,stride=64,max_chunks=32,local_files_only=True):
  super().__init__();self.tokenizer=AutoTokenizer.from_pretrained(model_path,use_fast=True,local_files_only=local_files_only);self.text_encoder=AutoModel.from_pretrained(model_path,local_files_only=local_files_only);self.agf=AGF(token_dim=self.text_encoder.config.hidden_size);self.max_length=max_length;self.stride=stride;self.max_chunks=max_chunks
 def prepare(self,texts,nlp,device):
  texts=[t[:100000] for t in texts]
  tokenized=self.tokenizer(texts,truncation=True,max_length=self.max_length,stride=self.stride,padding=True,return_overflowing_tokens=True,return_offsets_mapping=True,return_tensors='pt')
  owners=tokenized.pop('overflow_to_sample_mapping');all_offsets=tokenized.pop('offset_mapping');selected=[]
  for doc in range(len(texts)):
   ix=torch.nonzero(owners==doc).flatten().tolist()
   if len(ix)>self.max_chunks:ix=[ix[k] for k in np.linspace(0,len(ix)-1,self.max_chunks,dtype=int)]
   selected.extend(ix)
  offsets=[];doc_tokens=[]
  for doc in range(len(texts)):
   ix=[j for j,i in enumerate(selected) if int(owners[i])==doc];doc_tokens.append(ix);offsets.append([tuple(p) for i in [selected[j] for j in ix] for p in all_offsets[i].tolist()])
  inputs={k:v[selected].to(device) for k,v in tokenized.items()};graph,raw,coverage=pack_graphs(texts,offsets,nlp);graph={k:v.to(device) for k,v in graph.items()}
  return inputs,doc_tokens,offsets,graph,raw,coverage
 def forward_prepared(self,inputs,doc_tokens,offsets,graph,encoder_microbatch=8):
  pieces=[]
  for start in range(0,len(inputs['input_ids']),encoder_microbatch):pieces.append(self.text_encoder(**{k:v[start:start+encoder_microbatch] for k,v in inputs.items()}).last_hidden_state)
  hidden=torch.cat(pieces);docs=[hidden[ix].reshape(-1,hidden.shape[-1]) for ix in doc_tokens];states=nn.utils.rnn.pad_sequence(docs,batch_first=True);mask=torch.zeros(states.shape[:2],dtype=torch.bool,device=states.device)
  for i,off in enumerate(offsets):mask[i,:len(off)]=torch.tensor([b>a for a,b in off],device=states.device)
  if not mask.any(1).all():raise ValueError('Document has no visible content tokens.')
  return self.agf(states,mask,graph)
