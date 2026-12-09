"""Train fastText/custom Transformer and MiniLM on the same ExData groups.
All train/validation decisions fixed before scoring either locked evaluation set.
"""
from pathlib import Path
import os,json,time,hashlib,math,gc,traceback
import numpy as np,pandas as pd,torch,joblib
from torch.nn import functional as F
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.svm import LinearSVC
from sklearn.metrics import confusion_matrix,f1_score,precision_score,roc_auc_score,average_precision_score
from threadpoolctl import threadpool_limits
from models import build,ROOT,FT_CHECKPOINT,ML_CHECKPOINT
HOME=Path(__file__).resolve().parent;RUN=HOME/'runs/20261203_exdata_01';CACHE=HOME/'cache/20261203_inputs';START=time.time();DEVICE='mps' if torch.backends.mps.is_available() else 'cpu'
if (RUN/'training_status.json').exists():raise SystemExit('Existing training run; no silent repeat.')
threadpool_limits(4);torch.set_num_threads(4)
def save(name,obj):
 p=RUN/name;t=p.with_suffix(p.suffix+'.tmp');t.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n');t.replace(p)
def status(**kw):
 x=dict(seconds=round(time.time()-START,2),device=DEVICE,**kw);save('training_status.json',x);print(json.dumps(x),flush=True)
