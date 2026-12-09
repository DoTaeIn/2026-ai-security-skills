"""Frozen pre-benchmark security encoder. No labels used or text executed."""
from pathlib import Path
import json,time,hashlib,os,sys
import torch,numpy as np,pandas as pd
from transformers import AutoModel
from torch.nn import functional as F
from threadpoolctl import threadpool_limits
ROOT=Path(__file__).resolve().parents[2];INPUT=ROOT/'experiments/exdata/cache/20261203_inputs';OUT=Path(__file__).parent/'cache/security384_v1';MODEL=ROOT/'data/embeddings/all-MiniLM-L6-v2';CK=ROOT/'experiments/security_behavior/runs/20261203_behavior_01/finetune_external.pt'
def main():
 OUT.mkdir(parents=True,exist_ok=True)
 if (OUT/'complete.json').exists():print('Verified cache exists; reuse.');return
 if (OUT/'status.json').exists():raise RuntimeError('Partial cache exists; inspect before restart')
 start=time.time();threadpool_limits(4);torch.set_num_threads(4);device='mps' if torch.backends.mps.is_available() else 'cpu'
 def status(**kw):
  row=dict(seconds=round(time.time()-start,1),device=device,**kw);(OUT/'status.json').write_text(json.dumps(row));print(json.dumps(row),flush=True)
 status(state='loading')
 ids=np.load(INPUT/'minilm_chunk_ids.npy',mmap_mode='r');lens=np.load(INPUT/'minilm_chunk_lengths.npy');enc=AutoModel.from_pretrained(MODEL,local_files_only=True);state=torch.load(CK,map_location='cpu',weights_only=True);state={k[len('encoder.'):]:v for k,v in state.items() if k.startswith('encoder.')};enc.load_state_dict(state);enc.to(device).eval()
 for p in enc.parameters():p.requires_grad=False
 # Deduplicate exact token windows as a deterministic inference optimization.
 unique=[];index=np.empty(len(ids),np.int32);seen={}
 for i,row in enumerate(ids):
  key=row.tobytes();j=seen.get(key)
  if j is None:j=len(unique);seen[key]=j;unique.append(i)
  index[i]=j
 del seen
 status(state='encoding',total_chunks=len(ids),unique_chunks=len(unique),encoded=0)
 table=np.lib.format.open_memmap(OUT/'chunk_vectors.npy',mode='w+',dtype=np.float16,shape=(len(unique),384));batchsize=128 if device=='mps' else 96
 with torch.inference_mode():
  for start_i in range(0,len(unique),batchsize):
   ix=unique[start_i:start_i+batchsize];t=torch.from_numpy(np.array(ids[ix],dtype=np.int64)).to(device);ll=torch.from_numpy(lens[ix].astype(np.int64)).to(device);mask=torch.arange(t.shape[1],device=device)[None,:]<ll[:,None];h=enc(input_ids=t,attention_mask=mask.long()).last_hidden_state;v=F.normalize((h*mask.unsqueeze(-1)).sum(1)/mask.sum(1).clamp_min(1).unsqueeze(-1),dim=-1);table[start_i:start_i+len(ix)]=v.cpu().numpy().astype(np.float16)
   if start_i% (batchsize*40)==0:status(state='encoding',encoded=min(start_i+len(ix),len(unique)),unique_chunks=len(unique))
 table.flush();np.save(OUT/'chunk_to_unique.npy',index)
 meta=pd.read_parquet(INPUT/'metadata.parquet');docids=np.load(INPUT/'ids.npy');assert np.array_equal(meta.benchmark_id.to_numpy(str),docids)
 manifest=dict(rows=len(docids),chunks=len(ids),unique_chunks=len(unique),dimension=384,dtype='float16, converted to float32 during training',device=device,encoder='all-MiniLM-L6-v2 security backbone, finetune_external.pt before any benchmark-label training',encoder_sha256=hashlib.sha256(CK.read_bytes()).hexdigest(),encoder_trainable=False,ids_sha256=hashlib.sha256('|'.join(docids).encode()).hexdigest(),input_manifest=json.loads((INPUT/'complete.json').read_text()),labels_used=False,normalized_mean_pooling='mean of visible tokens including CLS/SEP, same as original security backbone',seconds=round(time.time()-start,1))
 (OUT/'complete.json').write_text(json.dumps(manifest,indent=2));status(state='complete',unique_chunks=len(unique))
if __name__=='__main__':main()
