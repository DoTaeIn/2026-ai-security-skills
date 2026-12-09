"""Frozen security-behavior transfer to skill MIL; predeclare all selections before test.
The external behavior encoder stays fixed; document attention/pooling and classifier train
on official skill training labels. This isolates representation transfer from end-to-end tuning.
"""
from pathlib import Path
import os,json,time,hashlib,sys,random,gzip,traceback
import numpy as np,pandas as pd,torch
from torch import nn
from torch.nn import functional as F
from transformers import AutoTokenizer
from sklearn.metrics import confusion_matrix,f1_score,precision_score,average_precision_score,roc_auc_score
from threadpoolctl import threadpool_limits
from model import BehaviorEncoder,ROOT
HOME=Path(__file__).resolve().parent;BEHAVIOR=HOME/'runs/20261203_behavior_01';RUN=HOME/'runs/20261203_skill_transfer_01';RUN.mkdir(parents=True,exist_ok=True)
if (RUN/'status.json').exists():raise SystemExit('Existing run; not repeating.')
CACHE=HOME/'cache/skill_128_v1';CACHE.mkdir(parents=True,exist_ok=True)
threadpool_limits(4);torch.set_num_threads(4);DEVICE='mps' if torch.backends.mps.is_available() else 'cpu';START=time.time()
def save(path,obj):
 p=Path(path);temp=p.with_suffix(p.suffix+'.tmp');temp.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n');temp.replace(p)
def status(**kw):
 s=dict(seconds=round(time.time()-START,2),device=DEVICE,**kw);save(RUN/'status.json',s);print(json.dumps(s),flush=True)
