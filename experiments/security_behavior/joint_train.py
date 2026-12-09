"""Unfreeze encoder and MIL on all source-disjoint skill train documents.
Initial checkpoints are from the completed frozen transfer experiment. No test tuning.
"""
from pathlib import Path
import os,json,time,gzip,hashlib,math,traceback,copy
import numpy as np,pandas as pd,torch
from torch.nn import functional as F
from sklearn.metrics import confusion_matrix,f1_score,precision_score,roc_auc_score,average_precision_score
from threadpoolctl import threadpool_limits
from joint_model import JointSkillModel
from model import ROOT
HOME=Path(__file__).resolve().parent;PARENT=HOME/'runs/20261203_skill_transfer_01';BEHAVIOR=HOME/'runs/20261203_behavior_01';RUN=HOME/'runs/20261203_joint_01';RUN.mkdir(parents=True,exist_ok=True)
if (RUN/'status.json').exists():raise SystemExit('Existing run; no automatic repeat.')
CACHE=HOME/'cache/skill_128_v1';TOKENS=CACHE/'joint_input_ids.npy';ATTENTION=CACHE/'joint_attention.npy'
START=time.time();DEVICE='mps' if torch.backends.mps.is_available() else 'cpu';threadpool_limits(4);torch.set_num_threads(4)
def save(name,obj):
 p=RUN/name;q=p.with_suffix(p.suffix+'.tmp');q.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n');q.replace(p)
def status(**kw):
 s=dict(seconds=round(time.time()-START,2),device=DEVICE,**kw);save('status.json',s);print(json.dumps(s),flush=True)
PLAN={'protocol':'source_disjoint','seed':42,'views':['original_384','security_behavior_128','security_backbone_384'],'train_policy':'All available exact-text official source-disjoint training documents; no train subsampling','max_tokens':128,'max_chunks':32,'chunk_indices':'same cached token IDs as prior frozen study','init':'Warm-start same-view source-disjoint seed42 MIL pooling chosen in prior validation high-recall policy; raw or external behavior encoder as appropriate','trainable':'All 6 MiniLM transformer layers + word/position embeddings + document Transformer/pooling/classifier; behavior projection also trainable for128D branch. Auxiliary behavior attribute heads unused and frozen.','epochs':2,'microbatch_docs':4,'effective_batch_docs':32,'encoder_lr':1e-5,'document_projection_lr':1e-4,'optimizer':'AdamW weight_decay .01; linear warmup10%, decay; balanced BCE; gradient clip1','selection':'lowest full-validation FPR at target validation TPR>=.956; ties higher macro F1, then earlier epoch; initial frozen epoch0 is allowed fallback','test':'Compare all frozen epoch0, final epoch2, and validation-selected checkpoints after all training/configuration fixed. Test reused from earlier studies, exploratory only.','scope':'One seed and source-disjoint primary protocol, not three-protocol/three-seed confirmation','source_sha256':{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in [Path(__file__),HOME/'joint_model.py',HOME/'model.py']}}
save('plan.json',PLAN);status(state='preparing_tokens',test_used=False)
idx=np.load(CACHE/'index.npz');ids=idx['ids'];mask=idx['mask'];shape=(*mask.shape,128)
if not TOKENS.exists() or not ATTENTION.exists() or not (CACHE/'joint_tokens_complete.json').exists():
 tokenmap=np.lib.format.open_memmap(TOKENS,mode='w+',dtype=np.int32,shape=shape);attnmap=np.lib.format.open_memmap(ATTENTION,mode='w+',dtype=np.uint8,shape=shape);tokenmap[:]=0;attnmap[:]=0
 with gzip.open(CACHE/'chunk_token_ids.jsonl.gz','rt') as f:
  for line in f:
   doc,slot,tokens=json.loads(line);assert len(tokens)<=128;tokenmap[doc,slot,:len(tokens)]=tokens;attnmap[doc,slot,:len(tokens)]=1
 tokenmap.flush();attnmap.flush();del tokenmap,attnmap
 (CACHE/'joint_tokens_complete.json').write_text(json.dumps({'shape':shape,'token_source_sha256':hashlib.sha256((CACHE/'chunk_token_ids.jsonl.gz').read_bytes()).hexdigest()})+'\n')
inputs=np.load(TOKENS,mmap_mode='r');attention=np.load(ATTENTION,mmap_mode='r')
DATA=ROOT/'data/raw/MaliciousSkillBench';df=pd.read_parquet(DATA/'primary.parquet');df=df.loc[df.text_available & df.skill_text.notna()].reset_index(drop=True);assert np.array_equal(ids,df.benchmark_id.to_numpy(str));y=pd.to_numeric(df.label).to_numpy(int);idmap={b:i for i,b in enumerate(ids)}
split=pd.read_parquet(DATA/'splits/source_disjoint.parquet');parts={p:np.array([idmap[b] for b in split.loc[split['split'].eq(p),'benchmark_id'] if b in idmap]) for p in ['train','validation','test']};tr,va,te=(parts[p] for p in ['train','validation','test']);assert set(tr).isdisjoint(va) and set(tr).isdisjoint(te)
save('split_counts.json',{p:{'n':len(ix),'normal':int((y[ix]==0).sum()),'malicious':int((y[ix]==1).sum())} for p,ix in parts.items()})
selections=pd.read_csv(PARENT/'validation_selections.csv');history=[];audits=[];fixed=[]
def batch(ix):
 a=np.asarray(inputs[ix]);b=np.asarray(attention[ix]);valid=mask[ix];length=int(b.sum(-1).max());return torch.as_tensor(a[:,:,:length].copy(),device=DEVICE,dtype=torch.long),torch.as_tensor(b[:,:,:length].copy(),device=DEVICE,dtype=torch.long),torch.as_tensor(valid,device=DEVICE)
