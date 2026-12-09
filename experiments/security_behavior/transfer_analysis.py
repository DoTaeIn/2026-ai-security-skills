"""Summarize fixed transfer experiments. Test results never select new models."""
from pathlib import Path
import json
import numpy as np,pandas as pd
from sklearn.metrics import roc_curve
ROOT=Path(__file__).resolve().parents[2];H=Path(__file__).resolve().parent;RUN=H/'runs/20261203_skill_transfer_01'
def main():
 results=pd.read_csv(RUN/'test_results.csv');assert len(results)==108
 results.groupby(['protocol','policy','view'])[['macro_f1','recall','fpr','roc_auc','pr_auc']].agg(['mean','std']).to_csv(RUN/'aggregate_test.csv')
 selections=pd.read_csv(RUN/'validation_selections.csv');old=Path(json.loads((ROOT/'experiments/skillgate/latest_run.json').read_text())['run'])/'selected_test';intervals=[];comparisons=[];operating=[]
 def get(protocol,seed,view,policy):
  if view=='TFIDF_SVM_reference':
   z=np.load(old/f'{protocol}__{seed}__A_word_svm.npz',allow_pickle=True);t=0. if policy=='macro_f1' else float(z['matched_threshold']);return z['ids'].astype(str),z['y'],z['scores'],t
  r=selections.loc[selections.protocol.eq(protocol)&selections.seed.eq(seed)&selections.view.eq(view)&selections.policy.eq(policy)].iloc[0]
  z=np.load(RUN/f'{protocol}__{seed}__{view}__{r.pooling}_{policy}_test.npz');return z['ids'],z['y'],z['scores'],float(z['threshold'])
 def macro(pred,y):
  tp=((pred==1)&(y==1)).sum(-1);tn=((pred==0)&(y==0)).sum(-1);fp=((pred==1)&(y==0)).sum(-1);fn=((pred==0)&(y==1)).sum(-1)
  return .5*(2*tp/np.maximum(2*tp+fp+fn,1)+2*tn/np.maximum(2*tn+fp+fn,1))
 for r in results.loc[results.protocol.eq('source_disjoint')].itertuples():
  ids,y,s,t=get(r.protocol,r.seed,r.view,r.policy);pred=s>=t;fpr,tpr,_=roc_curve(y,s)
  operating.append(dict(seed=r.seed,view=r.view,policy=r.policy,fixed_validation_threshold_recall=r.recall,fixed_validation_threshold_fpr=r.fpr,descriptive_test_roc_fpr_at_tpr_0956=float(np.min(fpr[tpr>=.956])),roc_point_is_deployment_threshold=False))
  svm=results.loc[results.protocol.eq(r.protocol)&results.seed.eq(r.seed)&results.view.eq('TFIDF_SVM_reference')&results.policy.eq('macro_f1')].iloc[0]
  comparisons.append(dict(seed=r.seed,view=r.view,policy=r.policy,recall=r.recall,fpr=r.fpr,tp=r.tp,fp=r.fp,recall_change_vs_original_svm=r.recall-svm.recall,fpr_change_vs_original_svm=r.fpr-svm.fpr,maintains_original_svm_recall=r.tp>=svm.tp,reduces_original_svm_fpr=r.fp<svm.fp))
  if r.view=='TFIDF_SVM_reference':continue
  for reference in ['original_384','TFIDF_SVM_reference']:
   ri,ry,rs,rt=get(r.protocol,r.seed,reference,r.policy);assert np.array_equal(ids,ri) and np.array_equal(y,ry);bp=rs>=rt;rng=np.random.default_rng(42);n=np.flatnonzero(y==0);p=np.flatnonzero(y==1);ni=rng.choice(n,(1500,len(n)),replace=True);pi=rng.choice(p,(1500,len(p)),replace=True);ix=np.concatenate([ni,pi],axis=1)
   f1diff=macro(pred[ix],y[ix])-macro(bp[ix],y[ix]);fprdiff=pred[ni].mean(1)-bp[ni].mean(1);tprdiff=pred[pi].mean(1)-bp[pi].mean(1)
   intervals.append(dict(seed=r.seed,view=r.view,policy=r.policy,reference=reference,delta_macro_f1=float(macro(pred,y)-macro(bp,y)),f1_lo=float(np.quantile(f1diff,.025)),f1_hi=float(np.quantile(f1diff,.975)),delta_fpr=float(pred[n].mean()-bp[n].mean()),fpr_lo=float(np.quantile(fprdiff,.025)),fpr_hi=float(np.quantile(fprdiff,.975)),delta_tpr=float(pred[p].mean()-bp[p].mean()),tpr_lo=float(np.quantile(tprdiff,.025)),tpr_hi=float(np.quantile(tprdiff,.975))))
 pd.DataFrame(intervals).to_csv(RUN/'source_paired_intervals.csv',index=False);pd.DataFrame(comparisons).to_csv(RUN/'source_svm_comparison.csv',index=False);pd.DataFrame(operating).to_csv(RUN/'source_operating_points.csv',index=False)
 limits={'inference':'Behavior encoder frozen; benchmark training updates document Transformer/pooling/classifier only','generalization':'Official benchmark test already inspected in prior tasks; exploratory follow-up, not independent confirmation','uncertainty':'1500 paired stratified document bootstrap; pointwise, not multiple-comparison/family corrected; seeds share test documents','window':'All controlled views use128-token chunks, unlike previous256-token sweep','selection':'Both policies fixed on validation only; test ROC is descriptive, not a deployable threshold','dimensions':'Projection control has128D like behavior vectors; original/backbone views384D and slightly different MIL input parameter counts','external_supervision':'Synthetic attribute labels and external auxiliary tasks; no expert semantic gold certification'}
 (RUN/'interpretation_limits.json').write_text(json.dumps(limits,ensure_ascii=False,indent=2)+'\n')
 print(results.query("protocol=='source_disjoint'").groupby(['policy','view'])[['macro_f1','recall','fpr']].mean().round(4).to_string())
if __name__=='__main__':main()
