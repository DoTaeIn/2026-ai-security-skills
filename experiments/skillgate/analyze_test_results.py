"""Pointwise paired bootstrap summaries; these are not multiple-testing-adjusted claims."""
from pathlib import Path
import json
import numpy as np,pandas as pd
from sklearn.metrics import roc_curve

def main(run):
 out=Path(run)/'selected_test';results=pd.read_csv(out/'results.csv');intervals=[];points=[]
 def macro(p,y):
  tp=((p==1)&(y==1)).sum(-1);tn=((p==0)&(y==0)).sum(-1);fp=((p==1)&(y==0)).sum(-1);fn=((p==0)&(y==1)).sum(-1)
  return .5*(2*tp/np.maximum(2*tp+fp+fn,1)+2*tn/np.maximum(2*tn+fp+fn,1))
 for r in results.itertuples():
  z=np.load(out/f'{r.protocol}__{r.seed}__{r.experiment}.npz',allow_pickle=True);b=np.load(out/f'{r.protocol}__{r.seed}__A_word_svm.npz',allow_pickle=True)
  assert np.array_equal(z['ids'],b['ids']) and np.array_equal(z['y'],b['y'])
  y=z['y'];pred=z['scores']>=float(z['default_threshold']);bp=b['scores']>=float(b['default_threshold'])
  rng=np.random.default_rng(42);ix=np.concatenate([rng.choice(np.flatnonzero(y==k),(1000,np.sum(y==k)),replace=True) for k in [0,1]],axis=1)
  delta=macro(pred[ix],y[ix])-macro(bp[ix],y[ix]);lo,hi=np.quantile(delta,[.025,.975])
  intervals.append(dict(protocol=r.protocol,seed=r.seed,experiment=r.experiment,delta_macro_f1=float(macro(pred,y)-macro(bp,y)),ci_low=float(lo),ci_high=float(hi),bootstrap_samples=1000,unit='stratified documents; not family-clustered; pointwise, unadjusted'))
  fpr,tpr,_=roc_curve(y,z['scores']);target=.956
  descriptive=float(np.min(fpr[tpr>=target]))
  points.append(dict(protocol=r.protocol,seed=r.seed,experiment=r.experiment,
    fixed_validation_threshold_fpr=r.fpr_at_val_target,fixed_validation_threshold_test_recall=r.recall_at_val_target,
    descriptive_test_roc_fpr_at_tpr_0956=descriptive,roc_point_is_not_a_deployment_threshold=True))
 pd.DataFrame(intervals).to_csv(out/'paired_test_intervals.csv',index=False);pd.DataFrame(points).to_csv(out/'operating_points.csv',index=False)
 results.groupby(['protocol','family','experiment'])[['macro_f1','fpr','recall','roc_auc','pr_auc']].agg(['mean','std','count']).to_csv(out/'aggregate_test.csv')
 (out/'interpretation_limits.json').write_text(json.dumps({'bootstrap':'pointwise stratified document intervals; no family dependence or multiple-testing correction',
  'refit':'SVM and legacy B refit fixed configurations; inspect max_validation_score_delta before treating as exact checkpoint inference',
  'roc':'test ROC operating point is descriptive only; deployable thresholds were selected on validation',
  'graph_gold_review':'still unreviewed; no extraction precision claim','contrastive':'dropout views only; no reviewed semantic paraphrase hard negatives'},indent=2))
 print('Test summaries:',len(results))
if __name__=='__main__':
 import sys;main(sys.argv[1])
