"""Controlled TF-IDF/BSG fusion; choose C/alpha on validation, evaluate selected models once."""
from pathlib import Path
import json,gzip,time
import numpy as np,pandas as pd,scipy.sparse as sparse
from sklearn.feature_extraction.text import TfidfVectorizer,TfidfTransformer
from sklearn.feature_extraction import DictVectorizer
from sklearn.svm import LinearSVC
from sklearn.metrics import f1_score,recall_score,confusion_matrix,roc_auc_score,average_precision_score
from features import path_features,MAX_CHARS
ROOT=Path(__file__).resolve().parents[2];D=ROOT/'data/raw/MaliciousSkillBench';H=Path(__file__).resolve().parent
OUT=H/'runs/hybrid_20261202_01';OUT.mkdir(exist_ok=True)
if (OUT/'status.json').exists():raise SystemExit('Existing experiment; not repeating.')

def save(obj):
 p=OUT/'status.json';q=p.with_suffix('.tmp');q.write_text(json.dumps(obj));q.replace(p)
def score(y,s,t=0):
 p=s>=t;tn,fp,fn,tp=confusion_matrix(y,p).ravel()
 return dict(macro_f1=float(f1_score(y,p,average='macro')),recall=float(recall_score(y,p)),fpr=float(fp/(fp+tn)),roc_auc=float(roc_auc_score(y,s)),pr_auc=float(average_precision_score(y,s)))
save({'state':'loading','test_used':False})
df=pd.read_parquet(D/'primary.parquet');df=df.loc[df.text_available & df.skill_text.notna()].reset_index(drop=True)
ids=df.benchmark_id.to_numpy();idmap={b:i for i,b in enumerate(ids)};y=pd.to_numeric(df.label).to_numpy(int);texts=df.skill_text.tolist()
with gzip.open(H/'cache/bsg_v1.jsonl.gz','rt') as f:graphs=[json.loads(l) for l in f]
assert len(graphs)==len(df)
paths=[path_features(g) for g in graphs]
plan={'baseline_C_grid':[.25,.5,1,2],'hybrid_alpha_grid':[.25,.5,1,2],'hybrid_C':1,'selection':'validation Macro-F1 only','seeds':[42,43,44],'test_policy':'one evaluation per selected family and seed; do not select by test'}
(OUT/'plan.json').write_text(json.dumps(plan,indent=2));rows=[];grid=[]
for protocol in ['random','m_structural_disjoint','source_disjoint']:
 split=pd.read_parquet(D/'splits'/f'{protocol}.parquet');parts={k:np.array([idmap[b] for b in split.loc[split['split'].eq(k),'benchmark_id'] if b in idmap]) for k in ['train','validation','test']}
 tr,va,te=(parts[k] for k in ['train','validation','test'])
 vec=TfidfVectorizer(ngram_range=(1,2),min_df=2,max_df=.995,max_features=120000,sublinear_tf=True,strip_accents='unicode',dtype=np.float32)
 a=vec.fit_transform([texts[i] for i in tr]);b=vec.transform([texts[i] for i in va]);c=vec.transform([texts[i] for i in te])
 dv=DictVectorizer();ga=dv.fit_transform([paths[i] for i in tr]);gb=dv.transform([paths[i] for i in va]);gc=dv.transform([paths[i] for i in te]);idf=TfidfTransformer(sublinear_tf=True);ga=idf.fit_transform(ga);gb=idf.transform(gb);gc=idf.transform(gc)
 for seed in plan['seeds']:
  selected=[]
  for family in ['TFIDF_tuned','TFIDF_BSG']:
   best=None
   for v in (plan['baseline_C_grid'] if family=='TFIDF_tuned' else plan['hybrid_alpha_grid']):
    xa,xb=(a,b) if family=='TFIDF_tuned' else (sparse.hstack([a,v*ga]).tocsr(),sparse.hstack([b,v*gb]).tocsr())
    clf=LinearSVC(C=v if family=='TFIDF_tuned' else 1,class_weight='balanced',max_iter=6000,random_state=seed);clf.fit(xa,y[tr]);sv=clf.decision_function(xb);m=score(y[va],sv)
    grid.append(dict(protocol=protocol,seed=seed,family=family,parameter=v,split='validation',**m))
    if best is None or m['macro_f1']>best[0]:best=(m['macro_f1'],v,clf,sv)
   _,v,clf,sv=best;positive=np.sort(sv[y[va]==1])[::-1];threshold=float(positive[int(np.ceil(.956*len(positive)))-1])
   xt=c if family=='TFIDF_tuned' else sparse.hstack([c,v*gc]).tocsr()
   st=clf.decision_function(xt);m=score(y[te],st);matched=score(y[te],st,threshold)
   result=dict(protocol=protocol,seed=seed,family=family,parameter=v,split='test',threshold_from_validation=threshold,fpr_at_val_target=matched['fpr'],recall_at_val_target=matched['recall'],**m)
   rows.append(result);np.savez_compressed(OUT/f'{protocol}_{seed}_{family}.npz',scores=st,y=y[te],ids=ids[te],threshold=threshold)
   pd.DataFrame(rows).to_csv(OUT/'selected_test_results.csv',index=False);pd.DataFrame(grid).to_csv(OUT/'validation_grid.csv',index=False)
   save({'state':'result','test_used':True,'latest':result});print(json.dumps(result),flush=True)
  # Full-view alpha selected above is held fixed for information-removal controls.
  alpha=v
  for variant in ['no_relation','no_direction','no_polarity','no_condition','no_cross_sentence','no_attributes']:
   records=[path_features(g,variant) for g in graphs]
   vd=DictVectorizer();aa=vd.fit_transform([records[i] for i in tr]);bb=vd.transform([records[i] for i in va]);cc=vd.transform([records[i] for i in te]);ti=TfidfTransformer(sublinear_tf=True);aa=ti.fit_transform(aa);bb=ti.transform(bb);cc=ti.transform(cc)
   clf=LinearSVC(C=1,class_weight='balanced',max_iter=6000,random_state=seed);clf.fit(sparse.hstack([a,alpha*aa]).tocsr(),y[tr])
   sv=clf.decision_function(sparse.hstack([b,alpha*bb]).tocsr());pos=np.sort(sv[y[va]==1])[::-1];threshold=float(pos[int(np.ceil(.956*len(pos)))-1])
   st=clf.decision_function(sparse.hstack([c,alpha*cc]).tocsr());m=score(y[te],st);matched=score(y[te],st,threshold);name='TFIDF_BSG_'+variant
   rows.append(dict(protocol=protocol,seed=seed,family=name,parameter=alpha,split='test',threshold_from_validation=threshold,fpr_at_val_target=matched['fpr'],recall_at_val_target=matched['recall'],**m))
   np.savez_compressed(OUT/f'{protocol}_{seed}_{name}.npz',scores=st,y=y[te],ids=ids[te],threshold=threshold)
   pd.DataFrame(rows).to_csv(OUT/'selected_test_results.csv',index=False)
   save({'state':'ablation','test_used':True,'protocol':protocol,'seed':seed,'variant':variant})
save({'state':'complete','test_used':True,'results':len(rows),'selection_used_test':False})
