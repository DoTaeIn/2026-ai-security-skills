"""Train a document-level classifier; choose checkpoints and heads on validation only."""
import argparse, json, os, random, time, hashlib, platform, warnings
from pathlib import Path
from functools import lru_cache
from concurrent.futures import ThreadPoolExecutor
import re
import numpy as np
import pandas as pd
import torch
from torch import nn
import compress_fasttext
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.linear_model import LogisticRegression
from sklearn.svm import LinearSVC
from sklearn.ensemble import RandomForestClassifier
from sklearn.neural_network import MLPClassifier
from sklearn.metrics import f1_score, recall_score, precision_score, confusion_matrix, average_precision_score
from skill_model import SkillClassifier
ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/'data/raw/MaliciousSkillBench'

def write_json(path,value):
    tmp=path.with_suffix(path.suffix+'.tmp')
    tmp.write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n');tmp.replace(path)

def metrics(y,p,score):
    tn,fp,fn,tp=confusion_matrix(y,p,labels=[0,1]).ravel()
    return {'macro_f1':float(f1_score(y,p,average='macro',zero_division=0)),
            'malicious_precision':float(precision_score(y,p,zero_division=0)),
            'malicious_recall':float(recall_score(y,p,zero_division=0)),
            'false_positive_rate':float(fp/(tn+fp)) if tn+fp else None,
            'pr_auc':float(average_precision_score(y,score)),
            'tn':int(tn),'fp':int(fp),'fn':int(fn),'tp':int(tp)}

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--output',required=True)
    parser.add_argument('--epochs',type=int,default=3);parser.add_argument('--smoke',action='store_true')
    parser.add_argument('--balanced',action='store_true')
    args=parser.parse_args();out=Path(args.output).resolve();out.mkdir(parents=True,exist_ok=True)
    if (out/'status.json').exists():raise RuntimeError('Existing run directory; use a new output path.')
    start=time.time();status={'state':'starting','pid':os.getpid(),'smoke_only':args.smoke,'test_used':False}
    def update(**kwargs):
        status.update(kwargs);status['elapsed_seconds']=round(time.time()-start,2)
        write_json(out/'status.json',status)
        print(json.dumps(status,ensure_ascii=False),flush=True)
    try:
        random.seed(42);np.random.seed(42);torch.manual_seed(42);torch.set_num_threads(4)
        device=torch.device('mps' if torch.backends.mps.is_available() else 'cpu')
        config={'epochs':args.epochs,'seed':42,'device':str(device),'learning_rate':3e-4,
                'balanced':args.balanced,'weight_decay':0.01,'document_gradient_accumulation':8,'chunk_size':512,
                'overlap':64,'max_chunks':32,'chunk_selection':'evenly spaced including first and last',
                'split':'m_structural_disjoint','threshold':0.5,'fasttext_frozen':True,
                'test_used':False,'smoke_only':args.smoke,'torch':str(torch.__version__),
                'numpy':np.__version__,'python':platform.python_version()}
        config['source_sha256']={f.name:hashlib.sha256(f.read_bytes()).hexdigest() for f in [Path(__file__),ROOT/'scripts/skill_model.py']}
        config['data_revision']=json.loads((DATA/'download_manifest.json').read_text())['revision']
        write_json(out/'config.json',config)
        update(state='loading',device=str(device))
        df=pd.read_parquet(DATA/'primary.parquet',columns=['benchmark_id','label','skill_text','public_skill_text'])
        df['label']=pd.to_numeric(df['label']).astype(int)
        df['text']=df['skill_text'].where(df['skill_text'].notna(),df['public_skill_text'])
        split=pd.read_parquet(DATA/'splits/m_structural_disjoint.parquet',columns=['benchmark_id','split'])
        df=df.merge(split,on='benchmark_id',validate='one_to_one')
        # Test texts are not encoded or scored; only train and validation are used below.
        train=df.loc[df['split'].eq('train')].copy();val=df.loc[df['split'].eq('validation')].copy()
        if args.smoke:
            train=train.groupby('label',group_keys=False).head(2)
            val=val.groupby('label',group_keys=False).head(2)
        train=train.reset_index(drop=True);val=val.reset_index(drop=True)
        assert set(train.benchmark_id).isdisjoint(val.benchmark_id)
        class_counts=train['label'].value_counts().to_dict()
        class_weights={k:len(train)/(2*v) if args.balanced else 1.0 for k,v in class_counts.items()}
        config['train_class_counts']=class_counts
        config['document_loss_weights']=class_weights
        config['downstream_balance']='train-only oversampling to equal class counts' if args.balanced else 'none'
        write_json(out/'config.json',config)
        pd.concat([train[['benchmark_id','split','label']],val[['benchmark_id','split','label']]]).to_csv(out/'membership.csv',index=False)
        ft=compress_fasttext.models.CompressedFastTextKeyedVectors.load(str(ROOT/'data/embeddings/ft_cc.en.300_freqprune_100K_20K_pq_300.bin'))
        @lru_cache(maxsize=150000)
        def word_vector(token):return np.asarray(ft[token],dtype=np.float32)
        coverage={}
        def prepare(row):
            tokens=re.findall(r'\w+|[^\w\s]',row.text)
            if not tokens:raise ValueError('Empty document: '+row.benchmark_id)
            # Last range must reach the last token, without overlap-only redundant chunks.
            starts=[];s=0
            while s<len(tokens):
                starts.append(s)
                if s+512>=len(tokens):break
                s+=448
            selected=starts if len(starts)<=32 else [starts[i] for i in np.linspace(0,len(starts)-1,32,dtype=int)]
            emb=np.zeros((len(selected),512,300),dtype=np.float32);mask=np.zeros((len(selected),512),bool)
            intervals=[]
            for ci,s in enumerate(selected):
                words=tokens[s:s+512];emb[ci,:len(words)]=np.stack([word_vector(w) for w in words]);mask[ci,:len(words)]=True
                intervals.append((s,s+len(words)))
            covered=0;end=0
            for a,b in intervals:covered+=max(0,b-max(a,end));end=max(end,b)
            coverage[row.benchmark_id]={'benchmark_id':row.benchmark_id,'split':row.split,'original_tokens':len(tokens),
                'original_chunks':len(starts),'used_chunks':len(selected),'covered_tokens':covered,'coverage':covered/len(tokens)}
            return torch.from_numpy(emb).to(device),torch.from_numpy(mask).to(device)
        model=SkillClassifier().to(device);optimizer=torch.optim.AdamW(model.parameters(),lr=3e-4,weight_decay=0.01)
        loss_fn=nn.BCEWithLogitsLoss();best=-1.;stale=0;history=[]
        def evaluate(frame,extract=False):
            model.eval();ys=[];scores=[];vectors=[]
            with torch.no_grad():
                for i,row in enumerate(frame.itertuples()):
                    x,mask=prepare(row);logit,doc,_=model(x,mask)
                    ys.append(row.label);scores.append(logit.sigmoid().item())
                    if extract:vectors.append(doc.cpu().numpy())
                    if (i+1)%100==0:update(processed=i+1,total=len(frame))
            scores=np.array(scores);result=metrics(ys,scores>=.5,scores)
            return result,np.array(vectors) if extract else None,np.array(ys)
        for epoch in range(1,args.epochs+1):
            model.train();optimizer.zero_grad(set_to_none=True);loss_sum=0.;order=np.random.default_rng(42+epoch).permutation(len(train))
            update(state='training',epoch=epoch,processed=0,total=len(train))
            for step,idx in enumerate(order,1):
                row=next(train.iloc[[idx]].itertuples());x,mask=prepare(row)
                logit,_,_=model(x,mask);target=torch.tensor(float(row.label),device=device)
                loss=loss_fn(logit,target)*class_weights[row.label]
                group_start=((step-1)//8)*8;group_size=min(8,len(train)-group_start)
                (loss/group_size).backward();loss_sum+=loss.item()
                if step%8==0 or step==len(train):
                    nn.utils.clip_grad_norm_(model.parameters(),1.0);optimizer.step();optimizer.zero_grad(set_to_none=True)
                if step%25==0 or step==len(train):update(processed=step,total=len(train),train_loss=round(loss_sum/step,5))
            update(state='validating',epoch=epoch,processed=0,total=len(val))
            result,_,_=evaluate(val);record={'epoch':epoch,'train_loss':loss_sum/len(train),'validation':result};history.append(record)
            write_json(out/'history.json',history)
            if result['macro_f1']>best:
                best=result['macro_f1'];stale=0
                torch.save({'model_state_dict':{k:v.detach().cpu() for k,v in model.state_dict().items()},'epoch':epoch,'validation':result,'config':config},out/'best_model.pt')
            else:stale+=1
            pd.DataFrame(coverage.values()).to_csv(out/'coverage.csv',index=False)
            update(state='epoch_complete',epoch=epoch,validation=result,best_macro_f1=best)
            if stale>=2:break
        if args.smoke:
            update(state='smoke_complete',note='Small integration check only; not a performance evaluation.');return
        checkpoint=torch.load(out/'best_model.pt',map_location=device,weights_only=True);model.load_state_dict(checkpoint['model_state_dict'])
        update(state='extracting_train_vectors',processed=0,total=len(train))
        _,X_train,y_train=evaluate(train,True)
        update(state='extracting_validation_vectors',processed=0,total=len(val))
        neural_result,X_val,y_val=evaluate(val,True)
        np.savez_compressed(out/'document_vectors.npz',X_train=X_train,y_train=y_train,X_val=X_val,y_val=y_val,
                            train_ids=train.benchmark_id.to_numpy(dtype=str),validation_ids=val.benchmark_id.to_numpy(dtype=str))
        update(state='training_classifiers',models=['LR','SVM','RF','MLP'])
        X_fit,y_fit=X_train,y_train
        if args.balanced:
            rng=np.random.default_rng(42);largest=max(np.bincount(y_train))
            parts=[]
            for label in [0,1]:
                idx=np.flatnonzero(y_train==label)
                parts.append(np.r_[idx,rng.choice(idx,largest-len(idx),replace=True)])
            indices=rng.permutation(np.concatenate(parts))
            X_fit,y_fit=X_train[indices],y_train[indices]
            assert np.bincount(y_fit)[0]==np.bincount(y_fit)[1]
        config['downstream_fit_counts']={int(k):int(v) for k,v in zip(*np.unique(y_fit,return_counts=True))}
        write_json(out/'config.json',config)
        candidates={'LR':make_pipeline(StandardScaler(),LogisticRegression(max_iter=1000,random_state=42)),
          'SVM':make_pipeline(StandardScaler(),LinearSVC(max_iter=5000,random_state=42)),
          'RF':RandomForestClassifier(n_estimators=200,n_jobs=1,random_state=42),
          'MLP':make_pipeline(StandardScaler(),MLPClassifier(hidden_layer_sizes=(64,),max_iter=300,random_state=42))}
        def fit_one(item):
            import joblib
            name,clf=item;t0=time.time();clf.fit(X_fit,y_fit);pred=clf.predict(X_val)
            score=clf.predict_proba(X_val)[:,1] if hasattr(clf,'predict_proba') else clf.decision_function(X_val)
            result={'model':name,**metrics(y_val,pred,score),'seconds':time.time()-t0}
            joblib.dump(clf,out/f'{name}.joblib');return result
        with ThreadPoolExecutor(max_workers=4) as pool:results=list(pool.map(fit_one,candidates.items()))
        results.append({'model':'NeuralLinear',**neural_result})
        scores=pd.DataFrame(results).sort_values(['macro_f1','false_positive_rate'],ascending=[False,True])
        scores.to_csv(out/'validation_comparison.csv',index=False)
        pd.DataFrame(coverage.values()).to_csv(out/'coverage.csv',index=False)
        write_json(out/'summary.json',{'selection_basis':'validation macro-F1, ties by lower false-positive rate',
          'best_classifier':scores.iloc[0]['model'],'best_encoder_epoch':checkpoint['epoch'],
          'validation_results':scores.to_dict(orient='records'),'test_evaluated':False,
          'limited_documents':sum(c['coverage']<1 for c in coverage.values()),'runtime_seconds':time.time()-start})
        update(state='complete',selected_classifier=scores.iloc[0]['model'],test_used=False)
    except BaseException as exc:
        update(state='failed',error=repr(exc));raise

if __name__=='__main__':main()
