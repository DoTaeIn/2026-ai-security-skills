"""Frozen-score fusion. Calibration/selection split of validation; no test tuning."""
from pathlib import Path
import json,hashlib
import numpy as np,pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import train_test_split
from sklearn.metrics import confusion_matrix,f1_score,roc_auc_score,average_precision_score
ROOT=Path(__file__).resolve().parents[2];HOME=Path(__file__).resolve().parent
RUN=Path(json.loads((HOME/'latest_run.json').read_text())['run']);TEST=RUN/'selected_test';OUT=RUN/'svm_mil_fusion_20261203';OUT.mkdir(exist_ok=True)
if (OUT/'status.json').exists():raise SystemExit('Existing run; not repeating test evaluation.')
def save(name,data):(OUT/name).write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n')
save('plan.json',{'method':['weighted calibrated probabilities, MIL weight 0,.1,...,1','logistic stacking of two raw scores'], 'validation_split':'stratified 50% calibration / 50% selection, random_state=20261203+seed','target':'max(0.956, SVM-default recall on selection half)','selection':'lowest selection FPR subject to target TPR; tie prefer less MIL','calibration':'one-feature logistic regression per model, C=1, fit only calibration half; not refitted','stacking':'StandardScaler plus logistic regression C=1 fitted only calibration half; threshold from selection half','test':'previously inspected test reused for exploratory evaluation; not new independent confirmation','baselines':['SVM original threshold 0','SVM selection-half recall threshold','SVM old full-validation target threshold','MIL original threshold 0','SVM OR MIL and SVM AND MIL at original thresholds (controls)'],'source_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest()})
save('status.json',{'state':'validation_selection','test_used':False})
def metrics(y,s,t):
 p=s>=t;tn,fp,fn,tp=confusion_matrix(y,p,labels=[0,1]).ravel()
 return dict(macro_f1=float(f1_score(y,p,average='macro')),recall=float(tp/(tp+fn)),fpr=float(fp/(fp+tn)),tn=int(tn),fp=int(fp),fn=int(fn),tp=int(tp),roc_auc=float(roc_auc_score(y,s)),pr_auc=float(average_precision_score(y,s)))
def threshold(y,s,target):
 p=np.sort(s[y==1])[::-1];return float(p[min(len(p)-1,int(np.ceil(target*len(p)))-1)])
def load(where,protocol,seed,name):return np.load(where/f'{protocol}__{seed}__{name}.npz',allow_pickle=True)
sel=pd.read_csv(TEST/'validation_selections.csv');configs=[];grid=[];runtime=[]
from sklearn.preprocessing import StandardScaler
for r in sel.loc[sel.family.eq('H')].itertuples():
 a=load(RUN,r.protocol,r.seed,'A_word_svm');b=load(RUN,r.protocol,r.seed,r.experiment);assert np.array_equal(a['ids'],b['ids']) and np.array_equal(a['y'],b['y'])
 y=a['y'];X=np.column_stack([a['scores'],b['scores']]);cal,choose=train_test_split(np.arange(len(y)),test_size=.5,stratify=y,random_state=20261203+int(r.seed));target=max(.956,float((X[choose,0][y[choose]==1]>=0).mean()))
 calibrators=[LogisticRegression(C=1,max_iter=1000).fit(X[cal,j:j+1],y[cal]) for j in [0,1]]
 P=np.column_stack([m.predict_proba(X[choose,j:j+1])[:,1] for j,m in enumerate(calibrators)])
 candidates=[]
 for w in np.linspace(0,1,11):
  score=(1-w)*P[:,0]+w*P[:,1];t=threshold(y[choose],score,target);row=dict(protocol=r.protocol,seed=int(r.seed),mil_model=r.experiment,mil_weight=float(w),threshold=t,target_recall=target,**metrics(y[choose],score,t));grid.append(row);candidates.append(row)
 best=min(candidates,key=lambda c:(c['fpr'],c['mil_weight']));configs.append(dict(method='weighted',**best))
 sc=StandardScaler().fit(X[cal]);stack=LogisticRegression(C=1,max_iter=1000).fit(sc.transform(X[cal]),y[cal]);ss=stack.predict_proba(sc.transform(X[choose]))[:,1];st=threshold(y[choose],ss,target)
 configs.append(dict(method='stacking',protocol=r.protocol,seed=int(r.seed),mil_model=r.experiment,threshold=st,target_recall=target,**metrics(y[choose],ss,st)))
 runtime.append((r,calibrators,sc,stack,best,st,threshold(y[choose],X[choose,0],target),target))
 pd.DataFrame({'benchmark_id':a['ids'].astype(str),'validation_role':np.where(np.isin(np.arange(len(y)),cal),'calibration','selection')}).to_csv(OUT/f'{r.protocol}_{r.seed}_validation_roles.csv',index=False)
pd.DataFrame(configs).to_csv(OUT/'validation_selections.csv',index=False);pd.DataFrame(grid).to_csv(OUT/'validation_weight_grid.csv',index=False)
# All configurations saved before any test score/label is read by this script.
save('status.json',{'state':'testing','test_used':True,'selection_used_test':False});results=[];intervals=[]
import joblib
for r,calibrators,sc,stack,best,st,svmthreshold,target in runtime:
 a=load(TEST,r.protocol,r.seed,'A_word_svm');b=load(TEST,r.protocol,r.seed,r.experiment);assert np.array_equal(a['ids'],b['ids']) and np.array_equal(a['y'],b['y']);y=a['y'];X=np.column_stack([a['scores'],b['scores']]);P=np.column_stack([m.predict_proba(X[:,j:j+1])[:,1] for j,m in enumerate(calibrators)]);w=best['mil_weight'];baseline=metrics(y,X[:,0],0);baseline_pred=X[:,0]>=0
 methods=[('SVM_original',X[:,0],0),('SVM_same_selection',X[:,0],svmthreshold),('SVM_previous_val_target',X[:,0],float(a['matched_threshold'])),('MIL_original',X[:,1],0),('weighted',(1-w)*P[:,0]+w*P[:,1],best['threshold']),('stacking',stack.predict_proba(sc.transform(X))[:,1],st),('OR_control',((X[:,0]>=0)|(X[:,1]>=0)).astype(float),.5),('AND_control',((X[:,0]>=0)&(X[:,1]>=0)).astype(float),.5)]
 for method,score,t in methods:
  m=metrics(y,score,t);pred=score>=t;row=dict(protocol=r.protocol,seed=int(r.seed),mil_model=r.experiment,method=method,mil_weight=w if method=='weighted' else None,threshold=t,**m,recall_change_vs_original_svm=m['recall']-baseline['recall'],fpr_change_vs_original_svm=m['fpr']-baseline['fpr'],maintains_original_svm_recall=m['tp']>=baseline['tp'],reduces_original_svm_fpr=m['fp']<baseline['fp'],selection_used_test=False);results.append(row)
  np.savez_compressed(OUT/f'{r.protocol}__{r.seed}__{method}.npz',ids=a['ids'].astype(str),y=y,scores=score,threshold=t,predictions=pred)
  if method in ['weighted','stacking']:
   rng=np.random.default_rng(42);n=np.flatnonzero(y==0);p=np.flatnonzero(y==1);ni=rng.choice(n,(2000,len(n)),replace=True);pi=rng.choice(p,(2000,len(p)),replace=True);fpdelta=pred[ni].mean(1)-baseline_pred[ni].mean(1);tpdelta=pred[pi].mean(1)-baseline_pred[pi].mean(1)
   intervals.append(dict(protocol=r.protocol,seed=int(r.seed),method=method,delta_fpr_lo=float(np.quantile(fpdelta,.025)),delta_fpr_hi=float(np.quantile(fpdelta,.975)),delta_tpr_lo=float(np.quantile(tpdelta,.025)),delta_tpr_hi=float(np.quantile(tpdelta,.975)),bootstrap='2000 paired stratified documents; pointwise, no family/multiple correction'))
 joblib.dump({'calibrators':calibrators,'scaler':sc,'stacker':stack,'weighted_config':best,'stacking_threshold':st},OUT/f'{r.protocol}_{r.seed}_fusion.joblib')
pd.DataFrame(results).to_csv(OUT/'test_results.csv',index=False);pd.DataFrame(intervals).to_csv(OUT/'paired_intervals.csv',index=False)
save('status.json',{'state':'complete','test_used':True,'selection_used_test':False,'test_rows':len(results),'new_base_model_training':False})
print(pd.DataFrame(results).query("protocol=='source_disjoint'")[[ 'seed','method','mil_weight','recall','fpr','tp','fp','maintains_original_svm_recall','reduces_original_svm_fpr']].to_string(index=False))
