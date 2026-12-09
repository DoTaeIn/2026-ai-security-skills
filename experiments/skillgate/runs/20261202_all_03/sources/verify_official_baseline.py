"""Fixed public baseline only; no held-out-driven tuning or error-text inspection."""
from pathlib import Path
import json
import numpy as np,pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.svm import LinearSVC
from sklearn.metrics import f1_score,confusion_matrix,recall_score
ROOT=Path(__file__).resolve().parents[2];D=ROOT/'data/raw/MaliciousSkillBench';O=ROOT/'experiments/skillgate/runs/official_baseline_test_20261202'
O.mkdir(exist_ok=True)
if (O/'results.csv').exists():raise SystemExit('Already evaluated; not repeating.')
df=pd.read_parquet(D/'primary.parquet');df=df.loc[df.text_available & df.skill_text.notna()].set_index('benchmark_id')
rows=[]
for protocol in ['random','m_structural_disjoint','source_disjoint']:
 split=pd.read_parquet(D/'splits'/f'{protocol}.parquet')
 tr=[b for b in split.loc[split['split'].eq('train'),'benchmark_id'] if b in df.index]
 te=[b for b in split.loc[split['split'].eq('test'),'benchmark_id'] if b in df.index]
 v=TfidfVectorizer(ngram_range=(1,2),min_df=2,max_df=.995,max_features=120000,sublinear_tf=True,strip_accents='unicode',dtype=np.float32)
 X=v.fit_transform(df.loc[tr,'skill_text']);T=v.transform(df.loc[te,'skill_text']);clf=LinearSVC(C=1,class_weight='balanced',random_state=42,max_iter=6000)
 clf.fit(X,pd.to_numeric(df.loc[tr,'label']));y=pd.to_numeric(df.loc[te,'label']);pred=clf.predict(T);tn,fp,fn,tp=confusion_matrix(y,pred).ravel()
 row=dict(protocol=protocol,train=len(tr),test=len(te),macro_f1=float(f1_score(y,pred,average='macro')),recall=float(recall_score(y,pred)),fpr=float(fp/(fp+tn)),scope='fixed official baseline test reproduction; not candidate selection')
 rows.append(row);pd.DataFrame(rows).to_csv(O/'results.csv',index=False);print(row,flush=True)
