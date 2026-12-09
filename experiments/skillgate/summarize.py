"""Aggregate validation runs; bootstrap intervals are exploratory, not test claims."""
from pathlib import Path
import json,argparse
import numpy as np
import pandas as pd
ROOT=Path(__file__).resolve().parents[2]
def main():
 p=argparse.ArgumentParser();p.add_argument('run');a=p.parse_args();out=Path(a.run)
 results=pd.read_csv(out/'validation_results.csv')
 if (out/'corrected_learning_curves.csv').exists():
  results=pd.concat([results.loc[~results.experiment.str.startswith('F_learning_')],pd.read_csv(out/'corrected_learning_curves.csv')],ignore_index=True)
 summary=results.groupby(['protocol','experiment'])[['macro_f1','fpr','recall','fpr_at_target_recall','seconds']].agg(['mean','std','count'])
 summary.to_csv(out/'aggregate_validation.csv')
 meta=pd.read_parquet(ROOT/'data/raw/MaliciousSkillBench/primary.parquet',columns=['benchmark_id','source_id','structural_family_id']).set_index('benchmark_id')
 intervals=[];errors=[]
 def macro(pred,y):
  tp=((pred==1)&(y==1)).sum(-1);tn=((pred==0)&(y==0)).sum(-1)
  fp=((pred==1)&(y==0)).sum(-1);fn=((pred==0)&(y==1)).sum(-1)
  return .5*(2*tp/np.maximum(2*tp+fp+fn,1)+2*tn/np.maximum(2*tn+fp+fn,1))
 for r in results.itertuples():
  if r.experiment.startswith('F_learning_'):continue
  target=out/f'{r.protocol}__{r.seed}__{r.experiment}.npz';base=out/f'{r.protocol}__{r.seed}__A_word_svm.npz'
  if not target.exists() or not base.exists():continue
  z=np.load(target,allow_pickle=True);b=np.load(base,allow_pickle=True);assert np.array_equal(z['ids'],b['ids']) and np.array_equal(z['y'],b['y'])
  y=z['y'];pred=z['scores']>=r.threshold;bp=b['scores']>=0;rng=np.random.default_rng(42)
  idx=np.concatenate([rng.choice(np.flatnonzero(y==k),(500,np.sum(y==k)),replace=True) for k in [0,1]],axis=1)
  deltas=macro(pred[idx],y[idx])-macro(bp[idx],y[idx]);lo,hi=np.quantile(deltas,[.025,.975])
  intervals.append(dict(protocol=r.protocol,seed=r.seed,experiment=r.experiment,delta_macro_f1=float(macro(pred,y)-macro(bp,y)),ci_low=float(lo),ci_high=float(hi),resamples=500,unit='stratified documents; family dependence and multiple comparisons not corrected',split='validation'))
  for source in sorted(set(meta.loc[z['ids'],'source_id'])):
   select=meta.loc[z['ids'],'source_id'].to_numpy()==source;yy=y[select];pp=pred[select]
   n0=np.sum(yy==0);n1=np.sum(yy==1)
   errors.append(dict(protocol=r.protocol,seed=r.seed,experiment=r.experiment,source_id=source,n=int(select.sum()),benign=int(n0),malicious=int(n1),fpr=float(np.sum((pp==1)&(yy==0))/n0) if n0 else None,recall=float(np.sum((pp==1)&(yy==1))/n1) if n1 else None))
 pd.DataFrame(intervals).to_csv(out/'paired_validation_intervals.csv',index=False)
 pd.DataFrame(errors).to_csv(out/'source_error_rates.csv',index=False)
 print(summary.to_string())
if __name__=='__main__':main()
