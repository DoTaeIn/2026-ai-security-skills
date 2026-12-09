"""Train an initial 128D behavior encoder; synthetic diagnostics are not skill accuracy."""
from pathlib import Path
import json,os,time,random,hashlib,copy
import numpy as np,pandas as pd,torch
from torch.nn import functional as F
from transformers import AutoTokenizer
from sklearn.metrics import accuracy_score,f1_score
from threadpoolctl import threadpool_limits
from model import BehaviorEncoder,ROOT
HOME=Path(__file__).resolve().parent;DATA=ROOT/'data/processed/security_behavior';RUN=HOME/'runs/20261203_behavior_01';RUN.mkdir(parents=True,exist_ok=True)
if (RUN/'status.json').exists():raise SystemExit('Existing run; no silent repeat.')
threadpool_limits(4);torch.set_num_threads(4);random.seed(42);np.random.seed(42);torch.manual_seed(42)
DEVICE='mps' if torch.backends.mps.is_available() else 'cpu';TOK=AutoTokenizer.from_pretrained(ROOT/'data/embeddings/all-MiniLM-L6-v2',local_files_only=True)
START=time.time()
def save(name,obj):(RUN/name).write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n')
def status(**kw):save('status.json',dict(seconds=round(time.time()-START,2),**kw))
status(state='loading',device=DEVICE)
PLAN={'seed':42,'device':DEVICE,'max_tokens':128,'behavior_dim':128,'epochs_max':6,'batch_size':24,'early_stopping':2,'encoder_lr':2e-5,'heads_lr':1e-3,'loss':'mean of 4 attribute CE + 0.5 triplet hinge(margin .2) + .05 positive consistency; external model adds .2 injection CE + .1 MITRE in-batch title-description contrastive(temp .1)','variants':['frozen_encoder_external','finetune_attributes_only','finetune_external'],'selection':'validation: mean of 3 attribute macro F1 and mean single-axis triplet accuracy, equal weight; no test selection','test_policy':'test read for all variants only after final checkpoints fixed','limits':['synthetic held-out templates and objects, not real-world skill detection','authority is text claim, not verified permission','target is a coarse resource type, not span extraction','one seed exploratory; no claim of robust improvement','no MaliciousSkillBench labels used'],'source_hashes':{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in HOME.glob('*.py')}}
save('plan.json',PLAN)
def read(name):return [json.loads(l) for l in (DATA/f'{name}.jsonl').read_text().splitlines()]
# Hold synthetic and external test out of training and checkpoint selection.
all_triplets=read('triplets');all_inj=read('injection');all_tech=read('techniques')
tr=[r for r in all_triplets if r['split']=='train'];va=[r for r in all_triplets if r['split']=='validation'];inj=[r for r in all_inj if r['split']=='train'];tech=[r for r in all_tech if r['split']=='train'];iv=[r for r in all_inj if r['split']=='validation']
AXES=['polarity','authority','target'];ATTR=AXES+['action']
# Cache tokenization only, never fitted label-dependent representations.
cache={}
def tokens(texts):
 for t in texts:
  if t not in cache:cache[t]=TOK(t,truncation=True,max_length=128,padding=False)
 b=TOK.pad([cache[t] for t in texts],padding=True,return_tensors='pt');return {k:v.to(DEVICE) for k,v in b.items()}
def encode(net,texts,base=False):
 net.eval();out=[]
 with torch.no_grad():
  for i in range(0,len(texts),48):
   z,_,b=net(tokens(texts[i:i+48]));out.append((b if base else z).cpu().numpy())
 return np.concatenate(out)
def evaluate(net,records,split,variant,base=False):
 anchors=[r['anchor'] for r in records];positive=[r['positive'] for r in records];az=encode(net,anchors,base);pz=encode(net,positive,base);pos=(az*pz).sum(1);pair_rows=[];metrics={}
 for axis in AXES:
  nz=encode(net,[r['negatives'][axis] for r in records],base);negative=(az*nz).sum(1);correct=pos>negative
  metrics[f'{axis}_pair_accuracy']=float(correct.mean());metrics[f'{axis}_cosine_gap']=float((pos-negative).mean())
  pair_rows.extend(dict(variant=variant,split=split,id=r['id'],axis=axis,positive_similarity=float(p),negative_similarity=float(n),correct=bool(c)) for r,p,n,c in zip(records,pos,negative,correct))
 if not base:
  predictions={k:[] for k in ATTR}
  net.eval()
  with torch.no_grad():
   for i in range(0,len(records),48):
    _,heads,_=net(tokens(anchors[i:i+48]))
    for k in ATTR:predictions[k].extend(heads[k].argmax(-1).cpu().tolist())
  for k in ATTR:
   truth=[r[k] for r in records];metrics[f'{k}_accuracy']=float(accuracy_score(truth,predictions[k]));metrics[f'{k}_macro_f1']=float(f1_score(truth,predictions[k],average='macro'))
 metrics['pair_accuracy_mean']=float(np.mean([metrics[f'{k}_pair_accuracy'] for k in AXES]))
 if not base:metrics['selection_score']=.5*np.mean([metrics[f'{k}_macro_f1'] for k in AXES])+.5*metrics['pair_accuracy_mean']
 return dict(variant=variant,split=split,n=len(records),**metrics),pair_rows,az
