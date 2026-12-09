"""Select one fixed configuration per A-J family on validation; evaluate test once.
Neural checkpoints are loaded unchanged. SVM/legacy B configurations are deterministic
refits because the first sweep retained their validation scores rather than estimators.
"""
from pathlib import Path
import os,json,gzip,re,argparse,time,hashlib
from functools import lru_cache
import numpy as np,pandas as pd,scipy.sparse as sparse
import torch,compress_fasttext,joblib
from sklearn.feature_extraction.text import TfidfVectorizer,TfidfTransformer
from sklearn.feature_extraction import DictVectorizer
from sklearn.preprocessing import StandardScaler,normalize
from sklearn.svm import LinearSVC
from sklearn.decomposition import TruncatedSVD
from sklearn.ensemble import RandomForestClassifier
from sklearn.neural_network import MLPClassifier
from threadpoolctl import threadpool_limits
from features import path_features,cooc_features,graph_tensors,ROLES
from neural import Dense,RoleAttention,MIL,RelGNN
from run_suite import detection
ROOT=Path(__file__).resolve().parents[2];HOME=Path(__file__).resolve().parent;DATA=ROOT/'data/raw/MaliciousSkillBench'
def main():
 p=argparse.ArgumentParser();p.add_argument('run');a=p.parse_args();run=Path(a.run).resolve();out=run/'selected_test';out.mkdir(exist_ok=True)
 if (out/'status.json').exists():raise RuntimeError('Test already started; no automatic repeats.')
 def status(**kw):(out/'status.json').write_text(json.dumps(kw,ensure_ascii=False,indent=2))
 status(state='loading',test_used=False)
 source_status=json.loads((run/'status.json').read_text());assert source_status['state']=='complete'
 threadpool_limits(4);torch.set_num_threads(4);device='mps' if torch.backends.mps.is_available() else 'cpu'
 strict=HOME/'runs/strict_mlp_20261202_01'
 while json.loads((strict/'status.json').read_text()).get('state') not in ['complete','failed']:
  status(state='waiting_strict_mlp',test_used=False);time.sleep(15)
 val_results=pd.read_csv(run/'validation_results.csv')
 if json.loads((strict/'status.json').read_text()).get('state')=='complete':
  val_results=pd.concat([val_results,pd.read_csv(strict/'validation_results.csv')],ignore_index=True)
 families={'A':['A_word_svm'],'B':['B_tfidf_rf','B_tfidf_svd_mlp','B_tfidf_mlp_sparse'],'C':['C_context_svm'],'D':['D_role_svm'],'E':['E_cooccurrence','E_dependency'],'F':['F_bsg_paths'],
  'G':['G_rgcn','G_edge_aware'],'H':['H_mil_mean','H_mil_max','H_mil_topk','H_mil_attention','H_no_interchunk'],
  'I':['I_text_graph','I_text_graph_code','I_roles_concat','I_roles_crossattention'],'J':['J_dropout_contrastive'],'DANN':['DANN_text_graph']}
 selections=[]
 for (protocol,seed),group in val_results.groupby(['protocol','seed']):
  for family,names in families.items():
   cand=group.loc[group.experiment.isin(names)].sort_values(['macro_f1','fpr'],ascending=[False,True])
   if len(cand):selections.append({'family':family,**cand.iloc[0].to_dict()})
 # Save selections before any test predictions are computed. Selection never uses test scores.
 pd.DataFrame(selections).to_csv(out/'validation_selections.csv',index=False)
 df=pd.read_parquet(DATA/'primary.parquet');df=df.loc[df.text_available & df.skill_text.notna()].reset_index(drop=True)
 ids=df.benchmark_id.to_numpy();idmap={b:i for i,b in enumerate(ids)};y=pd.to_numeric(df.label).to_numpy(int);texts=df.skill_text.tolist();sources=df.source_id.to_numpy()
 with gzip.open(HOME/'cache/bsg_v1.jsonl.gz','rt') as f:graphs=[json.loads(l) for l in f]
 z=np.load(HOME/'cache/minilm_chunks_v1.npz');chunks=z['chunks'];cmask=z['mask'];context=normalize((chunks*cmask[:,:,None]).sum(1)/cmask.sum(1)[:,None]).astype(np.float32)
 ft=compress_fasttext.models.CompressedFastTextKeyedVectors.load(str(ROOT/'data/embeddings/ft_cc.en.300_freqprune_100K_20K_pq_300.bin'))
 @lru_cache(maxsize=200000)
 def vec(w):return np.asarray(ft[w],np.float32)
 class FT:
  def __getitem__(self,w):return vec(w)
 role=np.zeros((len(df),6,300),np.float32);nodes=np.zeros((len(df),96,319),np.float32);nm=np.zeros((len(df),96),bool);edges=np.full((len(df),512,3),-1,np.int64)
 for i,g in enumerate(graphs):
  for j,r in enumerate(ROLES):
   words=re.findall(r'\w+|[^\w\s]',' '.join(g['roles'][r]))[:256]
   if words:role[i,j]=np.mean([vec(w.lower()) for w in words],axis=0)
  x,e=graph_tensors(g,FT(),96);nodes[i,:len(x)]=x;nm[i,:len(x)]=True;edges[i,:len(e)]=e
 paths=[path_features(g) for g in graphs];flat=role.reshape(len(df),-1);rows=[]
 for protocol in sorted({s['protocol'] for s in selections}):
  splits=pd.read_parquet(DATA/'splits'/f'{protocol}.parquet');parts={k:np.array([idmap[b] for b in splits.loc[splits['split'].eq(k),'benchmark_id'] if b in idmap]) for k in ['train','validation','test']};tr,va,te=(parts[k] for k in ['train','validation','test'])
  def dict_view(records):
   d=DictVectorizer();a=d.fit_transform([records[i] for i in tr]);v=d.transform([records[i] for i in va]);b=d.transform([records[i] for i in te]);a.eliminate_zeros();v.eliminate_zeros();b.eliminate_zeros();t=TfidfTransformer(sublinear_tf=True);return t.fit_transform(a),t.transform(v),t.transform(b)
  fa,fv,fb=dict_view(paths);svd=TruncatedSVD(min(64,fa.shape[1]-1,len(tr)-1),random_state=42);latent=np.zeros((len(df),svd.n_components),np.float32);latent[tr]=svd.fit_transform(fa);latent[va]=svd.transform(fv);latent[te]=svd.transform(fb)
  combined=np.concatenate([context,latent],axis=1);ca,cv,cb=dict_view([g['code'] for g in graphs]);cs=TruncatedSVD(min(16,ca.shape[1]-1,len(tr)-1),random_state=42);cr=np.zeros((len(df),cs.n_components),np.float32);cr[tr]=cs.fit_transform(ca);cr[va]=cs.transform(cv);cr[te]=cs.transform(cb);combined_code=np.concatenate([combined,cr],axis=1)
  tf=TfidfVectorizer(ngram_range=(1,2),min_df=2,max_df=.995,max_features=120000,sublinear_tf=True,strip_accents='unicode',dtype=np.float32);ta=tf.fit_transform([texts[i] for i in tr]);tv=tf.transform([texts[i] for i in va]);tb=tf.transform([texts[i] for i in te])
  source_names=sorted(set(sources[tr]));group=[s for s in selections if s['protocol']==protocol]
  for r in group:
   seed=int(r['seed']);name=r['experiment'];status(state='testing',protocol=protocol,seed=seed,experiment=name,test_used=True)
   refit=False;neural=False
   if name=='B_tfidf_mlp_sparse':
    model=joblib.load(strict/f'{protocol}_{seed}_model.joblib');vectorizer=joblib.load(strict/f'{protocol}_vectorizer.joblib')
    validation=model.predict_proba(vectorizer.transform([texts[i] for i in va]))[:,1];score=model.predict_proba(vectorizer.transform([texts[i] for i in te]))[:,1]
   elif name in ['A_word_svm','B_tfidf_rf','B_tfidf_svd_mlp']:
    if name=='B_tfidf_rf':clf=RandomForestClassifier(n_estimators=200,class_weight='balanced',n_jobs=4,random_state=seed);xa,xv,xt=ta,tv,tb
    elif name=='B_tfidf_svd_mlp':
     v=TruncatedSVD(min(128,ta.shape[0]-1,ta.shape[1]-1),random_state=seed);xa=v.fit_transform(ta);xv=v.transform(tv);xt=v.transform(tb);sc=StandardScaler();xa=sc.fit_transform(xa);xv=sc.transform(xv);xt=sc.transform(xt);rng=np.random.default_rng(seed);n=max(np.bincount(y[tr]));ix=np.concatenate([rng.choice(np.flatnonzero(y[tr]==k),n,replace=True) for k in [0,1]])
     clf=MLPClassifier((64,),max_iter=100,early_stopping=True,random_state=seed);clf.fit(xa[ix],y[tr][ix])
    else:clf=LinearSVC(C=1,class_weight='balanced',random_state=seed,max_iter=6000);xa,xv,xt=ta,tv,tb
    if name!='B_tfidf_svd_mlp':clf.fit(xa,y[tr])
    get=lambda X:clf.decision_function(X) if hasattr(clf,'decision_function') else clf.predict_proba(X)[:,1]
    validation=get(xv);score=get(xt);refit=True
   elif name in ['F_bsg_paths','E_cooccurrence','E_dependency','C_context_svm','D_role_svm']:
    if name in ['C_context_svm','D_role_svm']:
     X=context if name=='C_context_svm' else flat;sc=StandardScaler();xa=sc.fit_transform(X[tr]);xv=sc.transform(X[va]);xt=sc.transform(X[te])
    else:
     records=paths if name=='F_bsg_paths' else [cooc_features(t) for t in texts] if name=='E_cooccurrence' else [g['dependency'] or {'EMPTY':1} for g in graphs];xa,xv,xt=dict_view(records)
    clf=LinearSVC(C=1,class_weight='balanced',dual=True if name=='D_role_svm' else 'auto',tol=1e-3 if name=='D_role_svm' else 1e-4,max_iter=1000 if name=='D_role_svm' else 6000,random_state=seed);clf.fit(xa,y[tr]);validation=clf.decision_function(xv);score=clf.decision_function(xt);refit=True
   else:
    neural=True
    if name.startswith('G_'):net=RelGNN(name=='G_edge_aware');arrays={'nodes':nodes,'node_mask':nm,'edges':edges}
    elif name.startswith('H_'):net=MIL('attention' if name=='H_no_interchunk' else name.replace('H_mil_',''),name!='H_no_interchunk');arrays={'chunks':chunks,'chunk_mask':cmask}
    elif name=='I_roles_crossattention':net=RoleAttention();arrays={'roles':role}
    else:
     X=combined_code if name=='I_text_graph_code' else flat if name=='I_roles_concat' else context if name=='I_text_only' else combined
     sc=StandardScaler();sc.fit(X[tr]);X=sc.transform(X).astype(np.float32);net=Dense(X.shape[1],len(source_names) if name=='DANN_text_graph' else 0);arrays={'dense':X}
    net.load_state_dict(torch.load(run/f'{protocol}_{seed}_{name}.pt',map_location='cpu',weights_only=True));net=net.to(device).eval()
    def predict(idx):
     scores=[]
     with torch.no_grad():
      for start in range(0,len(idx),32):
       batch={k:torch.as_tensor(v[idx[start:start+32]],device=device) for k,v in arrays.items()};s,_=net(batch);scores.extend(s.cpu().numpy())
     return np.array(scores)
    validation=predict(va);score=predict(te)
   # Audit refit/reconstruction against the previously recorded validation predictions.
   previous=np.load((strict if name=='B_tfidf_mlp_sparse' else run)/f'{protocol}__{seed}__{name}.npz')['scores'];delta=float(np.max(np.abs(previous-validation)))
   m=detection(y[te],score,r['threshold']);matched=detection(y[te],score,r['threshold_for_target_recall'])
   row=dict(family=r['family'],protocol=protocol,seed=seed,experiment=name,split='test',**m,fpr_at_val_target=matched['fpr'],recall_at_val_target=matched['recall'],refit=refit,max_validation_score_delta=delta,selection_used_test=False)
   rows.append(row);pd.DataFrame(rows).to_csv(out/'results.csv',index=False);np.savez_compressed(out/f'{protocol}__{seed}__{name}.npz',scores=score,y=y[te],ids=ids[te],default_threshold=r['threshold'],matched_threshold=r['threshold_for_target_recall'])
   print(json.dumps(row),flush=True)
 status(state='complete',test_used=True,selection_used_test=False,results=len(rows))
if __name__=='__main__':main()