PLAN={'seed':[42,43,44],'protocols':['random','m_structural_disjoint','source_disjoint'],'views':{'original_384':384,'frozen_security_projection_128':128,'attributes_only_128':128,'security_behavior_128':128,'security_backbone_384':384},'context_tokens':128,'content_tokens':126,'stride':110,'max_chunks':32,'max_chars':100000,'pooling_candidates':['max','attention'],'encoder_training':'Frozen after external behavior training. Only new document MIL head trains on benchmark labels. Not end-to-end encoder adaptation.','epochs_max':6,'early_stopping':'patience 2 on validation macro F1','optimizer':'AdamW lr1e-3 weight_decay.01; balanced BCE; batch32; gradclip1','selection_policies':{'high_recall':'pool with minimum validation FPR at validation TPR>=.956, tie higher validation macro F1 then max','macro_f1':'pool with maximum validation macro F1 at threshold 0, tie lower FPR then max'},'test_policy':'Save all 90 validation results and 90 fixed selections before test evaluation; previously inspected benchmark test is exploratory, not independent confirmation','comparison':'Use same new 128-token chunks across all five views; previous 256-token results are not the controlled encoder baseline','source_hashes':{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in [Path(__file__),HOME/'model.py']},'behavior_checkpoints':{n:hashlib.sha256((BEHAVIOR/f'{n}.pt').read_bytes()).hexdigest() for n in ['frozen_encoder_external','finetune_attributes_only','finetune_external']}}
save(RUN/'plan.json',PLAN);status(state='loading',test_used=False)
DATA=ROOT/'data/raw/MaliciousSkillBench';df=pd.read_parquet(DATA/'primary.parquet');df=df.loc[df.text_available & df.skill_text.notna()].reset_index(drop=True)
ids=df.benchmark_id.to_numpy(str);y=pd.to_numeric(df.label).to_numpy(int);idmap={b:i for i,b in enumerate(ids)}
TOK=AutoTokenizer.from_pretrained(ROOT/'data/embeddings/all-MiniLM-L6-v2',local_files_only=True)
# Cache key covers data, windowing and pretrained behavior checkpoints.
key=hashlib.sha256((hashlib.sha256((DATA/'primary.parquet').read_bytes()).hexdigest()+json.dumps({k:PLAN[k] for k in ['context_tokens','stride','max_chunks','max_chars','behavior_checkpoints']},sort_keys=True)).encode()).hexdigest()
cache_ok=(CACHE/'complete.json').exists() and json.loads((CACHE/'complete.json').read_text()).get('key')==key
if not cache_ok:
 status(state='tokenizing',test_used=False)
 chunks=[];masks=np.zeros((len(df),32),bool);coverage=[]
 for i,text in enumerate(df.skill_text):
  tok=TOK.encode(text[:100000],add_special_tokens=False,truncation=False);starts=[];a=0
  while a<len(tok):
   starts.append(a)
   if a+126>=len(tok):break
   a+=110
  if not starts:starts=[0]
  selected=starts if len(starts)<=32 else [starts[k] for k in np.linspace(0,len(starts)-1,32,dtype=int)]
  for j,a in enumerate(selected):chunks.append((i,j,TOK.build_inputs_with_special_tokens(tok[a:a+126])));masks[i,j]=True
  covered=0;end=0
  for a in selected:b=min(a+126,len(tok));covered+=max(0,b-max(a,end));end=max(end,b)
  coverage.append(dict(benchmark_id=ids[i],total_tokens=len(tok),all_chunks=len(starts),used_chunks=len(selected),token_coverage=covered/max(1,len(tok))))
 np.savez_compressed(CACHE/'index.npz',ids=ids,mask=masks);pd.DataFrame(coverage).to_csv(CACHE/'coverage.csv',index=False)
 with gzip.open(CACHE/'chunk_token_ids.jsonl.gz','wt') as f:
  for item in chunks:f.write(json.dumps(item)+'\n')
 for checkpoint,views in [('frozen_encoder_external',['original_384','frozen_security_projection_128']),('finetune_attributes_only',['attributes_only_128']),('finetune_external',['security_behavior_128','security_backbone_384'])]:
  net=BehaviorEncoder().to(DEVICE);net.load_state_dict(torch.load(BEHAVIOR/f'{checkpoint}.pt',map_location='cpu',weights_only=True));net.eval()
  arrays={v:np.lib.format.open_memmap(CACHE/f'{v}.npy',mode='w+',dtype=np.float16,shape=(len(df),32,PLAN['views'][v])) for v in views}
  for v in arrays:arrays[v][:]=0
  with torch.no_grad():
   for start in range(0,len(chunks),96):
    batch=chunks[start:start+96];inp=TOK.pad({'input_ids':[item[2] for item in batch]},padding=True,return_tensors='pt');inp={k:v.to(DEVICE) for k,v in inp.items()}
    z,_,base=net(inp);z=z.cpu().numpy();base=base.cpu().numpy()
    for k,(doc,slot,_) in enumerate(batch):
     for view,array in arrays.items():array[doc,slot]=base[k] if view in ['original_384','security_backbone_384'] else z[k]
    if start%(96*100)==0:status(state='encoding',checkpoint=checkpoint,chunks_done=start,chunks_total=len(chunks),test_used=False)
  for a in arrays.values():a.flush()
  del arrays,net
  if DEVICE=='mps':torch.mps.empty_cache()
 save(CACHE/'complete.json',{'key':key,'chunks':len(chunks),'documents':len(df),'ids_sha256':hashlib.sha256('|'.join(ids).encode()).hexdigest(),'dtype':'float16 storage, float32 training'})
 del chunks
idx=np.load(CACHE/'index.npz');assert np.array_equal(ids,idx['ids']);mask=idx['mask']
SPLITS={}
for protocol in PLAN['protocols']:
 s=pd.read_parquet(DATA/'splits'/f'{protocol}.parquet');SPLITS[protocol]={p:np.array([idmap[b] for b in s.loc[s['split'].eq(p),'benchmark_id'] if b in idmap]) for p in ['train','validation','test']}
