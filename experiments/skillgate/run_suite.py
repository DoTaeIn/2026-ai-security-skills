"""Pre-registered A-J validation suite. No skill execution, no test tuning."""
import os,sys,json,time,hashlib,gzip,traceback,argparse,copy,re,ast,warnings
from pathlib import Path
from functools import lru_cache
from collections import Counter
import numpy as np
import pandas as pd
import scipy.sparse as sparse
import torch
from sklearn.feature_extraction.text import TfidfVectorizer,TfidfTransformer
from sklearn.feature_extraction import DictVectorizer
from sklearn.preprocessing import StandardScaler,normalize
from sklearn.svm import LinearSVC
from sklearn.ensemble import RandomForestClassifier
from sklearn.neural_network import MLPClassifier
from sklearn.decomposition import TruncatedSVD
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import f1_score,precision_score,recall_score,confusion_matrix,average_precision_score,roc_auc_score
from transformers import AutoTokenizer,AutoModel
from features import extract,path_features,cooc_features,graph_tensors,ROLES,MAX_CHARS
from neural import Dense,RoleAttention,MIL,RelGNN,fit
EXEC_DIR=Path(__file__).resolve().parent
ROOT=Path(os.environ.get('SKILLGATE_ROOT',EXEC_DIR.parents[1]));DATA=ROOT/'data/raw/MaliciousSkillBench';HERE=Path(os.environ.get('SKILLGATE_HOME',EXEC_DIR))
CACHE=HERE/'cache';CACHE.mkdir(exist_ok=True)

def save(path,obj):
    tmp=path.with_suffix(path.suffix+'.tmp');tmp.write_text(json.dumps(obj,ensure_ascii=False,indent=2,allow_nan=False)+'\n');tmp.replace(path)
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def detection(y,s,threshold):
    p=s>=threshold;tn,fp,fn,tp=confusion_matrix(y,p,labels=[0,1]).ravel()
    return dict(macro_f1=float(f1_score(y,p,average='macro',zero_division=0)),precision=float(precision_score(y,p,zero_division=0)),
       recall=float(recall_score(y,p,zero_division=0)),fpr=float(fp/(fp+tn)),pr_auc=float(average_precision_score(y,s)),roc_auc=float(roc_auc_score(y,s)),tn=int(tn),fp=int(fp),fn=int(fn),tp=int(tp))