def predict(net,ix):
 net.eval();values=[]
 with torch.no_grad():
  for i in range(0,len(ix),8):values.extend(net(*batch(ix[i:i+8])).cpu().numpy())
 return np.asarray(values)
def metric(truth,s,t):
 p=s>=t;tn,fp,fn,tp=confusion_matrix(truth,p,labels=[0,1]).ravel();return dict(macro_f1=float(f1_score(truth,p,average='macro')),precision=float(precision_score(truth,p,zero_division=0)),recall=float(tp/(tp+fn)),fpr=float(fp/(fp+tn)),roc_auc=float(roc_auc_score(truth,s)),pr_auc=float(average_precision_score(truth,s)),tn=int(tn),fp=int(fp),fn=int(fn),tp=int(tp))
def threshold(truth,s):
 pos=np.sort(s[truth==1])[::-1];return float(pos[min(len(pos)-1,int(np.ceil(.956*len(pos)))-1)])
def init(view):
 row=selections.loc[selections.protocol.eq('source_disjoint')&selections.seed.eq(42)&selections.policy.eq('high_recall')&selections.view.eq(view)].iloc[0];pool=row.pooling;behavior=None if view=='original_384' else BEHAVIOR/'finetune_external.pt';mil=PARENT/f'source_disjoint__42__{view}__{pool}.pt';torch.manual_seed(42);return JointSkillModel(view,pool,behavior,mil).to(DEVICE),pool