def metrics(truth,s,t):
 p=s>=t;tn,fp,fn,tp=confusion_matrix(truth,p,labels=[0,1]).ravel()
 return dict(macro_f1=float(f1_score(truth,p,average='macro')),precision=float(precision_score(truth,p,zero_division=0)),recall=float(tp/(tp+fn)),fpr=float(fp/(fp+tn)),roc_auc=float(roc_auc_score(truth,s)),pr_auc=float(average_precision_score(truth,s)),tn=int(tn),fp=int(fp),fn=int(fn),tp=int(tp))
def threshold(truth,s):
 p=np.sort(s[truth==1])[::-1];return float(p[min(len(p)-1,int(np.ceil(.956*len(p)))-1)])
class MIL(nn.Module):
 def __init__(self,d,pooling):
  super().__init__();self.pooling=pooling;self.proj=nn.Linear(d,128);self.pos=nn.Embedding(32,128);self.context=nn.TransformerEncoder(nn.TransformerEncoderLayer(128,4,256,.1,batch_first=True),1,enable_nested_tensor=False);self.score=nn.Linear(128,1);self.head=nn.Linear(128,1)
 def forward(self,x,m):
  h=self.proj(x)+self.pos(torch.arange(32,device=x.device));h=self.context(h,src_key_padding_mask=~m)
  if self.pooling=='max':z=h.masked_fill(~m[:,:,None],float('-inf')).max(1).values
  else:w=self.score(h).squeeze(-1).masked_fill(~m,float('-inf')).softmax(1);z=(h*w[:,:,None]).sum(1)
  return self.head(z).squeeze(-1)
def score(net,X,indices):
 net.eval();values=[]
 with torch.no_grad():
  for k in range(0,len(indices),32):
   ix=indices[k:k+32];x=torch.as_tensor(np.asarray(X[ix],np.float32),device=DEVICE);m=torch.as_tensor(mask[ix],device=DEVICE);values.extend(net(x,m).cpu().numpy())
 return np.asarray(values)
