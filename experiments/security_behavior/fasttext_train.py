"""Two-stage fastText + original custom Transformer experiment, no pretrained Transformer.
Stage1 security attribute/contrastive learning; Stage2 official skill supervision.
"""
from pathlib import Path
import json,time,math,hashlib,traceback
import numpy as np,pandas as pd,torch
from torch.nn import functional as F
from sklearn.metrics import confusion_matrix,f1_score,accuracy_score,precision_score,roc_auc_score,average_precision_score
from threadpoolctl import threadpool_limits
from fasttext_model import FastTextSkillModel,ROOT
from fasttext_prepare import prepare,read,CACHE
HOME=Path(__file__).resolve().parent;RUN=HOME/'runs/20261203_fasttext_two_stage_01';RUN.mkdir(parents=True,exist_ok=True)
if (RUN/'status.json').exists():raise SystemExit('Existing run; no silent repeat.')
threadpool_limits(4);torch.set_num_threads(4);DEVICE='mps' if torch.backends.mps.is_available() else 'cpu';START=time.time()
def save(name,obj):
 p=RUN/name;t=p.with_suffix(p.suffix+'.tmp');t.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n');t.replace(p)
def status(**kw):
 row=dict(seconds=round(time.time()-START,2),device=DEVICE,**kw);save('status.json',row);print(json.dumps(row),flush=True)
