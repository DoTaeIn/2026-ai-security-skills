"""Fixed fastText experiment summaries; no test-based selection."""
from pathlib import Path
import json,numpy as np,pandas as pd
ROOT=Path(__file__).resolve().parents[2];H=Path(__file__).resolve().parent;R=H/'runs/20261203_fasttext_two_stage_01'
def main():
 results=pd.read_csv(R/'test_results.csv');assert len(results)==8;rows=[]
 old=Path(json.loads((ROOT/'experiments/skillgate/latest_run.json').read_text())['run'])/'selected_test';svm=np.load(old/'source_disjoint__42__A_word_svm.npz',allow_pickle=True)
 def macro(p,y):
  tp=((p==1)&(y==1)).sum(-1);tn=((p==0)&(y==0)).sum(-1);fp=((p==1)&(y==0)).sum(-1);fn=((p==0)&(y==1)).sum(-1);return .5*(2*tp/np.maximum(2*tp+fp+fn,1)+2*tn/np.maximum(2*tn+fp+fn,1))
 for policy in ['high_recall','default_0']:
  z=np.load(R/f'security_pretrain_then_skill_{policy}_test.npz');baseline=np.load(R/f'direct_skill_training_{policy}_test.npz');assert np.array_equal(z['ids'],baseline['ids']) and np.array_equal(z['ids'],svm['ids'].astype(str));y=z['y'];pred=z['scores']>=float(z['threshold'])
  for reference,s,t in [('same_architecture_no_security_pretrain',baseline['scores'],float(baseline['threshold'])),('SVM_original_default',svm['scores'],0.)]:
   bp=s>=t;rng=np.random.default_rng(42);neg=np.flatnonzero(y==0);pos=np.flatnonzero(y==1);ni=rng.choice(neg,(2000,len(neg)),replace=True);pi=rng.choice(pos,(2000,len(pos)),replace=True);ix=np.concatenate([ni,pi],axis=1);f1=macro(pred[ix],y[ix])-macro(bp[ix],y[ix]);fpr=pred[ni].mean(1)-bp[ni].mean(1);tpr=pred[pi].mean(1)-bp[pi].mean(1)
   rows.append(dict(policy=policy,reference=reference,delta_macro_f1=float(macro(pred,y)-macro(bp,y)),f1_lo=float(np.quantile(f1,.025)),f1_hi=float(np.quantile(f1,.975)),delta_fpr=float(pred[neg].mean()-bp[neg].mean()),fpr_lo=float(np.quantile(fpr,.025)),fpr_hi=float(np.quantile(fpr,.975)),delta_tpr=float(pred[pos].mean()-bp[pos].mean()),tpr_lo=float(np.quantile(tpr,.025)),tpr_hi=float(np.quantile(tpr,.975))))
 pd.DataFrame(rows).to_csv(R/'paired_intervals.csv',index=False)
 reference=results.loc[results.model.eq('TFIDF_SVM_reference')&results.policy.eq('default_0')].iloc[0];out=results.copy();out['maintains_original_svm_recall']=out.tp>=reference.tp;out['reduces_original_svm_fpr']=out.fp<reference.fp;out.to_csv(R/'svm_goal_comparison.csv',index=False)
 meta=pd.read_parquet(ROOT/'data/raw/MaliciousSkillBench/primary.parquet').set_index('benchmark_id');source=[]
 for arm in ['direct_skill_training','security_pretrain_then_skill']:
  z=np.load(R/f'{arm}_high_recall_test.npz');frame=meta.loc[z['ids'],['source_name']].copy();frame['label']=z['y'];frame['prediction']=z['scores']>=float(z['threshold'])
  for (name,label),g in frame.groupby(['source_name','label']):source.append(dict(arm=arm,source_name=name,label=int(label),documents=len(g),predicted_malicious=int(g.prediction.sum()),predicted_malicious_rate=float(g.prediction.mean())))
 pd.DataFrame(source).to_csv(R/'source_predictions.csv',index=False)
 limits={'model':'fastText fixed pretrained word vectors only; two-layer custom Transformer learned from random initialization, no MiniLM or pretrained Transformer','controlled_comparison':'Same original architecture and identical initial malicious-classification head; security-pretrained body vs directly trained body','source':'source-disjoint one seed42; all7510 official train docs,833val,1384test','semantic':'Generated held-out templates/resources, not human-reviewed natural semantic gold; attribute-head and pair-ranking metrics both reported','selection':'Semantic validation for pretrain; skill validation FPR at95.6% target for downstream epoch/threshold; no test selection','uncertainty':'2000 paired stratified document bootstrap, pointwise, not family/multiple corrected','test_reuse':'Previously inspected test, exploratory follow-up','historical_reference':'MiniLM historical row uses a different tokenizer, chunk length128 vs512, and training history; not an isolated encoder-family ablation'}
 (R/'interpretation_limits.json').write_text(json.dumps(limits,ensure_ascii=False,indent=2)+'\n');print(results[['model','policy','selected_epoch','macro_f1','recall','fpr']].round(4).to_string(index=False))
if __name__=='__main__':main()
