"""Descriptive source/FPR audit; no claim of label error or causal source shortcut."""
from pathlib import Path
import json,numpy as np,pandas as pd
ROOT=Path(__file__).resolve().parents[2];RUN=Path(__file__).resolve().parent/'runs/20261203_joint_01';D=ROOT/'data/raw/MaliciousSkillBench'
df=pd.read_parquet(D/'primary.parquet');df=df.loc[df.text_available & df.skill_text.notna()].set_index('benchmark_id');df['label']=pd.to_numeric(df.label)
s=pd.read_parquet(D/'splits/source_disjoint.parquet');all_rows=s[['benchmark_id','split']].merge(df[['label','source_id','source_name']],left_on='benchmark_id',right_index=True);all_rows=all_rows.loc[all_rows['split'].isin(['train','validation','test'])]
composition=all_rows.groupby(['split','source_id','source_name','label']).size().rename('documents').reset_index();composition.to_csv(RUN/'source_label_composition.csv',index=False)
z=np.load(RUN/'security_backbone_384_validation_selected_high_recall_test.npz');old=Path(json.loads((ROOT/'experiments/skillgate/latest_run.json').read_text())['run'])/'selected_test';b=np.load(old/'source_disjoint__42__A_word_svm.npz',allow_pickle=True);assert np.array_equal(z['ids'],b['ids'].astype(str)) and np.array_equal(z['y'],b['y'])
q=df.loc[z['ids'],['label','source_id','source_name']].copy();q['score']=z['scores'];q['joint_pred']=z['scores']>=float(z['threshold']);q['joint_default_pred']=z['scores']>=0;q['svm_pred']=b['scores']>=0
source=q.groupby(['source_id','source_name','label']).agg(documents=('label','size'),joint_predicted_malicious=('joint_pred','sum'),joint_default_predicted_malicious=('joint_default_pred','sum'),svm_predicted_malicious=('svm_pred','sum'),mean_joint_score=('score','mean')).reset_index();source['joint_predicted_malicious_rate']=source.joint_predicted_malicious/source.documents;source.to_csv(RUN/'test_source_predictions.csv',index=False)
normal=q.loc[q.label.eq(0)];assert len(normal)==545 and int(normal.joint_pred.sum())==301
summary={}
for part in ['train','validation','test']:
 n=all_rows.loc[all_rows['split'].eq(part)&all_rows.label.eq(0)];counts=n.source_name.value_counts();summary[part]={'normal_documents':len(n),'normal_source_counts':counts.to_dict(),'largest_normal_source_fraction':float(counts.iloc[0]/len(n))}
summary['joint_normal_fpr_at_target']=float(normal.joint_pred.mean());summary['joint_normal_fpr_at_default']=float(normal.joint_default_pred.mean());summary['limits']='Source confounding hypothesis supported by composition and errors; no label-error proof and no causal text-format ablation yet. IDs/scores are previously evaluated test data; no new model selection.'
(RUN/'false_positive_audit.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2)+'\n');print(source.to_string(index=False));print(json.dumps(summary,ensure_ascii=False,indent=2))