try:
 for view in PLAN['views']:
  net,pool=init(view);encoder_initial={k:v.detach().cpu().clone() for k,v in net.behavior.encoder.state_dict().items()};projection_initial={k:v.detach().cpu().clone() for k,v in net.behavior.projection.state_dict().items()}
  weights=torch.as_tensor(len(tr)/(2*np.bincount(y[tr])),device=DEVICE,dtype=torch.float32)
  encoder_params=[p for p in net.behavior.encoder.parameters() if p.requires_grad];other_params=[p for n,p in net.named_parameters() if not n.startswith('behavior.encoder.') and p.requires_grad]
  opt=torch.optim.AdamW([{'params':encoder_params,'lr':1e-5},{'params':other_params,'lr':1e-4}],weight_decay=.01)
  steps_per_epoch=math.ceil(len(tr)/32);total_steps=steps_per_epoch*2;warmup=max(1,int(total_steps*.1));scheduler=torch.optim.lr_scheduler.LambdaLR(opt,lambda step:min((step+1)/warmup,max(0.,(total_steps-step)/max(1,total_steps-warmup))))
  bestkey=None;best_epoch=0;best_state=None;grad_seen=0.;rows=[]
  for epoch in range(3):
   if epoch>0:
    net.train();order=np.random.default_rng(42+epoch).permutation(tr);total_loss=0;processed=0
    for step,start in enumerate(range(0,len(order),32)):
     effective=order[start:start+32];opt.zero_grad()
     for offset in range(0,len(effective),4):
      ix=effective[offset:offset+4];truth=torch.as_tensor(y[ix],device=DEVICE,dtype=torch.float32);logits=net(*batch(ix));loss=(F.binary_cross_entropy_with_logits(logits,truth,reduction='none')*weights[truth.long()]).sum()/len(effective);loss.backward();total_loss+=float(loss.detach().cpu())*len(effective)
     if step==0:
      encgrad=sum(float((p.grad.detach()**2).sum().cpu()) for p in encoder_params if p.grad is not None)**.5;grad_seen=max(grad_seen,encgrad);assert encgrad>0,'Encoder gradient is zero; joint training withheld.'
     torch.nn.utils.clip_grad_norm_(net.parameters(),1);opt.step();scheduler.step();processed+=len(effective)
     if step%10==0:status(state='joint_training',view=view,epoch=epoch,train_documents_processed=processed,train_documents_total=len(tr),effective_step=step,encoder_first_step_grad_norm=grad_seen,test_used=False)
    train_loss=total_loss/len(tr)
   else:train_loss=None
   status(state='validating',view=view,epoch=epoch,test_used=False);sv=predict(net,va);t=threshold(y[va],sv);high=metric(y[va],sv,t);m=metric(y[va],sv,0);row=dict(view=view,pooling=pool,epoch=epoch,train_loss=train_loss,threshold_for_target=t,val_target_recall=high['recall'],val_target_fpr=high['fpr'],**m);rows.append(row);history.append(row);pd.DataFrame(history).to_csv(RUN/'validation_history.csv',index=False);np.savez_compressed(RUN/f'{view}_epoch{epoch}_validation.npz',ids=ids[va],y=y[va],scores=sv)
   key=(high['fpr'],-m['macro_f1'],epoch)
   if bestkey is None or key<bestkey:bestkey=key;best_epoch=epoch;best_state={k:v.detach().cpu().clone() for k,v in net.state_dict().items()}
   if epoch in [0,2]:torch.save({k:v.detach().cpu() for k,v in net.state_dict().items()},RUN/f'{view}_epoch{epoch}.pt')
   print(json.dumps(row),flush=True)
  encoder_l2=sum(float(((v.detach().cpu()-encoder_initial[k])**2).sum()) for k,v in net.behavior.encoder.state_dict().items() if v.dtype.is_floating_point)**.5
  projection_l2=sum(float(((v.detach().cpu()-projection_initial[k])**2).sum()) for k,v in net.behavior.projection.state_dict().items() if v.dtype.is_floating_point)**.5
  assert encoder_l2>0;audits.append(dict(view=view,encoder_first_step_gradient_norm=grad_seen,last_encoder_weight_update_l2=encoder_l2,last_projection_update_l2=projection_l2,selected_epoch=best_epoch,train_documents_per_epoch=len(tr),epochs_trained=2));pd.DataFrame(audits).to_csv(RUN/'encoder_update_audit.csv',index=False)
  torch.save(best_state,RUN/f'{view}_selected.pt');chosen=rows[best_epoch];fixed.append(dict(view=view,pooling=pool,selected_epoch=best_epoch,selected_threshold=chosen['threshold_for_target'],selected_default_threshold=0.,selected_val_target_fpr=chosen['val_target_fpr'],selected_val_macro_f1=chosen['macro_f1'],final_threshold=rows[2]['threshold_for_target'],initial_threshold=rows[0]['threshold_for_target']))
  pd.DataFrame(fixed).to_csv(RUN/'fixed_selections.csv',index=False);del net,opt,scheduler,best_state,encoder_initial,projection_initial
  if DEVICE=='mps':torch.mps.empty_cache()
 # Configurations fixed for all models before test inference.
 save('fixed_test_plan.json',{'selections':fixed,'policies':['high_recall','default_0'],'checkpoints':['initial_frozen_epoch0','final_joint_epoch2','validation_selected'],'test_selection':False});status(state='testing',test_used=True,selection_used_test=False);results=[]
 for r in fixed:
  view=r['view'];net,_=init(view)
  for kind,file,ep,t in [('initial_frozen_epoch0',f'{view}_epoch0.pt',0,r['initial_threshold']),('final_joint_epoch2',f'{view}_epoch2.pt',2,r['final_threshold']),('validation_selected',f'{view}_selected.pt',r['selected_epoch'],r['selected_threshold'])]:
   status(state='testing',view=view,checkpoint=kind,test_used=True,selection_used_test=False);net.load_state_dict(torch.load(RUN/file,map_location='cpu',weights_only=True));scores=predict(net,te);validation=predict(net,va);previous=np.load(RUN/f'{view}_epoch{ep}_validation.npz')['scores'];delta=float(np.max(np.abs(previous-validation)));assert delta<1e-5
   for policy,threshold_value in [('high_recall',t),('default_0',0.)]:
    results.append(dict(view=view,checkpoint=kind,selected_epoch=ep,policy=policy,threshold=threshold_value,**metric(y[te],scores,threshold_value),max_validation_score_delta=delta,selection_used_test=False));np.savez_compressed(RUN/f'{view}_{kind}_{policy}_test.npz',ids=ids[te],y=y[te],scores=scores,threshold=threshold_value);pd.DataFrame(results).to_csv(RUN/'test_results.csv',index=False)
  del net
  if DEVICE=='mps':torch.mps.empty_cache()
 old=Path(json.loads((ROOT/'experiments/skillgate/latest_run.json').read_text())['run'])/'selected_test';z=np.load(old/'source_disjoint__42__A_word_svm.npz',allow_pickle=True);assert np.array_equal(z['ids'].astype(str),ids[te])
 for policy,t in [('high_recall',float(z['matched_threshold'])),('default_0',0.)]:results.append(dict(view='TFIDF_SVM_reference',checkpoint='unchanged_reference',selected_epoch=None,policy=policy,threshold=t,**metric(y[te],z['scores'],t),max_validation_score_delta=0.,selection_used_test=False))
 pd.DataFrame(results).to_csv(RUN/'test_results.csv',index=False);status(state='complete',test_used=True,selection_used_test=False,encoder_jointly_trained=True,views=3,epochs_each=2,test_rows=len(results),seed=42,protocol='source_disjoint')
except BaseException as e:status(state='failed',error=repr(e));traceback.print_exc();raise
