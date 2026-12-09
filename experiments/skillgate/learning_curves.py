"""Correct learning curves: identical F pipeline, only train subset size changes."""
from pathlib import Path
import json,gzip
import numpy as np,pandas as pd
from sklearn.feature_extraction import DictVectorizer
from sklearn.feature_extraction.text import TfidfTransformer
from sklearn.svm import LinearSVC
from threadpoolctl import threadpool_limits
from features import path_features
from run_suite import detection
ROOT=Path(__file__).resolve().parents[2];HOME=Path(__file__).resolve().parent;DATA=ROOT/'data/raw/MaliciousSkillBench'
def main(run):
 out=Path(run)/'corrected_learning_curves.csv'
 if out.exists():raise RuntimeError('Corrected learning curve already exists.')
 threadpool_limits(4)
 df=pd.read_parquet(DATA/'primary.parquet');df=df.loc[df.text_available & df.skill_text.notna()].reset_index(drop=True);ids=df.benchmark_id.to_numpy();idmap={b:i for i,b in enumerate(ids)};y=pd.to_numeric(df.label).to_numpy(int)
 with gzip.open(HOME/'cache/bsg_v1.jsonl.gz','rt') as f:records=[path_features(json.loads(l)) for l in f]
 rows=[]
 for protocol in ['random','m_structural_disjoint','source_disjoint']:
  s=pd.read_parquet(DATA/'splits'/f'{protocol}.parquet');tr=np.array([idmap[b] for b in s.loc[s['split'].eq('train'),'benchmark_id'] if b in idmap]);va=np.array([idmap[b] for b in s.loc[s['split'].eq('validation'),'benchmark_id'] if b in idmap])
  for seed in [42,43,44]:
   for fraction in [.1,.25,.5,.75,1.]:
    rng=np.random.default_rng(seed);sub=tr if fraction==1 else rng.permutation(np.concatenate([rng.choice(tr[y[tr]==k],max(2,int(fraction*np.sum(y[tr]==k))),replace=False) for k in [0,1]]))
    v=DictVectorizer();a=v.fit_transform([records[i] for i in sub]);b=v.transform([records[i] for i in va]);idf=TfidfTransformer(sublinear_tf=True);a=idf.fit_transform(a);b=idf.transform(b)
    model=LinearSVC(C=1,class_weight='balanced',max_iter=6000,random_state=seed);model.fit(a,y[sub]);score=model.decision_function(b)
    rows.append(dict(protocol=protocol,seed=seed,fraction=fraction,train_documents=len(sub),experiment=f'F_learning_{int(fraction*100)}',split='validation',sublinear_tf=True,**detection(y[va],score,0)))
    pd.DataFrame(rows).to_csv(out,index=False)
 print('Corrected learning curves:',len(rows))
if __name__=='__main__':
 import sys;main(sys.argv[1])
