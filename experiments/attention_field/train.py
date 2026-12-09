"""Matched graph-free attention backbones with linear and gravitational heads."""
from pathlib import Path
import json,time,random,hashlib,sys,copy
import numpy as np,pandas as pd,torch
from torch.nn import functional as F
from sklearn.metrics import f1_score,roc_auc_score
from threadpoolctl import threadpool_limits
from network import AttentionField
ROOT=Path(__file__).resolve().parents[2];HOME=Path(__file__).parent;INPUT=ROOT/'experiments/exdata/cache/20261203_inputs';CACHE=HOME/'cache/security384_v1';RUN=HOME/'runs/20261203_field_01'

def metrics(y,s,t):
 p=s>=t;n0=int((y==0).sum());n1=int((y==1).sum());tp=int(((y==1)&p).sum());fp=int(((y==0)&p).sum());return dict(n=len(y),normal=n0,malicious=n1,tp=tp,fp=fp,fn=n1-tp,tn=n0-fp,tpr=tp/n1 if n1 else None,fpr=fp/n0 if n0 else None,macro_f1=float(f1_score(y,p,average='macro',labels=[0,1],zero_division=0)),roc_auc=float(roc_auc_score(y,s)) if n0 and n1 else None,threshold=float(t))
def recall_threshold(y,s,target=.956):
 positive=np.sort(s[y==1])[::-1];return float(positive[int(np.ceil(target*len(positive)))-1])
class Inputs:
 def __init__(self):
  assert (CACHE/'complete.json').exists(),'Build frozen encoder cache first'
  self.meta=pd.read_parquet(INPUT/'metadata.parquet');self.ids=np.load(INPUT/'ids.npy');assert np.array_equal(self.ids,self.meta.benchmark_id.to_numpy(str));self.refs=np.load(INPUT/'minilm_document_chunks.npy')[:,:16];mapping=np.load(CACHE/'chunk_to_unique.npy');self.rows=np.where(self.refs>=0,mapping[self.refs.clip(min=0)],-1);self.vectors=np.load(CACHE/'chunk_vectors.npy',mmap_mode='r');self.y=self.meta.label.to_numpy(np.int64)
 def batch(self,indices,device):
  r=self.rows[indices];mask=r>=0;x=np.array(self.vectors[r.clip(min=0)],dtype=np.float32);x[~mask]=0;return torch.from_numpy(x).to(device),torch.from_numpy(mask).to(device),torch.tensor(self.y[indices],device=device)
@torch.no_grad()
def infer(net,data,ix,device,embeddings=False):
 net.eval();scores=[];vectors=[];weights=[]
 for i in range(0,len(ix),256):
  x,m,y=data.batch(ix[i:i+256],device);logits,z,a,d=net(x,m);scores.extend((logits[:,1]-logits[:,0]).cpu().tolist())
  if embeddings:vectors.append(z.cpu().numpy());weights.append(a.cpu().numpy())
 return (np.asarray(scores),np.concatenate(vectors),np.concatenate(weights)) if embeddings else np.asarray(scores)