PLAN={'seed':42,'protocol':'ExData group-disjoint train/validation; fixed official test + external weak-normal holdout','models':['fasttext_original','minilm384'],'initialization':'Security behavior stage only; no prior skill-trained weights. Same final Linear128to1 head initial weights.','fasttext':'Fixed pretrained compressed English300D; original custom2-layer128D Transformer,token attention,chunk attention; all custom body parameters trainable','minilm':'Security-pretrained MiniLM all6 layers/embeddings trainable; token mean+L2 to384D; Linear128+position+documentTransformer+attention+classifier trainable','max_chars':100000,'max_chunks':16,'ft_window':512,'ft_stride':448,'minilm_window':128,'minilm_stride':110,'context_note':'Same document IDs and cap, different native tokenizers/windows by architecture; this compares systems, not pure encoder replacement. Coverage reported.','epochs':2,'effective_batch_docs':32,'desired_microbatch_docs':{'fasttext_original':4,'minilm384':8},'optimizer':'AdamW weight_decay.01,clip1; FT3e-4; MiniLM encoder1e-5/document3e-4,10%warmup then linear decay','loss':'class-balanced BCE from train counts, no validation/test resampling','selection':'Minimum validation FPR at validation TPR>=.956; tie higher macro F1 then earlier trained epoch. Default logit0 also reported.','svm_reference':'Same train split TF-IDF word1,2,min_df2,max_df.995,max_features120000,sublinear_tf,LinearSVC C1 balanced; fixed config','evaluation':'Official test metrics separate from new external weak-normal flag rate. Pooled holdout descriptive only. No retraining/test tuning.','weak_labels':'Additional normal records are mostly weak_static; predicted-malicious rate is disagreement with weak labels, not independently verified FPR.','test_reuse':'Official test was inspected in prior experiments; new external holdout was not used for model selection.','source_sha256':{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in [Path(__file__),HOME/'models.py',HOME/'prepare.py',HOME/'cache_inputs.py']},'initial_checkpoint_sha256':{'fasttext_security':hashlib.sha256(FT_CHECKPOINT.read_bytes()).hexdigest(),'minilm_security':hashlib.sha256(ML_CHECKPOINT.read_bytes()).hexdigest()}}
save('training_plan.json',PLAN);status(state='waiting_input_cache',test_used=False)
try:
 while not (CACHE/'complete.json').exists():
  if (CACHE/'status.json').exists():
   try:state=json.loads((CACHE/'status.json').read_text())
   except json.JSONDecodeError:time.sleep(2);continue
   if state['state']=='failed':raise RuntimeError(state)
  time.sleep(3)
 meta=pd.read_parquet(CACHE/'metadata.parquet');ids=np.load(CACHE/'ids.npy');assert np.array_equal(ids,meta.benchmark_id.to_numpy(str));y=meta.label.to_numpy(int);parts={s:np.flatnonzero(meta.split.eq(s).to_numpy()) for s in ['train','validation','test','external_eval']};tr,va=parts['train'],parts['validation'];counts=np.bincount(y[tr],minlength=2);weights=torch.tensor(len(tr)/(2*counts),device=DEVICE,dtype=torch.float32)
 save('split_class_counts.json',{s:{'n':len(ix),'normal':int((y[ix]==0).sum()),'malicious':int((y[ix]==1).sum()),'groups':int(meta.iloc[ix].group_id.nunique())} for s,ix in parts.items()})
 arrays={kind:{'ids':np.load(CACHE/f'{prefix}_chunk_ids.npy',mmap_mode='r'),'lengths':np.load(CACHE/f'{prefix}_chunk_lengths.npy'),'refs':np.load(CACHE/f'{prefix}_document_chunks.npy')} for kind,prefix in [('fasttext_original','ft'),('minilm384','minilm')]};ft_vectors=np.load(CACHE/'ft_vectors.npy',mmap_mode='r');assert np.all(ft_vectors[0]==0)
 def batch(kind,ix):
  a=arrays[kind];refs=a['refs'][ix];valid=refs>=0;selected=refs[valid];length=int(a['lengths'][selected].max());tokens=np.asarray(a['ids'][selected,:length],np.int64);token_mask=np.arange(length)[None,:]<a['lengths'][selected,None];slots=np.flatnonzero(valid.reshape(-1))
  if kind=='fasttext_original':
   embeddings=np.asarray(ft_vectors[tokens],np.float32)
   return torch.as_tensor(embeddings,device=DEVICE),torch.as_tensor(token_mask,device=DEVICE),torch.as_tensor(slots,device=DEVICE),torch.as_tensor(valid,device=DEVICE)
  batch_ids=np.zeros((len(ix)*32,length),np.int64);batch_attention=np.zeros_like(batch_ids);batch_ids[slots]=tokens;batch_attention[slots]=token_mask
  return torch.as_tensor(batch_ids.reshape(len(ix),32,length),device=DEVICE),torch.as_tensor(batch_attention.reshape(len(ix),32,length),device=DEVICE),torch.as_tensor(valid,device=DEVICE)
 def predict(net,kind,ix):
  net.eval();scores=[]
  with torch.no_grad():
   for i in range(0,len(ix),8):scores.extend(net(*batch(kind,ix[i:i+8])).cpu().numpy())
  return np.asarray(scores)
 def metrics(truth,s,t):
  p=s>=t;tn,fp,fn,tp=confusion_matrix(truth,p,labels=[0,1]).ravel();out=dict(n=len(truth),macro_f1=float(f1_score(truth,p,average='macro',labels=[0,1],zero_division=0)),recall=float(tp/(tp+fn)) if tp+fn else None,fpr=float(fp/(fp+tn)) if fp+tn else None,precision=float(precision_score(truth,p,zero_division=0)),tn=int(tn),fp=int(fp),fn=int(fn),tp=int(tp))
  if len(set(truth))==2:out.update(roc_auc=float(roc_auc_score(truth,s)),pr_auc=float(average_precision_score(truth,s)))
  else:out.update(macro_f1=None,recall=None,precision=None,roc_auc=None,pr_auc=None)
  return out
 def threshold(truth,s):
  p=np.sort(s[truth==1])[::-1];return float(p[min(len(p)-1,int(np.ceil(.956*len(p)))-1)])
 # Cheap matched-data SVM baseline; no evaluation-set scores yet.
 status(state='fitting_svm_reference',test_used=False);prepared=pd.read_parquet(RUN/'prepared.parquet',columns=['benchmark_id','text']).set_index('benchmark_id');texts=prepared.loc[ids,'text'].tolist();del prepared
 vectorizer=TfidfVectorizer(ngram_range=(1,2),min_df=2,max_df=.995,max_features=120000,sublinear_tf=True,strip_accents='unicode',dtype=np.float32);X=vectorizer.fit_transform([texts[i][:100000] for i in tr]);svm=LinearSVC(C=1,class_weight='balanced',max_iter=6000,random_state=42);svm.fit(X,y[tr]);vs=svm.decision_function(vectorizer.transform([texts[i][:100000] for i in va]));svm_threshold=threshold(y[va],vs);joblib.dump({'vectorizer':vectorizer,'classifier':svm,'threshold':svm_threshold},RUN/'tfidf_svm.joblib');np.savez_compressed(RUN/'tfidf_svm_validation.npz',ids=ids[va],y=y[va],scores=vs);save('svm_validation.json',dict(threshold=svm_threshold,default_metrics=metrics(y[va],vs,0),target_metrics=metrics(y[va],vs,svm_threshold)));del X,svm,vectorizer,vs;gc.collect()
 history=[];fixed=[];audits=[]
 for kind in PLAN['models']:
  net=build(kind).to(DEVICE);encoder_initial={k:v.detach().cpu().clone() for k,v in net.encoder().state_dict().items()};micro=PLAN['desired_microbatch_docs'][kind];stress=[]
  # Hardware-only capacity check on train documents, no optimizer update or test data.
  worst=tr[np.argsort((arrays[kind]['refs'][tr]>=0).sum(1))[::-1]]
  while True:
   try:
    net.train();net.zero_grad();logit=net(*batch(kind,worst[:micro]));dummy=F.binary_cross_entropy_with_logits(logit,torch.tensor(y[worst[:micro]],device=DEVICE,dtype=torch.float32));dummy.backward();net.zero_grad(set_to_none=True);stress.append({'microbatch':micro,'result':'passed'});break
   except RuntimeError as e:
    if 'out of memory' not in str(e).lower() or micro==1:raise
    stress.append({'microbatch':micro,'result':'out_of_memory_no_update'});net.zero_grad(set_to_none=True)
    if DEVICE=='mps':torch.mps.empty_cache()
    micro=max(1,micro//2)
  save(f'{kind}_hardware_check.json',{'attempts':stress,'microbatch_docs':micro});torch.manual_seed(42)
  optimizer=torch.optim.AdamW(net.optimizer_groups(),weight_decay=.01);total_steps=math.ceil(len(tr)/32)*2;warm=max(1,int(total_steps*.1));scheduler=torch.optim.lr_scheduler.LambdaLR(optimizer,lambda step:min((step+1)/warm,max(0.,(total_steps-step)/max(1,total_steps-warm)))) if kind=='minilm384' else None
  bestkey=None;chosen=None;best_state=None;firstgrad=0.
  for epoch in [1,2]:
   net.train();order=np.random.default_rng(42+epoch).permutation(tr);loss_total=0.
   for step,start in enumerate(range(0,len(order),32)):
    effective=order[start:start+32];optimizer.zero_grad()
    for offset in range(0,len(effective),micro):
     ix=effective[offset:offset+micro];truth=torch.tensor(y[ix],device=DEVICE,dtype=torch.float32);logits=net(*batch(kind,ix));loss=(F.binary_cross_entropy_with_logits(logits,truth,reduction='none')*weights[truth.long()]).sum()/len(effective);loss.backward();loss_total+=float(loss.detach().cpu())*len(effective)
    if step==0:
     grad=sum(float((p.grad.detach()**2).sum().cpu()) for p in net.encoder().parameters() if p.grad is not None)**.5;assert grad>0;firstgrad=max(firstgrad,grad)
    torch.nn.utils.clip_grad_norm_(net.parameters(),1);optimizer.step()
    if scheduler:scheduler.step()
    if step%25==0:status(state='training',model=kind,epoch=epoch,processed=min(start+32,len(tr)),total=len(tr),encoder_first_step_grad_norm=firstgrad,test_used=False)
   status(state='validating',model=kind,epoch=epoch,test_used=False);sv=predict(net,kind,va);t=threshold(y[va],sv);target=metrics(y[va],sv,t);default=metrics(y[va],sv,0.);row=dict(model=kind,epoch=epoch,train_loss=loss_total/len(tr),threshold=t,target_recall=target['recall'],target_fpr=target['fpr'],**default);history.append(row);pd.DataFrame(history).to_csv(RUN/'validation_history.csv',index=False);np.savez_compressed(RUN/f'{kind}_epoch{epoch}_validation.npz',ids=ids[va],y=y[va],scores=sv);torch.save({k:v.detach().cpu() for k,v in net.state_dict().items()},RUN/f'{kind}_epoch{epoch}.pt')
   key=(target['fpr'],-default['macro_f1'],epoch)
   if bestkey is None or key<bestkey:bestkey=key;chosen=row;best_state={k:v.detach().cpu().clone() for k,v in net.state_dict().items()}
   print(json.dumps(row),flush=True)
  update=sum(float(((v.detach().cpu()-encoder_initial[k])**2).sum()) for k,v in net.encoder().state_dict().items() if v.dtype.is_floating_point)**.5;assert update>0;audits.append(dict(model=kind,encoder_first_step_gradient=firstgrad,last_encoder_update_l2=update,epochs=2,train_rows=len(tr),microbatch_docs=micro,trainable_parameters=sum(p.numel() for p in net.parameters() if p.requires_grad),fasttext_vectors_trainable=False));pd.DataFrame(audits).to_csv(RUN/'training_audit.csv',index=False)
  torch.save(best_state,RUN/f'{kind}_selected.pt');fixed.append(dict(model=kind,selected_epoch=chosen['epoch'],threshold=chosen['threshold'],validation_target_fpr=chosen['target_fpr'],validation_macro_f1=chosen['macro_f1']));pd.DataFrame(fixed).to_csv(RUN/'fixed_selections.csv',index=False);del net,optimizer,best_state,encoder_initial
  if scheduler:del scheduler
  gc.collect()
  if DEVICE=='mps':torch.mps.empty_cache()
 # All neural models and SVM thresholds fixed before any locked-set predictions/metrics.
 save('fixed_evaluation_plan.json',{'neural':fixed,'svm_threshold':svm_threshold,'evaluation_sets':['test','external_eval','pooled_holdout'],'policies':['high_recall','default_0'],'selection_used_test':False});results=[]
 for r in fixed:
  kind=r['model'];status(state='evaluating',model=kind,test_used=True,selection_used_test=False);net=build(kind).to(DEVICE);net.load_state_dict(torch.load(RUN/f'{kind}_selected.pt',map_location='cpu',weights_only=True));sv=predict(net,kind,va);prior=np.load(RUN/f'{kind}_epoch{r["selected_epoch"]}_validation.npz')['scores'];delta=float(abs(sv-prior).max());assert delta<1e-5
  subsets={s:parts[s] for s in ['test','external_eval']};subsets['pooled_holdout']=np.r_[parts['test'],parts['external_eval']];cache={}
  for splitname,ix in subsets.items():
   status(state='evaluating',model=kind,evaluation_split=splitname,test_used=True,selection_used_test=False)
   scores=np.r_[cache['test'],cache['external_eval']] if splitname=='pooled_holdout' else predict(net,kind,ix);cache[splitname]=scores
   for policy,t in [('high_recall',r['threshold']),('default_0',0.)]:
    results.append(dict(model=kind,split=splitname,policy=policy,selected_epoch=r['selected_epoch'],threshold=t,**metrics(y[ix],scores,t),max_validation_score_delta=delta,selection_used_test=False));np.savez_compressed(RUN/f'{kind}_{splitname}_{policy}.npz',ids=ids[ix],y=y[ix],scores=scores,threshold=t,groups=meta.iloc[ix].group_id.to_numpy(str));pd.DataFrame(results).to_csv(RUN/'evaluation_results.csv',index=False)
  del net;gc.collect()
  if DEVICE=='mps':torch.mps.empty_cache()
 fitted=joblib.load(RUN/'tfidf_svm.joblib');score_cache={}
 for splitname,ix in [('test',parts['test']),('external_eval',parts['external_eval']),('pooled_holdout',np.r_[parts['test'],parts['external_eval']])]:
  scores=np.r_[score_cache['test'],score_cache['external_eval']] if splitname=='pooled_holdout' else fitted['classifier'].decision_function(fitted['vectorizer'].transform([texts[i][:100000] for i in ix]));score_cache[splitname]=scores
  for policy,t in [('high_recall',svm_threshold),('default_0',0.)]:
   results.append(dict(model='tfidf_svm',split=splitname,policy=policy,selected_epoch=None,threshold=t,**metrics(y[ix],scores,t),max_validation_score_delta=0.,selection_used_test=False));np.savez_compressed(RUN/f'tfidf_svm_{splitname}_{policy}.npz',ids=ids[ix],y=y[ix],scores=scores,threshold=t,groups=meta.iloc[ix].group_id.to_numpy(str))
 pd.DataFrame(results).to_csv(RUN/'evaluation_results.csv',index=False);status(state='complete',test_used=True,selection_used_test=False,neural_models=2,evaluation_rows=len(results),train_rows=len(tr),validation_rows=len(va),test_rows=len(parts['test']),external_rows=len(parts['external_eval']))
except BaseException as e:status(state='failed',error=repr(e));traceback.print_exc();raise
