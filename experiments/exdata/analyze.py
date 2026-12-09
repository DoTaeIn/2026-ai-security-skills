"""Post-hoc ExData reporting. Group bootstrap preserves owner/family clusters.
Never selects or retrains models from evaluation results.
"""
from pathlib import Path
import json,numpy as np,pandas as pd
ROOT=Path(__file__).resolve().parents[2];HOME=Path(__file__).resolve().parent;R=HOME/'runs/20261203_exdata_01'
def main():
 results=pd.read_csv(R/'evaluation_results.csv');assert len(results)==18
 metadata=pd.read_parquet(HOME/'cache/20261203_inputs/metadata.parquet').set_index('benchmark_id');intervals=[];by_source=[]
 def stats(c):
  tn,fp,fn,tp=np.moveaxis(c,-1,0);den0=tn+fp;den1=tp+fn
  return {'fpr':np.divide(fp,den0,out=np.zeros_like(fp,dtype=float),where=den0>0),'recall':np.divide(tp,den1,out=np.zeros_like(tp,dtype=float),where=den1>0),'macro_f1':.5*(2*tp/np.maximum(2*tp+fp+fn,1)+2*tn/np.maximum(2*tn+fp+fn,1))}
 def group_counts(y,pred,inverse,g):
  c=np.zeros((g,4),np.int64)
  for j,mask in enumerate([(y==0)&~pred,(y==0)&pred,(y==1)&~pred,(y==1)&pred]):c[:,j]=np.bincount(inverse,weights=mask.astype(int),minlength=g).astype(np.int64)
  return c
 for split in ['test','external_eval','pooled_holdout']:
  for policy in ['high_recall','default_0']:
   base=np.load(R/f'fasttext_original_{split}_{policy}.npz');other=np.load(R/f'minilm384_{split}_{policy}.npz');svm=np.load(R/f'tfidf_svm_{split}_{policy}.npz')
   for z in [other,svm]:assert np.array_equal(z['ids'],base['ids']) and np.array_equal(z['y'],base['y']) and np.array_equal(z['groups'],base['groups'])
   y=base['y'];groups,inverse=np.unique(base['groups'],return_inverse=True);g=len(groups);class0=np.bincount(inverse,weights=(y==0).astype(int),minlength=g);class1=np.bincount(inverse,weights=(y==1).astype(int),minlength=g);strata=[np.flatnonzero((class0>0)&(class1==0)),np.flatnonzero((class1>0)&(class0==0)),np.flatnonzero((class0>0)&(class1>0))];strata=[s for s in strata if len(s)]
   for ref_name,zref in [('fasttext_original',base),('tfidf_svm',svm)]:
    pred=other['scores']>=float(other['threshold']);bp=zref['scores']>=float(zref['threshold']);a=group_counts(y,pred,inverse,g);b=group_counts(y,bp,inverse,g);pa,pb=stats(a.sum(0)),stats(b.sum(0));rng=np.random.default_rng(42);draws={k:[] for k in ['macro_f1','fpr','recall']}
    for start in range(0,1500,100):
     n=min(100,1500-start);ac=np.zeros((n,4),np.int64);bc=np.zeros_like(ac)
     for stratum in strata:
      ix=rng.choice(stratum,(n,len(stratum)),replace=True);ac+=a[ix].sum(1);bc+=b[ix].sum(1)
     am,bm=stats(ac),stats(bc)
     for k in draws:draws[k].extend(am[k]-bm[k])
    for metric in ['fpr'] if len(np.unique(y))==1 else ['macro_f1','fpr','recall']:
     lo,hi=np.quantile(draws[metric],[.025,.975]);intervals.append(dict(split=split,policy=policy,comparison='minilm384_minus_'+ref_name,metric=metric,delta=float(pa[metric]-pb[metric]),ci_low=float(lo),ci_high=float(hi),bootstrap_replicates=1500,clusters=g,method='Paired owner/family/duplicate-component clusters, stratified by cluster class composition; pointwise, no multiple-comparison correction'))
   for model,z in [('fasttext_original',base),('minilm384',other),('tfidf_svm',svm)]:
    frame=metadata.loc[z['ids'],['source_name','cohort','evidence_type']].copy();frame['label']=y;frame['prediction']=z['scores']>=float(z['threshold'])
    for (source,cohort,label),d in frame.groupby(['source_name','cohort','label']):by_source.append(dict(split=split,policy=policy,model=model,source=source,cohort=cohort,label=int(label),n=len(d),predicted_malicious=int(d.prediction.sum()),predicted_malicious_rate=float(d.prediction.mean())))
 pd.DataFrame(intervals).to_csv(R/'cluster_paired_intervals.csv',index=False);pd.DataFrame(by_source).to_csv(R/'source_predictions.csv',index=False)
 limits={'primary_comparison':'fastText custom Transformer vs MiniLM384, shared train/validation/test IDs, each full custom/encoder model updated','initialization':'Both start at fixed security-behavior pretraining checkpoints, not previous benchmark-trained models; final classifier head initially identical','data_protocol':'New group-disjoint ExData protocol. Original validation was pooled with training candidates before new group split; original test/external holdout kept locked, crossing candidates removed. Not identical to previous official source-disjoint training protocol.','weak_labels':'40,140 extra records weak_static. External heldout has no new attack examples; only weak-label predicted-malicious rate, not verified false-positive rate.','context':'Original fastText512-regex-token windows vs MiniLM128-WordPiece windows, both max16 chunks and100k-char input cap; coverage differs and reported, system comparison not pure encoder ablation','uncertainty':'1500 paired component-cluster bootstrap, pointwise, not multiplicity-adjusted, one training seed42','duplicate_screen':'Known owners/families, exact normalized/body matches and strict SimHash/sketch matches grouped; no guarantee of exhaustive paraphrase/fork detection','official_test_reuse':'Original test was inspected in prior research; no selection on current test, but not a fresh confirmatory benchmark','pooled_metrics':'Pooled heldout mixes weak-normal-only expansion and official attacks; class/source composition differs from official test. Report separate sets as primary.'}
 (R/'interpretation_limits.json').write_text(json.dumps(limits,ensure_ascii=False,indent=2)+'\n');print(results[['model','split','policy','n','macro_f1','recall','fpr']].round(4).to_string(index=False))
if __name__=='__main__':main()
