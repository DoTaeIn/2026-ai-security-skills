from pathlib import Path
import json,sys,hashlib
import numpy as np,pandas as pd,torch
from sklearn.decomposition import PCA
from threadpoolctl import threadpool_limits
from train import Inputs,metrics,recall_threshold,infer
from network import AttentionField
ROOT=Path(__file__).resolve().parents[2];HOME=Path(__file__).parent;RUN=HOME/'runs/20261203_field_01';OLD=ROOT/'experiments/exdata/runs/20261203_exdata_01';threadpool_limits(4);torch.set_num_threads(4)
def dump(name,x):(RUN/name).write_text(json.dumps(x,ensure_ascii=False,indent=2))
def fastmetrics(y,p):
 n0=(y==0).sum();n1=(y==1).sum();tp=((y==1)&p).sum();fp=((y==0)&p).sum();fn=n1-tp;tn=n0-fp
 return np.array([tp/n1,fp/n0,.5*(2*tp/max(1,2*tp+fp+fn)+2*tn/max(1,2*tn+fp+fn))])
def main():
 assert json.loads((RUN/'status.json').read_text())['state']=='complete'
 results=json.loads((RUN/'results.json').read_text());plan=json.loads((RUN/'fixed_evaluation_plan.json').read_text());data=Inputs();neural=[]
 for r in results:
  z=np.load(RUN/f"{r['model']}_{r['split']}.npz");m=metrics(z['y'],z['scores'],r['threshold']);assert all(m[k]==r[k] for k in m)
 for spec in plan['models']:
  z=np.load(RUN/f"{spec['kind']}_validation.npz");assert recall_threshold(z['y'],z['scores'])==spec['threshold']
 # Add same-data historical TF-IDF SVM reference without refitting or test selection.
 v=np.load(OLD/'tfidf_svm_validation.npz');t=recall_threshold(v['y'],v['scores'])
 for split,file in [('validation','tfidf_svm_validation.npz'),('test','tfidf_svm_test_high_recall.npz'),('external_eval','tfidf_svm_external_eval_high_recall.npz')]:
  z=np.load(OLD/file);current=np.load(RUN/f'linear_{split}.npz');assert np.array_equal(z['ids'],current['ids']) and np.array_equal(z['y'],current['y'])
  for policy,threshold in [('high_recall',t),('default_0',0.)]:results.append(dict(model='tfidf_svm_reference',split=split,policy=policy,**metrics(z['y'],z['scores'],threshold)))
 pd.DataFrame(results).to_csv(RUN/'comparison.csv',index=False);dump('comparison.json',results)
 # Paired owner/family-group bootstrap, fixed validation thresholds.
 a=np.load(RUN/'linear_test.npz');b=np.load(RUN/'gravity_test.npz');assert np.array_equal(a['ids'],b['ids']);y=a['y'];pa=a['scores']>=a['threshold'];pb=b['scores']>=b['threshold'];meta=data.meta.set_index('benchmark_id').loc[a['ids']];groups=meta.group_id.to_numpy();bags=[]
 for group in np.unique(groups):
  indices=np.where(groups==group)[0];kind='mixed' if len(np.unique(y[indices]))==2 else str(int(y[indices[0]]));bags.append((kind,indices))
 strata=[[ii for k,ii in bags if k==name] for name in sorted(set(k for k,ii in bags))];rng=np.random.default_rng(42);deltas=[]
 for _ in range(1000):
  selected=np.concatenate([pool[j] for pool in strata for j in rng.integers(0,len(pool),size=len(pool))]);deltas.append(fastmetrics(y[selected],pb[selected])-fastmetrics(y[selected],pa[selected]))
 delta=fastmetrics(y,pb)-fastmetrics(y,pa);ci=np.quantile(deltas,[.025,.975],axis=0);rows=[dict(metric=k,gravity_minus_linear=float(delta[i]),ci_low=float(ci[0,i]),ci_high=float(ci[1,i]),bootstrap_samples=1000,unit='owner/family/duplicate group; stratified by class composition') for i,k in enumerate(['tpr','fpr','macro_f1'])];pd.DataFrame(rows).to_csv(RUN/'paired_cluster_intervals.csv',index=False)
 # Inference replay from fixed cached inputs across CPU vs training backend.
 replay=[]
 for kind in ['linear','gravity']:
  ck=torch.load(RUN/f'{kind}_selected.pt',map_location='cpu',weights_only=True);net=AttentionField(kind);net.load_state_dict(ck['state_dict']);z=np.load(RUN/f'{kind}_test.npz');ids=z['ids'][:6];idx=data.meta.index[data.meta.benchmark_id.isin(ids)].to_numpy();assert np.array_equal(data.ids[idx],ids);scores=infer(net,data,idx,'cpu');err=float(np.max(np.abs(scores-z['scores'][:6])));assert err<.01;replay.append(dict(kind=kind,documents=6,max_cached_cpu_vs_saved_score_difference=err));del net
 dump('cache_inference_smoke.json',replay)
 # Field visualization is projected TRAIN data, not a 2D decision boundary.
 ck=torch.load(RUN/'gravity_selected.pt',map_location='cpu',weights_only=True);net=AttentionField('gravity');net.load_state_dict(ck['state_dict']);net.eval();v=np.load(RUN/'gravity_train_vectors.npz');pca=PCA(2,random_state=42).fit(v['z']);xy=pca.transform(v['z']);centers=torch.nn.functional.normalize(net.gravity.prototypes.detach(),dim=-1).numpy();cp=pca.transform(centers.reshape(-1,128)).reshape(2,16,2);mass=net.gravity.mass_logits.softmax(-1).detach().numpy()
 q=torch.tensor(v['z'][::35].copy(),requires_grad=True);scores,_=net.gravity(q);grad=torch.autograd.grad((scores[:,1]-scores[:,0]).sum(),q)[0].detach().numpy();directions=grad@pca.components_.T;directions/=np.linalg.norm(directions,axis=1,keepdims=True).clip(min=1e-8)
 import matplotlib
 matplotlib.use('Agg')
 import matplotlib.pyplot as plt
 fig,ax=plt.subplots(figsize=(9,6));colors=['#2979b9','#d75136']
 for cls,name in [(0,'Benign'),(1,'Malicious')]:
  take=v['y']==cls;ax.scatter(xy[take,0],xy[take,1],s=9,alpha=.25,c=colors[cls],label=f'{name} train documents');ax.scatter(cp[cls,:,0],cp[cls,:,1],s=100+1500*mass[cls],marker='*',color=colors[cls],edgecolors='black',linewidths=.5,label=f'{name} prototypes')
 loc=xy[::35];ax.quiver(loc[:,0],loc[:,1],directions[:,0],directions[:,1],color='#666666',alpha=.45,scale=30,width=.002)
 ax.set(xlabel='PC1 (train fit)',ylabel='PC2 (train fit)',title='Graph-free attention + gravitational prototypes (128D projected to 2D)');ax.legend(fontsize=8);ax.grid(alpha=.15);fig.text(.02,.01,'Arrows: projected gradient of malicious minus benign log-attraction, normalized for display. Not a 2D decision boundary.',fontsize=8);fig.tight_layout(rect=[0,.04,1,1]);fig.savefig(RUN/'field_projection.png',dpi=160);plt.close(fig)
 dump('field_projection_metadata.json',dict(fit_split='train only',documents=len(v['z']),dimension=128,pca_explained_variance_ratio=pca.explained_variance_ratio_.tolist(),arrow='Gradient of 128D logS_mal-logS_benign projected onto train-fitted PCA components, then normalized for visualization',not_decision_boundary=True,not_calibrated_probability=True))
 # Fresh text replay and attention examples; no text/commands executed.
 from predict import SkillField
 original=pd.read_parquet(OLD/'prepared.parquet',columns=['benchmark_id','text']).set_index('benchmark_id').text
 z=np.load(RUN/'gravity_test.npz');fresh_model=SkillField();fresh=[]
 for i,docid in enumerate(z['ids'][:3]):
  pred=fresh_model(original[docid]);err=abs(pred['score']-float(z['scores'][i]));fresh.append(dict(benchmark_id=docid,score_difference=err,prediction_matches=pred['prediction']==int(z['scores'][i]>=z['threshold']),token_coverage=pred['token_coverage']));assert err<.05
 dump('fresh_text_smoke.json',fresh)
 val=np.load(RUN/'gravity_validation.npz');examples=[]
 for cls in [0,1]:
  k=int(np.where(val['y']==cls)[0][0]);docid=val['ids'][k];pred=fresh_model(original[docid]);examples.append(dict(benchmark_id=docid,label=cls,score=pred['score'],prediction=pred['prediction'],token_coverage=pred['token_coverage'],top_chunks=pred['top_chunks']))
 dump('attention_examples_dev.json',examples)
 verification=json.loads((RUN/'verification.json').read_text());verification.update(saved_metrics_reconstructed=True,thresholds_reconstructed_on_validation=True,svm_reference_ids_labels_match=True,cached_cpu_smoke_documents=12,fresh_text_smoke_documents=3,fresh_text_predictions_match=all(x['prediction_matches'] for x in fresh),pca_fit_train_only=True,cluster_intervals='1000 paired, fixed thresholds, one training seed; pointwise exploratory')
 dump('verification.json',verification)
 # Archive source files actually used; training source hashes remain in plan.json.
 source=RUN/'source';source.mkdir(exist_ok=True)
 for p in HOME.glob('*.py'):(source/p.name).write_bytes(p.read_bytes())
 print(pd.DataFrame(results).query("policy=='high_recall'")[['model','split','macro_f1','tpr','fpr','tp','fp']].round(4).to_string(index=False));print(pd.DataFrame(rows).round(4).to_string(index=False));print(json.dumps(verification,indent=2))
if __name__=='__main__':main()
