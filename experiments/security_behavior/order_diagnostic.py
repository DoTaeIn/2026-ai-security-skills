"""Post-training fixed-checkpoint diagnostic; no training or test-based selection.
Compare positives and negatives with the same paraphrase/order transformation.
"""
from pathlib import Path
import json,torch,numpy as np,pandas as pd
from transformers import AutoTokenizer
from model import BehaviorEncoder,ROOT
from threadpoolctl import threadpool_limits
threadpool_limits(4);torch.set_num_threads(4)
H=Path(__file__).resolve().parent;R=H/'runs/20261203_behavior_01';D=ROOT/'data/processed/security_behavior'
records=[json.loads(l) for l in (D/'triplets.jsonl').read_text().splitlines()];records=[r for r in records if r['split']=='test'];positives={r['anchor']:r['positive'] for r in records}
TOK=AutoTokenizer.from_pretrained(ROOT/'data/embeddings/all-MiniLM-L6-v2',local_files_only=True)
device='mps' if torch.backends.mps.is_available() else 'cpu';metrics=[];pairs=[]
for variant in ['pretrained_raw_384','frozen_encoder_external','finetune_attributes_only','finetune_external']:
 net=BehaviorEncoder().to(device).eval()
 if variant!='pretrained_raw_384':net.load_state_dict(torch.load(R/f'{variant}.pt',map_location='cpu',weights_only=True))
 cache={}
 def encode(texts):
  missing=list(dict.fromkeys(t for t in texts if t not in cache))
  with torch.no_grad():
   for i in range(0,len(missing),48):
    batch=missing[i:i+48];tok={k:v.to(device) for k,v in TOK(batch,padding=True,truncation=True,max_length=128,return_tensors='pt').items()};z,_,b=net(tok);values=(b if variant=='pretrained_raw_384' else z).cpu().numpy()
    cache.update(zip(batch,values))
  return np.stack([cache[t] for t in texts])
 a=encode([r['anchor'] for r in records]);p=encode([r['positive'] for r in records]);ps=(a*p).sum(1)
 for axis in ['polarity','authority','target']:
  texts=[positives[r['negatives'][axis]] for r in records];n=encode(texts);ns=(a*n).sum(1);correct=ps>ns
  metrics.append(dict(variant=variant,axis=axis,n=len(records),pair_accuracy=float(correct.mean()),mean_cosine_gap=float((ps-ns).mean()),diagnostic='both positive and negative have same paraphrase/order transformation; no checkpoint selection'))
  pairs.extend(dict(variant=variant,id=r['id'],axis=axis,correct=bool(c),positive_similarity=float(x),negative_similarity=float(y)) for r,c,x,y in zip(records,correct,ps,ns))
 del net
 if device=='mps':torch.mps.empty_cache()
pd.DataFrame(metrics).to_csv(R/'matched_order_diagnostic.csv',index=False);pd.DataFrame(pairs).to_csv(R/'matched_order_pairs.csv',index=False);print(pd.DataFrame(metrics).to_string(index=False))