validation=[];history=[]
try:
 for view,d in PLAN['views'].items():
  X=np.load(CACHE/f'{view}.npy',mmap_mode='r')
  for protocol,parts in SPLITS.items():
   tr,va=parts['train'],parts['validation'];weights=torch.tensor(len(tr)/(2*np.bincount(y[tr])),device=DEVICE,dtype=torch.float32)
   for seed in PLAN['seed']:
    for pool in PLAN['pooling_candidates']:
     torch.manual_seed(seed);rng=np.random.default_rng(seed);net=MIL(d,pool).to(DEVICE);opt=torch.optim.AdamW(net.parameters(),lr=1e-3,weight_decay=.01);best=-1;state=None;stale=0
     for epoch in range(6):
      status(state='training',view=view,protocol=protocol,seed=seed,pooling=pool,epoch=epoch+1,test_used=False);net.train();order=rng.permutation(tr);total=0
      for k in range(0,len(order),32):
       ix=order[k:k+32];x=torch.as_tensor(np.asarray(X[ix],np.float32),device=DEVICE);m=torch.as_tensor(mask[ix],device=DEVICE);truth=torch.as_tensor(y[ix],device=DEVICE,dtype=torch.float32);logits=net(x,m);loss=(F.binary_cross_entropy_with_logits(logits,truth,reduction='none')*weights[truth.long()]).mean();opt.zero_grad();loss.backward();nn.utils.clip_grad_norm_(net.parameters(),1);opt.step();total+=float(loss.detach().cpu())*len(ix)
      sv=score(net,X,va);f1=metrics(y[va],sv,0)['macro_f1'];history.append(dict(view=view,protocol=protocol,seed=seed,pooling=pool,epoch=epoch+1,train_loss=total/len(tr),val_macro_f1=f1))
      if f1>best:best=f1;state={k:v.detach().cpu().clone() for k,v in net.state_dict().items()};stale=0
      else:stale+=1
      if stale>=2:break
     net.load_state_dict(state);sv=score(net,X,va);t=threshold(y[va],sv);matched=metrics(y[va],sv,t);name=f'{protocol}__{seed}__{view}__{pool}';torch.save(state,RUN/f'{name}.pt');np.savez_compressed(RUN/f'{name}_validation.npz',ids=ids[va],y=y[va],scores=sv)
     validation.append(dict(protocol=protocol,seed=seed,view=view,pooling=pool,dim=d,threshold_for_target=t,val_target_recall=matched['recall'],val_target_fpr=matched['fpr'],**metrics(y[va],sv,0)));pd.DataFrame(validation).to_csv(RUN/'validation_results.csv',index=False);pd.DataFrame(history).to_csv(RUN/'history.csv',index=False)
     del net,opt
  del X
 selections=[]
 for (protocol,seed,view),g in pd.DataFrame(validation).groupby(['protocol','seed','view']):
  for policy in ['high_recall','macro_f1']:
   cols=['val_target_fpr','macro_f1','pooling'] if policy=='high_recall' else ['macro_f1','fpr','pooling'];ascending=[True,False,False] if policy=='high_recall' else [False,True,False]
   chosen=g.sort_values(cols,ascending=ascending).iloc[0].to_dict();chosen['policy']=policy;chosen['selected_threshold']=chosen['threshold_for_target'] if policy=='high_recall' else 0.;selections.append(chosen)
 pd.DataFrame(selections).to_csv(RUN/'validation_selections.csv',index=False);status(state='testing',test_used=True,selection_used_test=False);results=[]
 for r in selections:
  view=r['view'];protocol=r['protocol'];seed=int(r['seed']);pool=r['pooling'];te=SPLITS[protocol]['test'];X=np.load(CACHE/f'{view}.npy',mmap_mode='r');name=f'{protocol}__{seed}__{view}__{pool}';net=MIL(int(r['dim']),pool).to(DEVICE);net.load_state_dict(torch.load(RUN/f'{name}.pt',map_location='cpu',weights_only=True));sv=score(net,X,te);va=SPLITS[protocol]['validation'];previous=np.load(RUN/f'{name}_validation.npz')['scores'];delta=float(np.max(np.abs(previous-score(net,X,va))));assert delta<1e-5
  results.append(dict(protocol=protocol,seed=seed,view=view,pooling=pool,policy=r['policy'],threshold=r['selected_threshold'],**metrics(y[te],sv,r['selected_threshold']),selection_used_test=False,max_validation_score_delta=delta));np.savez_compressed(RUN/f'{name}_{r["policy"]}_test.npz',ids=ids[te],y=y[te],scores=sv,threshold=r['selected_threshold']);pd.DataFrame(results).to_csv(RUN/'test_results.csv',index=False)
  del net,X
 # Fixed, already evaluated TF-IDF baseline. No new threshold search or refit.
 old=Path(json.loads((ROOT/'experiments/skillgate/latest_run.json').read_text())['run'])/'selected_test'
 for protocol,parts in SPLITS.items():
  te=parts['test']
  for seed in PLAN['seed']:
   z=np.load(old/f'{protocol}__{seed}__A_word_svm.npz',allow_pickle=True);assert np.array_equal(z['ids'].astype(str),ids[te])
   for policy,t in [('macro_f1',0.),('high_recall',float(z['matched_threshold']))]:results.append(dict(protocol=protocol,seed=seed,view='TFIDF_SVM_reference',pooling='none',policy=policy,threshold=t,**metrics(y[te],z['scores'],t),selection_used_test=False,max_validation_score_delta=0.))
 pd.DataFrame(results).to_csv(RUN/'test_results.csv',index=False);status(state='complete',test_used=True,selection_used_test=False,validation_models=len(validation),test_rows=len(results),encoder_finetuned_on_benchmark=False)
except BaseException as e:status(state='failed',error=repr(e));traceback.print_exc();raise