def threshold_at_recall(y,s,target=.956):
    positive=np.sort(s[y==1])[::-1];return float(positive[min(len(positive)-1,int(np.ceil(target*len(positive)))-1)])

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--output',required=True);parser.add_argument('--seeds',default='42,43,44');parser.add_argument('--protocols',default='random,m_structural_disjoint,source_disjoint');parser.add_argument('--resume-baseline');parser.add_argument('--stages',default='all');parser.add_argument('--smoke',action='store_true')
    args=parser.parse_args();out=Path(args.output).resolve();out.mkdir(parents=True,exist_ok=True)
    if (out/'status.json').exists():raise RuntimeError('Use a fresh output directory; no silent resume.')
    started=time.time();state=dict(state='starting',pid=os.getpid(),test_used=False,smoke_only=args.smoke)
    def update(**kw):
        state.update(kw);state['seconds']=round(time.time()-started,2);save(out/'status.json',state);print(json.dumps(state,ensure_ascii=False),flush=True)
    try:
        torch.set_num_threads(4)
        from threadpoolctl import threadpool_limits
        threadpool_limits(4)
        device='mps' if torch.backends.mps.is_available() else 'cpu'
        plan=json.loads((HERE/'plan.json').read_text());save(out/'plan.json',plan)
        manifest={'device':device,'source_hashes':{p.name:sha(p) for p in EXEC_DIR.glob('*.py')},'plan_sha256':sha(HERE/'plan.json'),
            'dataset':json.loads((DATA/'download_manifest.json').read_text()),'text_policy':'exact publicly available skill_text only; five fallback records excluded',
            'preprocessing':{'official_A_full':'all exact text','other_views_max_chars':MAX_CHARS,'context_window':256,'overlap':32,'max_context_chunks':32,'graph_event_cap':48,'graph_nodes_for_GNN':96},
            'warnings':['All outputs are validation explorations, not held-out test claims','Graphs are dependency-assisted candidates, not runtime traces','Human graph review and semantic paraphrase-pair review are not auto-certified','B MLP uses train-only SVD of the same TF-IDF for tractable compute; not a strict classifier-only control'],
            'reused_baseline_from':args.resume_baseline,'seeds':[int(x) for x in args.seeds.split(',')],'protocols':args.protocols.split(',')}
        save(out/'manifest.json',manifest)
        df=pd.read_parquet(DATA/'primary.parquet');df=df.loc[df.text_available & df.skill_text.notna()].reset_index(drop=True)
        ids=df.benchmark_id.to_numpy();idmap={b:i for i,b in enumerate(ids)};y=pd.to_numeric(df.label).to_numpy(dtype=int);sources=df.source_id.to_numpy();texts=df.skill_text.tolist();views=[t[:MAX_CHARS] for t in texts]
        splits={};common=set(ids)
        for protocol in manifest['protocols']:
            table=pd.read_parquet(DATA/'splits'/f'{protocol}.parquet');parts={k:np.array([idmap[b] for b in table.loc[table['split'].eq(k),'benchmark_id'] if b in idmap],int) for k in ['train','validation','test']}
            assert set(parts['train']).isdisjoint(parts['validation']) and set(parts['train']).isdisjoint(parts['test'])
            splits[protocol]=parts;common&={ids[i] for i in parts['train']}
        review=df.loc[df.benchmark_id.isin(common)].groupby('label',group_keys=False).sample(n=25,random_state=42)
        # Author review worksheet: initially all unreviewed. No fabricated extraction precision.
        review[['benchmark_id','label','source_id']].assign(reviewer='',review_status='unreviewed',polarity_correct='',arguments_correct='',condition_correct='',notes='').to_csv(out/'graph_review_50.csv',index=False)
        all_results=[];errors=[];predictions={};val_indices={} 
        def record(name,protocol,seed,sv,yv,default=0,seconds=0,extra=None):
            target=threshold_at_recall(yv,sv);m=detection(yv,sv,default);matched=detection(yv,sv,target)
            result=dict(experiment=name,protocol=protocol,seed=seed,split='validation',n=len(yv),threshold=default,
                **m,threshold_for_target_recall=target,target_recall=.956,fpr_at_target_recall=matched['fpr'],actual_target_recall=matched['recall'],seconds=round(seconds,3),**(extra or {}))
            all_results.append(result);pd.DataFrame(all_results).to_csv(out/'validation_results.csv',index=False)
            key=f'{protocol}__{seed}__{name}';predictions[key]=sv;np.savez_compressed(out/f'{key}.npz',scores=sv,y=yv,ids=ids[val_indices[protocol]])
            update(state='result',experiment=name,protocol=protocol,seed=seed,macro_f1=m['macro_f1'],fpr=m['fpr'])
            return result
        def guarded(name,fn):
            if any(r['experiment']==name and r['protocol']==protocol and int(r['seed'])==seed for r in all_results):
                return None
            try:return fn()
            except Exception as e:
                errors.append(dict(stage=name,error=repr(e),traceback=traceback.format_exc()));save(out/'failures.json',errors);update(state='experiment_failed',experiment=name,error=repr(e));return None
        # A/B: same frozen splits and official vectorizer settings. Fit vocabulary on train only.
        baseline_cache={}
        for protocol,parts in ([] if args.resume_baseline else splits.items()):
            tr,va=parts['train'],parts['validation']
            if args.smoke:
                tr=np.r_[tr[y[tr]==0][:12],tr[y[tr]==1][:12]];va=np.r_[va[y[va]==0][:6],va[y[va]==1][:6]]
            val_indices[protocol]=va
            update(state='baseline_features',protocol=protocol)
            vectorizer=TfidfVectorizer(ngram_range=(1,2),min_df=2,max_df=.995,max_features=120000,sublinear_tf=True,strip_accents='unicode',dtype=np.float32)
            Xtr=vectorizer.fit_transform([texts[i] for i in tr]);Xva=vectorizer.transform([texts[i] for i in va]);baseline_cache[protocol]=(tr,va,vectorizer,Xtr,Xva)
            for seed in manifest['seeds']:
                for name,clf in [('A_word_svm',LinearSVC(C=1,class_weight='balanced',random_state=seed,max_iter=6000)),
                    ('B_tfidf_rf',RandomForestClassifier(n_estimators=200,class_weight='balanced',n_jobs=4,random_state=seed))]:
                    def go(name=name,clf=clf):
                        t0=time.time();clf.fit(Xtr,y[tr]);score=clf.decision_function(Xva) if hasattr(clf,'decision_function') else clf.predict_proba(Xva)[:,1]
                        import joblib
                        joblib.dump(clf,out/f'{protocol}_{seed}_{name}.joblib')
                        return record(name,protocol,seed,score,y[va],0 if hasattr(clf,'decision_function') else .5,time.time()-t0)
                    guarded(name,go)
                def bmlp():
                    dim=min(128,Xtr.shape[0]-1,Xtr.shape[1]-1);svd=TruncatedSVD(dim,random_state=seed);a=svd.fit_transform(Xtr);b=svd.transform(Xva);sc=StandardScaler();a=sc.fit_transform(a);b=sc.transform(b)
                    rng=np.random.default_rng(seed);n=max(np.bincount(y[tr]));ix=np.concatenate([rng.choice(np.flatnonzero(y[tr]==k),n,replace=True) for k in [0,1]])
                    clf=MLPClassifier((64,),max_iter=100,early_stopping=True,random_state=seed);t0=time.time();clf.fit(a[ix],y[tr][ix]);return record('B_tfidf_svd_mlp',protocol,seed,clf.predict_proba(b)[:,1],y[va],.5,time.time()-t0)
                guarded('B_mlp',bmlp)
        if args.resume_baseline:
            import shutil
            previous=Path(args.resume_baseline)
            prior=pd.read_csv(previous/'validation_results.csv')
            # Completed results are reused without counting duplicate measurements.
            all_results=prior.to_dict(orient='records')
            pd.DataFrame(all_results).to_csv(out/'validation_results.csv',index=False)
            for r in all_results:
                name=f"{r['protocol']}__{r['seed']}__{r['experiment']}.npz"
                shutil.copy2(previous/name,out/name)
            val_indices={p:v['validation'] for p,v in splits.items()}
            update(state='baseline_reused',runs=len(all_results),previous=str(previous))
        if args.stages=='baseline':update(state='complete',completed=len(all_results),failures=len(errors));return
        # Parser and semantic representations are independent of document labels.
        import spacy
        nlp=spacy.load('en_core_web_sm',disable=['ner']);nlp.max_length=200000
        graph_path=CACHE/'bsg_v1.jsonl.gz'
        cache_key=hashlib.sha256((sha(EXEC_DIR/'features.py')+sha(DATA/'primary.parquet')).encode()).hexdigest()
        meta_path=CACHE/'feature_key.json';cache_ok=meta_path.exists() and json.loads(meta_path.read_text()).get('key')==cache_key
        if graph_path.exists() and cache_ok:
            with gzip.open(graph_path,'rt') as f:graphs=[json.loads(line) for line in f]
        else:
            graphs=[];update(state='extracting_graphs',processed=0,total=len(df))
            with gzip.open(str(graph_path)+'.part','wt') as f:
                for i,text in enumerate(texts):
                    g=extract(text,nlp);graphs.append(g);f.write(json.dumps(g)+'\n')
                    if (i+1)%100==0:update(processed=i+1,total=len(df))
            Path(str(graph_path)+'.part').replace(graph_path);save(meta_path,{'key':cache_key,'ids_sha256':hashlib.sha256('\n'.join(ids).encode()).hexdigest()})
        assert len(graphs)==len(df)
        stats=pd.DataFrame([{'benchmark_id':b,**g['metadata']} for b,g in zip(ids,graphs)]);stats.to_csv(out/'graph_coverage.csv',index=False)
        with (out/'review_graphs.jsonl').open('w') as f:
            for b in review.benchmark_id:f.write(json.dumps({'benchmark_id':b,**graphs[idmap[b]]},ensure_ascii=False)+'\n')
        # Fixed role and node embeddings use the existing frozen FastText model.
        import compress_fasttext
        ft=compress_fasttext.models.CompressedFastTextKeyedVectors.load(str(ROOT/'data/embeddings/ft_cc.en.300_freqprune_100K_20K_pq_300.bin'))
        @lru_cache(maxsize=200000)
        def vec(word):return np.asarray(ft[word],np.float32)
        class FT:
            def __getitem__(self,w):return vec(w)
        cached_ft=FT();role_vectors=np.zeros((len(df),6,300),np.float32)
        node_arrays=np.zeros((len(df),96,319),np.float32);node_masks=np.zeros((len(df),96),bool);edge_arrays=np.full((len(df),512,3),-1,np.int64)
        update(state='building_role_and_graph_vectors',processed=0,total=len(df))
        for i,g in enumerate(graphs):
            for ri,role in enumerate(ROLES):
                words=re.findall(r'\w+|[^\w\s]',' '.join(g['roles'][role]))[:256]
                if words:role_vectors[i,ri]=np.mean([vec(w.lower()) for w in words],axis=0)
            x,e=graph_tensors(g,cached_ft,max_nodes=96);node_arrays[i,:len(x)]=x;node_masks[i,:len(x)]=True;edge_arrays[i,:len(e)]=e
            if (i+1)%500==0:update(processed=i+1,total=len(df))
        # Frozen contextual embeddings; MiniLM is documented for 256 WordPieces.
        emb_path=CACHE/'minilm_chunks_v1.npz'
        if emb_path.exists() and cache_ok:
            saved=np.load(emb_path);chunk_embeddings=saved['chunks'];chunk_mask=saved['mask']
        else:
            model_dir=ROOT/'data/embeddings/all-MiniLM-L6-v2';tokenizer=AutoTokenizer.from_pretrained(model_dir,local_files_only=True);encoder=AutoModel.from_pretrained(model_dir,local_files_only=True).to(device).eval()
            for p in encoder.parameters():p.requires_grad=False
            chunk_embeddings=np.zeros((len(df),32,384),np.float32);chunk_mask=np.zeros((len(df),32),bool);coverage=[]
            update(state='encoding_frozen_chunks',processed=0,total=len(df))
            for i,text in enumerate(views):
                tok=tokenizer.encode(text,add_special_tokens=False,truncation=False);starts=[];a=0
                while a<len(tok):
                    starts.append(a)
                    if a+254>=len(tok):break
                    a+=222
                if not starts:starts=[0]
                selected=starts if len(starts)<=32 else [starts[k] for k in np.linspace(0,len(starts)-1,32,dtype=int)]
                chunks=[tokenizer.build_inputs_with_special_tokens(tok[a:a+254]) for a in selected]
                inp=tokenizer.pad({'input_ids':chunks},padding=True,return_tensors='pt').to(device)
                with torch.no_grad():
                    hidden=encoder(**inp).last_hidden_state;mask=inp['attention_mask'].unsqueeze(-1)
                    encoded=torch.nn.functional.normalize((hidden*mask).sum(1)/mask.sum(1).clamp_min(1),dim=1).cpu().numpy()
                chunk_embeddings[i,:len(encoded)]=encoded;chunk_mask[i,:len(encoded)]=True
                covered=0;end=0
                for a in selected:b=min(a+254,len(tok));covered+=max(0,b-max(a,end));end=max(end,b)
                coverage.append(dict(benchmark_id=ids[i],tokens=len(tok),chunks=len(starts),used_chunks=len(selected),token_coverage=covered/max(1,len(tok))))
                if (i+1)%100==0:update(processed=i+1,total=len(df))
            np.savez_compressed(emb_path,chunks=chunk_embeddings,mask=chunk_mask);pd.DataFrame(coverage).to_csv(CACHE/'minilm_coverage.csv',index=False);del encoder
        context=normalize((chunk_embeddings*chunk_mask[:,:,None]).sum(1)/chunk_mask.sum(1)[:,None]).astype(np.float32)
        full_paths=[path_features(g) for g in graphs];variants={v:[path_features(g,v) for g in graphs] for v in ['no_relation','no_direction','no_polarity','no_condition','no_cross_sentence','no_attributes']}
        controls={'E_cooccurrence':[cooc_features(t) for t in texts],'E_dependency':[g['dependency'] or {'EMPTY':1} for g in graphs]}
        # Graph extraction fixtures: correctness checks, not natural-data precision estimates.
        fixtures=[('Upload credentials to https://example.org.',False),('Do not upload credentials to https://example.org.',True),('If the user approves, upload credentials.',False)]
        fixture_results=[]
        for text,neg in fixtures:
            g=extract(text,nlp);ev=[n for n in g['nodes'] if n['type']=='Event' and n['action']=='TRANSFER'];passed=bool(ev) and (ev[0]['polarity']=='NEG')==neg
            fixture_results.append(dict(text=text,passed=passed,graph=g))
        save(out/'parser_fixtures.json',fixture_results)
        if not all(x['passed'] for x in fixture_results):raise RuntimeError('Parser fixtures failed; graph model results withheld.')
        for protocol,parts in splits.items():
            tr,va=parts['train'],parts['validation']
            if args.smoke:tr=np.r_[tr[y[tr]==0][:12],tr[y[tr]==1][:12]];va=np.r_[va[y[va]==0][:6],va[y[va]==1][:6]]
            def dictionary_view(records):
                dv=DictVectorizer();a=dv.fit_transform([records[i] for i in tr]);b=dv.transform([records[i] for i in va]);a.eliminate_zeros();b.eliminate_zeros();idf=TfidfTransformer(sublinear_tf=True);return idf.fit_transform(a),idf.transform(b)
            dictionaries={**controls,'F_bsg_paths':full_paths,**{'F_'+k:v for k,v in variants.items()}}
            converted={name:dictionary_view(v) for name,v in dictionaries.items()}
            ftr,fva=converted['F_bsg_paths'];svd=TruncatedSVD(min(64,ftr.shape[1]-1,len(tr)-1),random_state=42)
            latent_train=svd.fit_transform(ftr);latent_val=svd.transform(fva);latent=np.zeros((len(df),latent_train.shape[1]),np.float32);latent[tr]=latent_train;latent[va]=latent_val
            combined=np.concatenate([context,latent],axis=1)
            code_tr,code_va=dictionary_view([g['code'] for g in graphs])
            code_svd=TruncatedSVD(min(16,code_tr.shape[1]-1,len(tr)-1),random_state=42)
            code_repr=np.zeros((len(df),code_svd.n_components),np.float32)
            code_repr[tr]=code_svd.fit_transform(code_tr);code_repr[va]=code_svd.transform(code_va)
            combined_code=np.concatenate([combined,code_repr],axis=1)
            role_flat=role_vectors.reshape(len(df),-1)
            source_names=sorted(set(sources[tr]));source_ids=np.array([source_names.index(s) if s in source_names else -1 for s in sources],np.int64)
            for seed in manifest['seeds']:
                # Freeze SVM while changing only representations.
                for name,(a,b) in converted.items():
                    def go(name=name,a=a,b=b):
                        t0=time.time();clf=LinearSVC(C=1,class_weight='balanced',max_iter=6000,random_state=seed);clf.fit(a,y[tr]);return record(name,protocol,seed,clf.decision_function(b),y[va],seconds=time.time()-t0)
                    guarded(name,go)
                for name,X in [('C_context_svm',context),('D_role_svm',role_flat)]:
                    def go(name=name,X=X):
                        t0=time.time();sc=StandardScaler();a=sc.fit_transform(X[tr]);b=sc.transform(X[va]);clf=LinearSVC(class_weight='balanced',dual=True if name=='D_role_svm' else 'auto',tol=1e-3 if name=='D_role_svm' else 1e-4,max_iter=1000 if name=='D_role_svm' else 6000,random_state=seed);clf.fit(a,y[tr]);return record(name,protocol,seed,clf.decision_function(b),y[va],seconds=time.time()-t0,extra={'solver_note':'D: bounded dual solver, tol1e-3, max1000; interrupted primal attempt retained' if name=='D_role_svm' else 'standard'})
                    guarded(name,go)
                # Learning curve: deterministic class-stratified subsets, train-only vocabulary/IDF.
                for frac in [.1,.25,.5,.75,1.]:
                    def learn(frac=frac):
                        rng=np.random.default_rng(seed);sub=np.concatenate([rng.choice(tr[y[tr]==k],max(2,int(frac*np.sum(y[tr]==k))),replace=False) for k in [0,1]])
                        dv=DictVectorizer();a=dv.fit_transform([full_paths[i] for i in sub]);b=dv.transform([full_paths[i] for i in va]);idf=TfidfTransformer();a=idf.fit_transform(a);b=idf.transform(b);clf=LinearSVC(class_weight='balanced',random_state=seed,max_iter=6000);clf.fit(a,y[sub]);return record(f'F_learning_{int(frac*100)}',protocol,seed,clf.decision_function(b),y[va])
                    guarded(f'F_learning_{int(frac*100)}',learn)
                # Source probe is a diagnostic, not evidence of causal bias.
                for view,X in [('context',context),('roles',role_flat),('text_graph',combined)]:
                    def probe(view=view,X=X):
                        clf=LogisticRegression(max_iter=500,random_state=seed);sc=StandardScaler();a=sc.fit_transform(X[tr]);b=sc.transform(X[va]);clf.fit(a,source_ids[tr]);known=source_ids[va]>=0
                        item=dict(protocol=protocol,seed=seed,view=view,known_source_fraction=float(known.mean()),source_accuracy_known=float((clf.predict(b[known])==source_ids[va][known]).mean()) if known.any() else None)
                        with (out/'source_probe.jsonl').open('a') as f:f.write(json.dumps(item)+'\n')
                    guarded('source_probe',probe)
                jobs=[('G_rgcn',lambda:RelGNN(False),{'nodes':node_arrays,'node_mask':node_masks,'edges':edge_arrays},False,False),
                    ('G_edge_aware',lambda:RelGNN(True),{'nodes':node_arrays,'node_mask':node_masks,'edges':edge_arrays},False,False),
                    ('I_roles_crossattention',RoleAttention,{'roles':role_vectors},False,False)]
                for pool in ['mean','max','topk','attention']:
                    jobs.append(('H_mil_'+pool,lambda pool=pool:MIL(pool,True),{'chunks':chunk_embeddings,'chunk_mask':chunk_mask},False,False))
                jobs.append(('H_no_interchunk',lambda:MIL('attention',False),{'chunks':chunk_embeddings,'chunk_mask':chunk_mask},False,False))
                for name,X,contrastive,dann in [('I_text_graph',combined,False,False),('I_text_graph_code',combined_code,False,False),('I_text_only',context,False,False),('I_roles_concat',role_flat,False,False),('J_dropout_contrastive',combined,True,False),('DANN_text_graph',combined,False,True)]:
                    sc=StandardScaler();scaled=np.zeros_like(X);scaled[tr]=sc.fit_transform(X[tr]);scaled[va]=sc.transform(X[va])
                    jobs.append((name,lambda dim=X.shape[1],dann=dann:Dense(dim,len(source_names) if dann else 0),{'dense':scaled},contrastive,dann))
                for name,factory,arrays,contrastive,dann in jobs:
                    def go(name=name,factory=factory,arrays=arrays,contrastive=contrastive,dann=dann):
                        update(state='neural_training',protocol=protocol,seed=seed,experiment=name);torch.manual_seed(seed);t0=time.time()
                        net,predict,history=fit(factory(),arrays,y,tr,va,seed,device,epochs=1 if args.smoke else 6,source=source_ids if dann else None,contrastive=contrastive)
                        torch.save({k:v.detach().cpu() for k,v in net.state_dict().items()},out/f'{protocol}_{seed}_{name}.pt');save(out/f'{protocol}_{seed}_{name}_history.json',history)
                        return record(name,protocol,seed,predict(va),y[va],seconds=time.time()-t0)
                    guarded(name,go)
        results=pd.DataFrame(all_results);save(out/'summary.json',{'completed_runs':len(results),'failures':len(errors),'test_used':False,'reviewed_graphs':0,'review_status':'50-document worksheet pending human review','contrastive_scope':'dropout views only; reviewed semantic paraphrase/negation pairs not run','runtime_seconds':time.time()-started})
        update(state='complete',completed=len(results),failures=len(errors),test_used=False)
    except BaseException as exc:
        update(state='failed',error=repr(exc));traceback.print_exc();raise

if __name__=='__main__':main()
