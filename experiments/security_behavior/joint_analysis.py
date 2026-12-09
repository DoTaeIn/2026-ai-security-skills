"""Analyze the predeclared joint run; no test-based model selection."""
from pathlib import Path
import json,re
import numpy as np,pandas as pd,torch
ROOT=Path(__file__).resolve().parents[2];H=Path(__file__).resolve().parent;RUN=H/'runs/20261203_joint_01'
def main():
 results=pd.read_csv(RUN/'test_results.csv');assert len(results)==20
 selections=pd.read_csv(RUN/'fixed_selections.csv');audits=pd.read_csv(RUN/'encoder_update_audit.csv');updates=[];deltas=[];paired=[]
 for view in selections.view:
  initial=torch.load(RUN/f'{view}_epoch0.pt',map_location='cpu',weights_only=True)
  for kind,file in [('final_joint_epoch2',f'{view}_epoch2.pt'),('validation_selected',f'{view}_selected.pt')]:
   state=torch.load(RUN/file,map_location='cpu',weights_only=True);groups={}
   for name,value in state.items():
    if not name.startswith('behavior.encoder.') or not value.dtype.is_floating_point:continue
    match=re.search(r'encoder\.layer\.(\d+)\.',name);group='transformer_layer_'+match[1] if match else 'embeddings_or_pooler';groups[group]=groups.get(group,0.)+float(((value-initial[name])**2).sum())
   updates.extend(dict(view=view,checkpoint=kind,component=k,weight_update_l2=v**.5) for k,v in sorted(groups.items()))
  del state,initial
  for policy in ['high_recall','default_0']:
   init=results.loc[results.view.eq(view)&results.checkpoint.eq('initial_frozen_epoch0')&results.policy.eq(policy)].iloc[0]
   svm=results.loc[results.view.eq('TFIDF_SVM_reference')&results.policy.eq('default_0')].iloc[0]
   base=np.load(RUN/f'{view}_initial_frozen_epoch0_{policy}_test.npz')
   old=Path(json.loads((ROOT/'experiments/skillgate/latest_run.json').read_text())['run'])/'selected_test';s=np.load(old/'source_disjoint__42__A_word_svm.npz',allow_pickle=True)
   for kind in ['final_joint_epoch2','validation_selected']:
    row=results.loc[results.view.eq(view)&results.checkpoint.eq(kind)&results.policy.eq(policy)].iloc[0];z=np.load(RUN/f'{view}_{kind}_{policy}_test.npz');assert np.array_equal(z['ids'],base['ids']) and np.array_equal(z['ids'],s['ids'].astype(str));y=z['y'];pred=z['scores']>=float(z['threshold'])
    deltas.append(dict(view=view,checkpoint=kind,policy=policy,selected_epoch=int(row.selected_epoch),macro_f1=row.macro_f1,recall=row.recall,fpr=row.fpr,delta_f1_vs_frozen=row.macro_f1-init.macro_f1,delta_tpr_vs_frozen=row.recall-init.recall,delta_fpr_vs_frozen=row.fpr-init.fpr,maintains_original_svm_recall=row.tp>=svm.tp,reduces_original_svm_fpr=row.fp<svm.fp,tp=int(row.tp),fp=int(row.fp)))
    def macro(p,y):
     tp=((p==1)&(y==1)).sum(-1);tn=((p==0)&(y==0)).sum(-1);fp=((p==1)&(y==0)).sum(-1);fn=((p==0)&(y==1)).sum(-1)
     return .5*(2*tp/np.maximum(2*tp+fp+fn,1)+2*tn/np.maximum(2*tn+fp+fn,1))
    for reference,bscore,threshold in [('same_view_frozen',base['scores'],float(base['threshold'])),('SVM_original_default',s['scores'],0.)]:
     bp=bscore>=threshold;rng=np.random.default_rng(42);n=np.flatnonzero(y==0);p=np.flatnonzero(y==1);ni=rng.choice(n,(2000,len(n)),replace=True);pi=rng.choice(p,(2000,len(p)),replace=True);ix=np.concatenate([ni,pi],axis=1);f1=macro(pred[ix],y[ix])-macro(bp[ix],y[ix]);fpr=pred[ni].mean(1)-bp[ni].mean(1);tpr=pred[pi].mean(1)-bp[pi].mean(1)
     paired.append(dict(view=view,checkpoint=kind,policy=policy,reference=reference,delta_macro_f1=float(macro(pred,y)-macro(bp,y)),f1_lo=float(np.quantile(f1,.025)),f1_hi=float(np.quantile(f1,.975)),delta_fpr=float(pred[n].mean()-bp[n].mean()),fpr_lo=float(np.quantile(fpr,.025)),fpr_hi=float(np.quantile(fpr,.975)),delta_tpr=float(pred[p].mean()-bp[p].mean()),tpr_lo=float(np.quantile(tpr,.025)),tpr_hi=float(np.quantile(tpr,.975))))
 pd.DataFrame(updates).to_csv(RUN/'layer_weight_updates.csv',index=False);pd.DataFrame(deltas).to_csv(RUN/'joint_vs_frozen.csv',index=False);pd.DataFrame(paired).to_csv(RUN/'paired_intervals.csv',index=False)
 # Same skill labels and end-to-end training in both arms; security init is the varying factor,
 # with MIL warm-start histories/pooling noted rather than claiming a perfect initialization-only ablation.
 selected=results.loc[results.checkpoint.eq('validation_selected')];selected.to_csv(RUN/'selected_test_results.csv',index=False)
 limits={'protocol':'source_disjoint, full7510 training documents, single seed42','encoder':'Actual all-layer gradient training, two additional epochs after same-view frozen MIL warm start','warm_start':'Pooling and MIL warm starts selected in prior validation independently by view; not identical random document heads across initializations','selection':'lowest validation FPR at validation TPR>=.956; epoch0 fallback possible; final epoch2 recorded separately, not chosen on test','uncertainty':'2000 paired stratified documents, pointwise, no multiple-comparison or structural-family correction','test_reuse':'Previously inspected benchmark test; exploratory follow-up, not independent confirmation','frozen_comparison':'Epoch0 re-encodes full-precision features; prior frozen-cache study used float16 feature storage; use current epoch0 for matched comparison'}
 (RUN/'interpretation_limits.json').write_text(json.dumps(limits,ensure_ascii=False,indent=2)+'\n');print(results[['view','checkpoint','selected_epoch','policy','macro_f1','recall','fpr']].round(4).to_string(index=False))
if __name__=='__main__':main()