def main():
 RUN.mkdir(parents=True,exist_ok=True)
 if (RUN/'status.json').exists():raise RuntimeError('Existing run; refusing silent retraining')
 threadpool_limits(4);torch.set_num_threads(4);random.seed(42);np.random.seed(42);torch.manual_seed(42);device='mps' if torch.backends.mps.is_available() else 'cpu';start=time.time()
 def write(name,v):(RUN/name).write_text(json.dumps(v,ensure_ascii=False,indent=2))
 def status(**v):write('status.json',dict(elapsed_seconds=round(time.time()-start,1),device=device,**v))
 status(state='loading');data=Inputs();ix={s:np.where(data.meta.split.to_numpy()==s)[0] for s in ['train','validation','test','external_eval']};tr=ix['train'];va=ix['validation']
 assert len(tr)==36338 and len(va)==4035 and len(ix['test'])==1384 and len(ix['external_eval'])==8103
 for s in ix:
  for z in ix:
   if s!=z:assert not set(data.meta.iloc[ix[s]].group_id)&set(data.meta.iloc[ix[z]].group_id)
 counts=np.bincount(data.y[tr],minlength=2);cw=torch.tensor(len(tr)/(2*counts),dtype=torch.float32,device=device)
 plan=dict(seed=42,device=device,input='Original ExData prepared text and existing frozen token cache, NOT translated English corpus; max100k chars,128-token windows,stride110,uniform cap16chunks',encoder='Security-pretrained MiniLM backbone384 frozen before any benchmark-label training',trainable='384->128 projection + positional embeddings + two 4-head Transformer encoder layers + gated attention pooling + normalized document128 + classifier',class_counts_train=counts.tolist(),loss_class_weights=cw.cpu().tolist(),class_balance='Natural document counts, inverse-frequency weighted CE; no oversampling',warmup='1 shared linear-head attention epoch, identical warm-start for both arms',variants=['linear','gravity'],epochs_max=4,early_stopping=2,batch_size=128,lr=.0003,gravity=dict(prototypes_per_class=16,class_mass_sum=1,epsilon=.05,alpha_bounds=[.5,4],initialization='KMeans on up to2048 TRAIN vectors per class from shared warm-start',extra_loss='.05 prototype distance margin(.2) + .001 within-class diversity hinge(.3)'),selection='Lowest real validation FPR at validation target TPR .956; ties highest macro F1; checkpoints and thresholds fixed before test predictions',test_policy='Final predictions only after both checkpoints fixed; no abstention/Unknown applied to hide false positives',limits='Single seed, reused exploratory official holdout; additional normal labels weak_static. Frozen English encoder with multilingual original text, cap16 can omit content. This compares trained systems, not only heads on identical final embeddings.',source_hashes={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in HOME.glob('*.py')},input_manifest=json.loads((CACHE/'complete.json').read_text()))
 write('plan.json',plan);rng=np.random.default_rng(42);history=[]
 def epoch(net,opt,stage,number):
  net.train();total=0.;largest=0.
  for step,begin in enumerate(range(0,len(tr),128)):
   b=order[begin:begin+128];x,m,y=data.batch(b,device);logits,z,a,d=net(x,m);loss=F.cross_entropy(logits,y,weight=cw)
   if net.kind=='gravity':
    nearest=d.min(-1).values;pos=nearest.gather(1,y[:,None]).squeeze(1);neg=nearest.gather(1,(1-y)[:,None]).squeeze(1);loss=loss+.05*F.relu(.2+pos-neg).mean()+.001*net.gravity.diversity_loss()
   if not torch.isfinite(loss):raise RuntimeError('Nonfinite loss')
   opt.zero_grad();loss.backward();norm=torch.nn.utils.clip_grad_norm_([p for p in net.parameters() if p.requires_grad],1.)
   if not torch.isfinite(norm):raise RuntimeError('Nonfinite gradient')
   largest=max(largest,float(norm.detach().cpu()));opt.step();total+=float(loss.detach().cpu())*len(b)
   if step%70==0:status(state='training',stage=stage,epoch=number,step=step,total_steps=int(np.ceil(len(tr)/128)))
  assert largest>0
  return total/len(tr)
 try:
  shared=AttentionField('linear').to(device);opt=torch.optim.AdamW([p for p in shared.parameters() if p.requires_grad],lr=.0003,weight_decay=.01);order=rng.permutation(tr);loss=epoch(shared,opt,'shared_warmup',1);common={k:v.detach().cpu().clone() for k,v in shared.state_dict().items()};torch.save(common,RUN/'shared_warmup.pt');history.append(dict(kind='shared',epoch=1,train_loss=loss));del shared,opt
  fixed=[]
  for kind in ['linear','gravity']:
   torch.manual_seed(42);rng=np.random.default_rng(42);net=AttentionField(kind).to(device);net.load_state_dict(common);initial={k:v.detach().cpu().clone() for k,v in net.state_dict().items()}
   if kind=='gravity':
    init_ix=np.concatenate([rng.choice(tr[data.y[tr]==c],min(2048,int((data.y[tr]==c).sum())),replace=False) for c in [0,1]]);_,vectors,_=infer(net,data,init_ix,device,True);net.gravity.initialize_from_train(torch.from_numpy(vectors),data.y[init_ix]);write('prototype_initialization.json',dict(documents=len(init_ix),ids=data.ids[init_ix].tolist(),classes=np.bincount(data.y[init_ix]).tolist(),fit_split='train'))
   opt=torch.optim.AdamW([p for p in net.parameters() if p.requires_grad],lr=.0003,weight_decay=.01);best=None;stale=0;beststate=None;bestspec=None
   for ep in range(1,5):
    order=rng.permutation(tr);loss=epoch(net,opt,kind,ep);scores=infer(net,data,va,device);threshold=recall_threshold(data.y[va],scores);m=metrics(data.y[va],scores,threshold);key=(m['fpr'],-m['macro_f1']);row=dict(kind=kind,epoch=ep,train_loss=loss,**m);history.append(row);write('history.json',history);print(json.dumps(row),flush=True)
    if best is None or key<best:
     best=key;beststate={k:v.detach().cpu().clone() for k,v in net.state_dict().items()};bestspec=dict(kind=kind,selected_epoch=ep,threshold=threshold,validation=m);stale=0
    else:stale+=1
    if stale>=2:break
   net.load_state_dict(beststate);changed=[k for k in initial if not torch.equal(initial[k],beststate[k])];assert any(k.startswith('encoder.') for k in changed) and any(k.startswith('pool_') for k in changed)
   if kind=='gravity':assert any(k.startswith('gravity.') for k in changed);assert torch.allclose(net.gravity.mass_logits.softmax(-1).sum(-1),torch.ones(2,device=device))
   torch.save(dict(state_dict=beststate,kind=kind,config=dict(max_chunks=16,dimension=128,encoder_frozen=True,cache='security384_v1')),RUN/f'{kind}_selected.pt');fixed.append(bestspec)
   vs=infer(net,data,va,device);np.savez_compressed(RUN/f'{kind}_validation.npz',ids=data.ids[va],y=data.y[va],scores=vs,threshold=bestspec['threshold']);del net,opt
  write('fixed_evaluation_plan.json',dict(models=fixed,target_validation_tpr=.956,selection_used_test=False,decisions='binary only, no rejected examples'))
  # Evaluation boundary: no updates or checkpoint changes below.
  status(state='evaluating');results=[]
  for spec in fixed:
   kind=spec['kind'];ck=torch.load(RUN/f'{kind}_selected.pt',map_location='cpu',weights_only=True);net=AttentionField(kind).to(device);net.load_state_dict(ck['state_dict'])
   for split in ['validation','test','external_eval']:
    ii=ix[split];s=infer(net,data,ii,device);np.savez_compressed(RUN/f'{kind}_{split}.npz',ids=data.ids[ii],y=data.y[ii],scores=s,threshold=spec['threshold'])
    for policy,t in [('high_recall',spec['threshold']),('default_0',0.)]:results.append(dict(model=kind,split=split,policy=policy,**metrics(data.y[ii],s,t)))
   # Training-only projection data; never fit PCA on test.
   sample=rng.choice(tr,min(2000,len(tr)),replace=False);scores,z,att=infer(net,data,sample,device,True);np.savez_compressed(RUN/f'{kind}_train_vectors.npz',ids=data.ids[sample],y=data.y[sample],z=z,attention=att,chunk_mask=data.rows[sample]>=0)
   if kind=='gravity':write('field_parameters.json',dict(alpha=float(net.gravity.alpha.detach().cpu()),epsilon=net.gravity.epsilon,scale=float(net.log_scale.exp().detach().cpu()),class_masses=net.gravity.mass_logits.softmax(-1).detach().cpu().tolist(),mass_sums=net.gravity.mass_logits.softmax(-1).sum(-1).detach().cpu().tolist()))
   del net
  write('results.json',results);pd.DataFrame(results).to_csv(RUN/'results.csv',index=False);pd.DataFrame(history).to_csv(RUN/'history.csv',index=False)
  write('verification.json',dict(graph_used=False,encoder_frozen=True,finite_losses_and_gradients=True,attention_and_encoder_updated=True,prototypes_and_mass_updated=True,class_mass_sums_one=True,train_validation_test_external_groups_disjoint=True,prototype_initialization_train_only=True,selected_before_test=True,unknown_rejection=False,head_and_backbone_trained=True,feature_cache_shared_between_arms=True,limitations=plan['limits']))
  src=RUN/'source';src.mkdir(exist_ok=True)
  for p in HOME.glob('*.py'):(src/p.name).write_bytes(p.read_bytes())
  status(state='complete');print(pd.DataFrame(results).round(4).to_string(index=False),flush=True)
 except BaseException as e:status(state='failed',error=repr(e));raise
if __name__=='__main__':main()
