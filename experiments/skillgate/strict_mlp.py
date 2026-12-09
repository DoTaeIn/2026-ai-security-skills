"""Strict B control: identical word TF-IDF features, no SVD dimensionality reduction."""
from pathlib import Path
import json,time
import numpy as np,pandas as pd,joblib
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.neural_network import MLPClassifier
from threadpoolctl import threadpool_limits
from run_suite import detection,threshold_at_recall
ROOT=Path(__file__).resolve().parents[2];HOME=Path(__file__).resolve().parent;D=ROOT/'data/raw/MaliciousSkillBench';O=HOME/'runs/strict_mlp_20261202_01'
O.mkdir(exist_ok=True)
if (O/'status.json').exists():raise SystemExit('Already started; not repeating.')
def status(**kw):(O/'status.json').write_text(json.dumps(kw))
status(state='loading');threadpool_limits(4)
df=pd.read_parquet(D/'primary.parquet');df=df.loc[df.text_available & df.skill_text.notna()].set_index('benchmark_id');results=[]
for protocol in ['random','m_structural_disjoint','source_disjoint']:
 split=pd.read_parquet(D/'splits'/f'{protocol}.parquet');tr=[b for b in split.loc[split['split'].eq('train'),'benchmark_id'] if b in df.index];va=[b for b in split.loc[split['split'].eq('validation'),'benchmark_id'] if b in df.index]
 vec=TfidfVectorizer(ngram_range=(1,2),min_df=2,max_df=.995,max_features=120000,sublinear_tf=True,strip_accents='unicode',dtype=np.float32);a=vec.fit_transform(df.loc[tr,'skill_text']);b=vec.transform(df.loc[va,'skill_text']);y=pd.to_numeric(df.loc[tr,'label']).to_numpy(int);yv=pd.to_numeric(df.loc[va,'label']).to_numpy(int)
 joblib.dump(vec,O/f'{protocol}_vectorizer.joblib')
 for seed in [42,43,44]:
  status(state='training',protocol=protocol,seed=seed);t=time.time();rng=np.random.default_rng(seed);largest=max(np.bincount(y));indices=np.concatenate([np.r_[np.flatnonzero(y==k),rng.choice(np.flatnonzero(y==k),largest-np.sum(y==k),replace=True)] for k in [0,1]]);indices=rng.permutation(indices)
  model=MLPClassifier((64,),max_iter=100,early_stopping=True,n_iter_no_change=5,random_state=seed);model.fit(a[indices],y[indices]);scores=model.predict_proba(b)[:,1]
  name='B_tfidf_mlp_sparse';m=detection(yv,scores,.5);threshold=threshold_at_recall(yv,scores);matched=detection(yv,scores,threshold)
  results.append(dict(protocol=protocol,seed=seed,experiment=name,split='validation',n=len(yv),threshold=.5,threshold_for_target_recall=threshold,target_recall=.956,fpr_at_target_recall=matched['fpr'],actual_target_recall=matched['recall'],seconds=time.time()-t,**m))
  pd.DataFrame(results).to_csv(O/'validation_results.csv',index=False);joblib.dump(model,O/f'{protocol}_{seed}_model.joblib');np.savez_compressed(O/f'{protocol}__{seed}__{name}.npz',scores=scores,y=yv,ids=np.array(va))
  print(json.dumps(results[-1]),flush=True)
status(state='complete',results=len(results),test_used=False)
