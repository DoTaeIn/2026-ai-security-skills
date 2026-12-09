"""Post-training train/validation/test gap diagnostic, never used for selection.
Fixed stratified 512-document training sample. Existing validation/test scores reused.
"""
from pathlib import Path
import json,time
import numpy as np,pandas as pd,torch
from sklearn.model_selection import train_test_split
from sklearn.metrics import f1_score,confusion_matrix
from threadpoolctl import threadpool_limits
from joint_model import JointSkillModel
from model import ROOT
H=Path(__file__).resolve().parent;R=H/'runs/20261203_joint_01';C=H/'cache/skill_128_v1'
def status(**kw):(R/'overfit_status.json').write_text(json.dumps(kw,indent=2)+'\n')
status(state='waiting_training')
while True:
 state=json.loads((R/'status.json').read_text())
 if state['state']=='complete':break
 if state['state']=='failed':raise RuntimeError(state)
 time.sleep(15)
threadpool_limits(4);torch.set_num_threads(4);device='mps' if torch.backends.mps.is_available() else 'cpu';status(state='auditing',device=device)
idx=np.load(C/'index.npz');ids=idx['ids'];cm=idx['mask'];inputs=np.load(C/'joint_input_ids.npy',mmap_mode='r');att=np.load(C/'joint_attention.npy',mmap_mode='r')
df=pd.read_parquet(ROOT/'data/raw/MaliciousSkillBench/primary.parquet');df=df.loc[df.text_available & df.skill_text.notna()].reset_index(drop=True);assert np.array_equal(ids,df.benchmark_id.to_numpy(str));y=pd.to_numeric(df.label).to_numpy(int);idmap={b:i for i,b in enumerate(ids)}
split=pd.read_parquet(ROOT/'data/raw/MaliciousSkillBench/splits/source_disjoint.parquet');tr=np.array([idmap[b] for b in split.loc[split['split'].eq('train'),'benchmark_id'] if b in idmap]);sample,_=train_test_split(tr,train_size=512,random_state=20261203,stratify=y[tr]);pd.DataFrame({'benchmark_id':ids[sample],'label':y[sample]}).to_csv(R/'overfit_train_sample.csv',index=False)
selection=pd.read_csv(R/'fixed_selections.csv');test=pd.read_csv(R/'test_results.csv');weights=len(tr)/(2*np.bincount(y[tr]));rows=[]
def metrics(truth,s):
 pred=s>=0;tn,fp,fn,tp=confusion_matrix(truth,pred,labels=[0,1]).ravel();loss=np.logaddexp(0,s)-truth*s
 return dict(macro_f1=float(f1_score(truth,pred,average='macro')),recall=float(tp/(tp+fn)),fpr=float(fp/(fp+tn)),bce=float(loss.mean()),balanced_bce=float((loss*weights[truth]).mean()))
for r in selection.itertuples():
 net=JointSkillModel(r.view,r.pooling).to(device)
 for kind,file,epoch in [('initial_frozen_epoch0',f'{r.view}_epoch0.pt',0),('final_joint_epoch2',f'{r.view}_epoch2.pt',2),('validation_selected',f'{r.view}_selected.pt',r.selected_epoch)]:
  status(state='auditing',device=device,view=r.view,checkpoint=kind);net.load_state_dict(torch.load(R/file,map_location='cpu',weights_only=True));net.eval();score=[]
  with torch.no_grad():
   for start in range(0,len(sample),8):
    ix=sample[start:start+8];aa=np.asarray(att[ix]);length=int(aa.sum(-1).max());xx=np.asarray(inputs[ix]);batch=(torch.as_tensor(xx[:,:,:length].copy(),device=device,dtype=torch.long),torch.as_tensor(aa[:,:,:length].copy(),device=device,dtype=torch.long),torch.as_tensor(cm[ix],device=device));score.extend(net(*batch).cpu().numpy())
  sv=np.load(R/f'{r.view}_epoch{epoch}_validation.npz');tm=metrics(y[sample],np.array(score));vm=metrics(sv['y'],sv['scores']);te=test.loc[test.view.eq(r.view)&test.checkpoint.eq(kind)&test.policy.eq('default_0')].iloc[0]
  rows.append(dict(view=r.view,checkpoint=kind,epoch=int(epoch),train_sample_n=len(sample),train_macro_f1=tm['macro_f1'],validation_macro_f1=vm['macro_f1'],test_macro_f1=te.macro_f1,train_minus_validation_f1=tm['macro_f1']-vm['macro_f1'],validation_minus_test_f1=vm['macro_f1']-te.macro_f1,train_balanced_bce=tm['balanced_bce'],validation_balanced_bce=vm['balanced_bce'],diagnostic_used_for_selection=False));pd.DataFrame(rows).to_csv(R/'overfit_diagnostic.csv',index=False)
 del net
 if device=='mps':torch.mps.empty_cache()
status(state='complete',rows=len(rows),device=device,train_sample=512,selection_used=False);print(pd.DataFrame(rows).round(4).to_string(index=False))