hist=[];fixed=[]
try:
 for variant in PLAN['variants']:
  torch.manual_seed(42);np.random.seed(42);random.seed(42);rng=np.random.default_rng(42)
  net=BehaviorEncoder(frozen=variant.startswith('frozen')).to(DEVICE)
  opt=torch.optim.AdamW([{'params':[p for p in net.encoder.parameters() if p.requires_grad],'lr':2e-5},{'params':list(net.projection.parameters())+list(net.heads.parameters()),'lr':1e-3}],weight_decay=.01)
  best=-1;state=None;stale=0
  for epoch in range(6):
   net.train();order=rng.permutation(len(tr));total=0
   for step,start in enumerate(range(0,len(tr),24)):
    batch=[tr[i] for i in order[start:start+24]];n=len(batch);texts=[r['anchor'] for r in batch]+[r['positive'] for r in batch]+[r['negatives'][r['negative_axis']] for r in batch]
    z,heads,_=net(tokens(texts));loss=sum(F.cross_entropy(heads[k][:n],torch.tensor([r[k] for r in batch],device=DEVICE)) for k in ATTR)/len(ATTR)
    a,p,ng=z[:n],z[n:2*n],z[2*n:];loss=loss+.5*F.relu(.2+(a*ng).sum(1)-(a*p).sum(1)).mean()+.05*(1-(a*p).sum(1)).mean()
    if variant!='finetune_attributes_only':
     ib=[inj[j] for j in rng.choice(len(inj),min(16,len(inj)),replace=False)];_,ih,_=net(tokens([r['text'] for r in ib]));loss=loss+.2*F.cross_entropy(ih['injection'],torch.tensor([r['label'] for r in ib],device=DEVICE))
     # No two members of the same technique family are used as in-batch negatives.
     tb=[];seen=set()
     for j in rng.permutation(len(tech)):
      if tech[j]['family'] in seen:continue
      seen.add(tech[j]['family']);tb.append(tech[j])
      if len(tb)>=12:break
     tz,_,_=net(tokens([r['name'] for r in tb]+[r['text'] for r in tb]));ntech=len(tb);sim=tz[:ntech]@tz[ntech:].T/.1
     loss=loss+.1*(F.cross_entropy(sim,torch.arange(ntech,device=DEVICE))+F.cross_entropy(sim.T,torch.arange(ntech,device=DEVICE)))/2
    opt.zero_grad();loss.backward();torch.nn.utils.clip_grad_norm_(net.parameters(),1);opt.step();total+=float(loss.detach().cpu())*n
    if step%15==0:status(state='training',variant=variant,epoch=epoch+1,step=step,device=DEVICE)
   m,_,_=evaluate(net,va,'validation',variant);row=dict(epoch=epoch+1,train_loss=total/len(tr),**m);hist.append(row);pd.DataFrame(hist).to_csv(RUN/'history.csv',index=False);print(json.dumps(row),flush=True)
   if m['selection_score']>best:
    best=m['selection_score'];state={k:v.detach().cpu().clone() for k,v in net.state_dict().items()};stale=0
   else:stale+=1
   if stale>=2:break
   net.train()
  net.load_state_dict(state);net.save(RUN/variant,{'variant':variant,'behavior_dim':128,'best_validation_selection_score':best,'attributes':json.loads((DATA/'metadata.json').read_text())['labels'],'encoder':'all-MiniLM-L6-v2 updated only for finetune variants','max_tokens':128,'seed':42})
  # Save full state to restore exact selected checkpoint.
  torch.save(state,RUN/f'{variant}.pt');fixed.append({'variant':variant,'best_validation_score':best})
  del net,opt
  if DEVICE=='mps':torch.mps.empty_cache()
 save('fixed_checkpoints.json',fixed);status(state='testing',device=DEVICE)
 test=[r for r in all_triplets if r['split']=='test'];results=[];pairs=[]
 # Untouched pretrained MiniLM, before security training, is a geometric baseline only.
 net=BehaviorEncoder().to(DEVICE)
 for split,records in [('validation',va),('test',test)]:
  m,pp,z=evaluate(net,records,split,'pretrained_raw_384',base=True);results.append(m);pairs.extend(pp)
 del net
 for spec in fixed:
  variant=spec['variant'];net=BehaviorEncoder().to(DEVICE);net.load_state_dict(torch.load(RUN/f'{variant}.pt',map_location='cpu',weights_only=True))
  for split,records in [('validation',va),('test',test)]:
   m,pp,z=evaluate(net,records,split,variant);results.append(m);pairs.extend(pp)
   np.savez_compressed(RUN/f'{variant}_{split}_vectors.npz',ids=np.array([r['id'] for r in records]),vectors=z)
  # External injection generalization is a separate task, not skill accuracy.
  if variant!='finetune_attributes_only':
   net.eval()
   for split,records in [('validation',iv),('test',[r for r in all_inj if r['split']=='test'])]:
    pred=[]
    with torch.no_grad():
     for i in range(0,len(records),48):
      _,h,_=net(tokens([r['text'] for r in records[i:i+48]]));pred.extend(h['injection'].argmax(-1).cpu().tolist())
    pd.DataFrame([dict(variant=variant,split=split,n=len(records),accuracy=accuracy_score([r['label'] for r in records],pred),macro_f1=f1_score([r['label'] for r in records],pred,average='macro'))]).to_csv(RUN/f'{variant}_injection_{split}.csv',index=False)
  del net
  if DEVICE=='mps':torch.mps.empty_cache()
 pd.DataFrame(results).to_csv(RUN/'semantic_results.csv',index=False);pd.DataFrame(pairs).to_csv(RUN/'pair_predictions.csv',index=False)
 status(state='complete',device=DEVICE,models=len(fixed),test_used=True,benchmark_labels_used=False)
 print(pd.DataFrame(results).to_string(index=False),flush=True)
except BaseException as e:
 status(state='failed',error=repr(e),device=DEVICE);raise