PLAN={'protocol':'source_disjoint','seed':42,'arms':['direct_skill_training','security_pretrain_then_skill'],'architecture':'Original scripts/skill_model.py: frozen fastText300 -> learned Linear300to128 -> learned512-position embeddings -> 2layer128D Transformer,4heads,FFN512 -> token attention -> chunk attention -> Linear128to1','pretrained_transformer':False,'fasttext_trainable':False,'tokens':'original case-sensitive regex;512-token chunks,stride448,max32 uniformly selected;trim padding only','pretrain':'same synthetic attributes + deepset injection + MITRE title-description alignment used in prior behavior study','pretrain_epochs_max':12,'pretrain_patience':3,'pretrain_lr':3e-4,'pretrain_batch':24,'pretrain_loss':'mean4attributeCE + .5 cosine triplet hinge margin.2 + .05 positive alignment + .2 injectionCE + .1 symmetric MITRE InfoNCE temp.1','pretrain_selection':'mean of polarity/authority/target macroF1 and matched-order triplet accuracy, equal weight; validation only','skill_epochs_max':3,'skill_lr':3e-4,'skill_effective_batch':16,'skill_microbatch_docs':2,'skill_loss':'class-balanced BCE; AdamW weight_decay.01;gradclip1','skill_selection':'minimum validation FPR at validation TPR>=.956, ties greater macroF1 then earlier epoch; choose trained epoch1..3','comparison':'same randomly initialized document classifier head, architecture, fastText table, training split and training budget; pretrained body vs random body','test_policy':'Only after both arms fixed; previously inspected test reused, single-seed exploratory comparison','source_sha256':{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in [Path(__file__),HOME/'fasttext_model.py',HOME/'fasttext_prepare.py',ROOT/'scripts/skill_model.py']}}
save('plan.json',PLAN);status(state='waiting_fixed_fasttext_cache',test_used=False)
try:
 while (CACHE/'progress.json').exists():
  cache_state=json.loads((CACHE/'progress.json').read_text())
  if cache_state['state']=='complete':break
  if cache_state['state']=='failed':raise RuntimeError(cache_state)
  time.sleep(3)
 C=prepare(status);vectors=np.load(C/'word_vectors.npy',mmap_mode='r');assert np.isfinite(vectors).all();assert np.all(vectors[0]==0)
 inputs=np.load(C/'chunk_ids.npy',mmap_mode='r');lengths=np.load(C/'chunk_lengths.npy');doc_chunks=np.load(C/'document_chunks.npy');ids=np.load(C/'document_ids.npy');aux=json.loads((C/'aux_tokens.json').read_text())
 D=ROOT/'data/raw/MaliciousSkillBench';df=pd.read_parquet(D/'primary.parquet');df=df.loc[df.text_available & df.skill_text.notna()].reset_index(drop=True);assert np.array_equal(ids,df.benchmark_id.to_numpy(str));y=pd.to_numeric(df.label).to_numpy(int);idmap={b:i for i,b in enumerate(ids)}
 split=pd.read_parquet(D/'splits/source_disjoint.parquet');parts={p:np.array([idmap[b] for b in split.loc[split['split'].eq(p),'benchmark_id'] if b in idmap]) for p in ['train','validation','test']};tr,va,te=(parts[p] for p in ['train','validation','test']);assert set(tr).isdisjoint(va) and set(tr).isdisjoint(te)
 save('split_counts.json',{p:{'n':len(ix),'normal':int((y[ix]==0).sum()),'malicious':int((y[ix]==1).sum())} for p,ix in parts.items()})
 def batch_text(texts):
  lists=[aux[t] for t in texts];L=max(map(len,lists));a=np.zeros((len(lists),L),np.int64);mask=np.zeros_like(a,bool)
  for i,tokens in enumerate(lists):a[i,:len(tokens)]=tokens;mask[i,:len(tokens)]=True
  return torch.as_tensor(a,device=DEVICE),torch.as_tensor(mask,device=DEVICE),torch.arange(len(lists),device=DEVICE),torch.ones((len(lists),1),device=DEVICE,dtype=torch.bool)
 def batch_docs(ix):
  refs=doc_chunks[ix];valid=refs>=0;refs_flat=refs[valid];L=int(lengths[refs_flat].max());a=np.asarray(inputs[refs_flat,:L],np.int64);mask=np.arange(L)[None,:]<lengths[refs_flat,None];slots=np.flatnonzero(valid.reshape(-1))
  return torch.as_tensor(a.copy(),device=DEVICE),torch.as_tensor(mask,device=DEVICE),torch.as_tensor(slots,device=DEVICE),torch.as_tensor(valid,device=DEVICE)
 def encode_text(net,texts):
  net.eval();values=[]
  with torch.no_grad():
   for i in range(0,len(texts),48):_,doc=net(*batch_text(texts[i:i+48]));values.append(F.normalize(doc,dim=-1).cpu().numpy())
  return np.concatenate(values)
 def score_docs(net,indices):
  net.eval();values=[]
  with torch.no_grad():
   for i in range(0,len(indices),4):logits,_=net(*batch_docs(indices[i:i+4]));values.extend(logits.cpu().numpy())
  return np.asarray(values)
 def metric(truth,s,t):
  pred=s>=t;tn,fp,fn,tp=confusion_matrix(truth,pred,labels=[0,1]).ravel()
  return dict(macro_f1=float(f1_score(truth,pred,average='macro')),precision=float(precision_score(truth,pred,zero_division=0)),recall=float(tp/(tp+fn)),fpr=float(fp/(fp+tn)),roc_auc=float(roc_auc_score(truth,s)),pr_auc=float(average_precision_score(truth,s)),tn=int(tn),fp=int(fp),fn=int(fn),tp=int(tp))
 def target_threshold(truth,s):
  pos=np.sort(s[truth==1])[::-1];return float(pos[min(len(pos)-1,int(np.ceil(.956*len(pos)))-1)])
 triples=read('triplets');pt=[r for r in triples if r['split']=='train'];pv=[r for r in triples if r['split']=='validation'];injection=[r for r in read('injection') if r['split']=='train'];techniques=[r for r in read('techniques') if r['split']=='train'];AXES=['polarity','authority','target'];ATTR=AXES+['action']
 def behavior_evaluate(net,records):
  positives={r['anchor']:r['positive'] for r in records};a=encode_text(net,[r['anchor'] for r in records]);p=encode_text(net,[r['positive'] for r in records]);pos=(a*p).sum(1);m={}
  for axis in AXES:
   n=encode_text(net,[positives[r['negatives'][axis]] for r in records]);negative=(a*n).sum(1);m[axis+'_pair_accuracy']=float((pos>negative).mean())
  predictions={k:[] for k in ATTR};net.eval()
  with torch.no_grad():
   for i in range(0,len(records),48):
    _,doc=net(*batch_text([r['anchor'] for r in records[i:i+48]]))
    for k in ATTR:predictions[k].extend(net.attributes[k](doc).argmax(-1).cpu().tolist())
  for k in ATTR:m[k+'_accuracy']=float(accuracy_score([r[k] for r in records],predictions[k]));m[k+'_macro_f1']=float(f1_score([r[k] for r in records],predictions[k],average='macro'))
  m['pair_accuracy_mean']=float(np.mean([m[k+'_pair_accuracy'] for k in AXES]));m['selection_score']=.5*np.mean([m[k+'_macro_f1'] for k in AXES])+.5*m['pair_accuracy_mean'];return m
 # Security stage: original custom body, with temporary task heads; malware head remains identical to baseline.
 torch.manual_seed(42);net=FastTextSkillModel(np.asarray(vectors)).to(DEVICE)
 initial_head={k:v.detach().cpu().clone() for k,v in net.body.head.state_dict().items()}
 for p in net.body.head.parameters():p.requires_grad=False
 optimizer=torch.optim.AdamW([p for p in net.parameters() if p.requires_grad],lr=3e-4,weight_decay=.01);rng=np.random.default_rng(42);pre_history=[];best=-1.;best_state=None;stale=0
 for epoch in range(1,13):
  net.train();order=rng.permutation(len(pt));total=0.
  for step,start in enumerate(range(0,len(order),24)):
   rows=[pt[i] for i in order[start:start+24]];n=len(rows);texts=[r['anchor'] for r in rows]+[r['positive'] for r in rows]+[r['negatives'][r['negative_axis']] for r in rows];_,doc=net(*batch_text(texts));z=F.normalize(doc,dim=-1)
   loss=sum(F.cross_entropy(net.attributes[k](doc[:n]),torch.tensor([r[k] for r in rows],device=DEVICE)) for k in ATTR)/len(ATTR);a,p,ng=z[:n],z[n:2*n],z[2*n:];loss=loss+.5*F.relu(.2+(a*ng).sum(1)-(a*p).sum(1)).mean()+.05*(1-(a*p).sum(1)).mean()
   ib=[injection[i] for i in rng.choice(len(injection),16,replace=False)];_,ivec=net(*batch_text([r['text'] for r in ib]));loss=loss+.2*F.cross_entropy(net.attributes['injection'](ivec),torch.tensor([r['label'] for r in ib],device=DEVICE))
   tb=[];seen=set()
   for i in rng.permutation(len(techniques)):
    if techniques[i]['family'] in seen:continue
    seen.add(techniques[i]['family']);tb.append(techniques[i])
    if len(tb)==12:break
   _,tv=net(*batch_text([r['name'] for r in tb]+[r['text'] for r in tb]));tv=F.normalize(tv,dim=-1);sim=tv[:12]@tv[12:].T/.1;loss=loss+.05*(F.cross_entropy(sim,torch.arange(12,device=DEVICE))+F.cross_entropy(sim.T,torch.arange(12,device=DEVICE)))
   optimizer.zero_grad();loss.backward();torch.nn.utils.clip_grad_norm_(net.parameters(),1);optimizer.step();total+=float(loss.detach().cpu())*n
   if step%15==0:status(state='security_pretraining',epoch=epoch,step=step,test_used=False)
  m=behavior_evaluate(net,pv);pre_history.append(dict(epoch=epoch,train_loss=total/len(pt),**m));pd.DataFrame(pre_history).to_csv(RUN/'pretrain_history.csv',index=False)
  if m['selection_score']>best:best=m['selection_score'];best_state={k:v.detach().cpu().clone() for k,v in net.state_dict().items()};stale=0
  else:stale+=1
  print(json.dumps(pre_history[-1]),flush=True)
  if stale>=3:break
 net.load_state_dict(best_state);assert all(torch.equal(v,net.body.head.state_dict()[k].cpu()) for k,v in initial_head.items());torch.save(best_state,RUN/'security_pretrained.pt');save('pretrain_selection.json',{'best_validation_score':best,'selected_epoch':int(max(pre_history,key=lambda r:r['selection_score'])['epoch']),'malware_head_untrained_and_identical_to_baseline':True,'fasttext_frozen':True});del net,optimizer,best_state
 if DEVICE=='mps':torch.mps.empty_cache()
 # Skill stage: all trainable original-body layers update in both arms; fixed embeddings never update.
 skill_history=[];fixed=[];audit=[]
 for arm in PLAN['arms']:
  torch.manual_seed(42);net=FastTextSkillModel(np.asarray(vectors)).to(DEVICE)
  if arm=='security_pretrain_then_skill':net.load_state_dict(torch.load(RUN/'security_pretrained.pt',map_location='cpu',weights_only=True))
  for p in net.attributes.parameters():p.requires_grad=False
  for p in net.body.parameters():p.requires_grad=True
  assert all(torch.equal(v,net.body.head.state_dict()[k].cpu()) for k,v in initial_head.items())
  initial={k:v.detach().cpu().clone() for k,v in net.body.state_dict().items()}
  opt=torch.optim.AdamW(net.body.parameters(),lr=3e-4,weight_decay=.01);weights=torch.tensor(len(tr)/(2*np.bincount(y[tr])),device=DEVICE,dtype=torch.float32);bestkey=None;chosen=None;best_state=None;stale=0;maxgrad=0.
  for epoch in range(1,4):
   net.train();order=np.random.default_rng(42+epoch).permutation(tr);total=0.
   for step,start in enumerate(range(0,len(order),16)):
    effective=order[start:start+16];opt.zero_grad()
    for offset in range(0,len(effective),2):
     ix=effective[offset:offset+2];truth=torch.tensor(y[ix],device=DEVICE,dtype=torch.float32);logits,_=net(*batch_docs(ix));loss=(F.binary_cross_entropy_with_logits(logits,truth,reduction='none')*weights[truth.long()]).sum()/len(effective);loss.backward();total+=float(loss.detach().cpu())*len(effective)
    if step==0:
     grad=sum(float((p.grad.detach()**2).sum().cpu()) for p in net.body.encoder.parameters() if p.grad is not None)**.5;assert grad>0;maxgrad=max(maxgrad,grad)
    torch.nn.utils.clip_grad_norm_(net.body.parameters(),1);opt.step()
    if step%25==0:status(state='skill_training',arm=arm,epoch=epoch,processed_documents=min(start+16,len(tr)),total_documents=len(tr),encoder_gradient_norm=maxgrad,test_used=False)
   status(state='skill_validation',arm=arm,epoch=epoch,test_used=False);scores=score_docs(net,va);t=target_threshold(y[va],scores);m=metric(y[va],scores,0);target=metric(y[va],scores,t);row=dict(arm=arm,epoch=epoch,train_loss=total/len(tr),threshold_for_target=t,target_recall=target['recall'],target_fpr=target['fpr'],**m);skill_history.append(row);pd.DataFrame(skill_history).to_csv(RUN/'skill_validation_history.csv',index=False);np.savez_compressed(RUN/f'{arm}_epoch{epoch}_validation.npz',ids=ids[va],y=y[va],scores=scores)
   key=(target['fpr'],-m['macro_f1'],epoch)
   if bestkey is None or key<bestkey:bestkey=key;chosen=row;best_state={k:v.detach().cpu().clone() for k,v in net.state_dict().items()};stale=0
   else:stale+=1
   print(json.dumps(row),flush=True)
   if stale>=2:break
  last_update=sum(float(((v.detach().cpu()-initial[k])**2).sum()) for k,v in net.body.state_dict().items() if v.dtype.is_floating_point)**.5
  assert last_update>0 and not net.word_vectors.requires_grad
  audit.append(dict(arm=arm,last_body_update_l2=last_update,encoder_gradient_norm=maxgrad,fasttext_trainable=False,body_trainable_parameters=sum(p.numel() for p in net.body.parameters()),selected_epoch=chosen['epoch'],epochs_trained=epoch));pd.DataFrame(audit).to_csv(RUN/'training_audit.csv',index=False)
  torch.save(best_state,RUN/f'{arm}_selected.pt');fixed.append(dict(arm=arm,selected_epoch=chosen['epoch'],threshold=chosen['threshold_for_target'],validation_target_fpr=chosen['target_fpr'],validation_macro_f1=chosen['macro_f1']));pd.DataFrame(fixed).to_csv(RUN/'fixed_selections.csv',index=False);del net,opt,best_state,initial
  if DEVICE=='mps':torch.mps.empty_cache()
 save('fixed_test_plan.json',{'skill_models':fixed,'policies':['high_recall','default_0'],'test_used_for_selection':False,'semantic_checkpoint':'security_pretrained.pt selected on semantic validation only'})
 # Fixed semantic checkpoint test, then fixed skill models. No test-based selection.
 status(state='semantic_test',test_used=True);torch.manual_seed(42);net=FastTextSkillModel(np.asarray(vectors)).to(DEVICE);net.load_state_dict(torch.load(RUN/'security_pretrained.pt',map_location='cpu',weights_only=True));semtest=behavior_evaluate(net,[r for r in triples if r['split']=='test']);save('semantic_test.json',dict(n=432,**semtest,notes='Synthetic disjoint templates/objects only; not skill accuracy. Matched-order pair comparison.'));del net
 if DEVICE=='mps':torch.mps.empty_cache()
 results=[]
 for r in fixed:
  arm=r['arm'];status(state='skill_test',arm=arm,test_used=True);torch.manual_seed(42);net=FastTextSkillModel(np.asarray(vectors)).to(DEVICE);net.load_state_dict(torch.load(RUN/f'{arm}_selected.pt',map_location='cpu',weights_only=True));scores=score_docs(net,te);sv=score_docs(net,va);before=np.load(RUN/f'{arm}_epoch{r["selected_epoch"]}_validation.npz')['scores'];delta=float(np.max(abs(sv-before)));assert delta<1e-5
  for policy,t in [('high_recall',r['threshold']),('default_0',0.)]:
   results.append(dict(model=arm,policy=policy,selected_epoch=r['selected_epoch'],threshold=t,**metric(y[te],scores,t),max_validation_score_delta=delta,selection_used_test=False));np.savez_compressed(RUN/f'{arm}_{policy}_test.npz',ids=ids[te],y=y[te],scores=scores,threshold=t);pd.DataFrame(results).to_csv(RUN/'test_results.csv',index=False)
  del net
  if DEVICE=='mps':torch.mps.empty_cache()
 old=Path(json.loads((ROOT/'experiments/skillgate/latest_run.json').read_text())['run'])/'selected_test';z=np.load(old/'source_disjoint__42__A_word_svm.npz',allow_pickle=True);assert np.array_equal(z['ids'].astype(str),ids[te])
 for policy,t in [('high_recall',float(z['matched_threshold'])),('default_0',0.)]:results.append(dict(model='TFIDF_SVM_reference',policy=policy,selected_epoch=None,threshold=t,**metric(y[te],z['scores'],t),max_validation_score_delta=0.,selection_used_test=False))
 # Previously measured MiniLM result is context, not a same-tokenizer controlled comparison.
 prev=HOME/'runs/20261203_joint_01';minilm=pd.read_csv(prev/'test_results.csv');reference=minilm.loc[minilm.view.eq('security_backbone_384')&minilm.checkpoint.eq('validation_selected')]
 for rr in reference.to_dict('records'):results.append(dict(model='MiniLM384_joint_historical',**{k:v for k,v in rr.items() if k not in ['view','checkpoint']}))
 pd.DataFrame(results).to_csv(RUN/'test_results.csv',index=False);status(state='complete',test_used=True,selection_used_test=False,fasttext_trainable=False,pretrained_transformer_used=False,skill_arms=2,test_rows=len(results),protocol='source_disjoint',seed=42)
except BaseException as e:status(state='failed',error=repr(e));traceback.print_exc();raise
