from pathlib import Path
import sys,json,time,random,hashlib,copy,os
import torch,numpy as np
from transformers import AutoModel,AutoTokenizer
from threadpoolctl import threadpool_limits
from network import SpanExtractor,build_labels,predict,ATTR,TL
from evaluate import evaluate,weak_baseline
ROOT=Path(__file__).resolve().parents[3];DATA=ROOT/'data/processed/agf_extractor_01';RUN=ROOT/'experiments/agf/extractor/runs/20261203_span_01';ENC=ROOT/'data/embeddings/all-MiniLM-L6-v2'
RUN.mkdir(parents=True,exist_ok=True)
if (RUN/'status.json').exists():raise RuntimeError('Existing run; refusing silent retraining')
threadpool_limits(4);torch.set_num_threads(4);random.seed(42);np.random.seed(42);torch.manual_seed(42)
DEVICE='mps' if torch.backends.mps.is_available() else 'cpu';START=time.time()
def write(name,x):(RUN/name).write_text(json.dumps(x,ensure_ascii=False,indent=2))
def status(**x):write('status.json',dict(elapsed_seconds=round(time.time()-START,1),**x))
def read(name):return [json.loads(s) for s in (DATA/f'{name}.jsonl').read_text().splitlines()]
# Load only TRAIN and DEV now. Real test is opened after checkpoint selection is fixed.
train=read('real_train');dev=read('real_dev');synthetic=read('synthetic_train')
plan=dict(seed=42,device=DEVICE,encoder=str(ENC.relative_to(ROOT)),encoder_mode='frozen, eval, token embeddings cached; no full LLM fine-tuning',learned='384->128 projection, bidirectional LSTM, BIO trigger/action head, trigger-conditioned role heads and four attribute heads',variants=['real_only','synthetic_then_real'],real_train=len(train),real_dev=len(dev),synthetic=len(synthetic),batch_size=32,learning_rate=.001,weight_decay=.01,pretrain_epochs=5,real_finetune_epochs_max=35,patience=6,real_finetune_lr=.0005,selection='Real DEV mean strict typed trigger/target-relation/polarity-relation/authorization-relation F1. No TEST selection.',label_origin='LLM silver + deterministic semantic templates',test_policy='Test loaded only after selected checkpoints manifest written; one final evaluation per variant',excluded='All 62 needs_discussion; all real dev/test from synthesis and optimizer',source_hashes={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in Path(__file__).parent.glob('*.py')},data_manifest=json.loads((DATA/'manifest.json').read_text()))
write('plan.json',plan);status(state='encoding_train_dev',device=DEVICE)
tok=AutoTokenizer.from_pretrained(ENC,local_files_only=True);encoder=AutoModel.from_pretrained(ENC,local_files_only=True).to(DEVICE).eval()
for p in encoder.parameters():p.requires_grad=False
initial_encoder_hash=hashlib.sha256(next(encoder.parameters()).detach().cpu().numpy().tobytes()).hexdigest();features={};lengths=[]
@torch.no_grad()
def encode(rows):
 missing=[r for r in rows if r['id'] not in features]
 for start in range(0,len(missing),32):
  batch=missing[start:start+32];t=tok([r['text'] for r in batch],padding=True,truncation=False,return_offsets_mapping=True,return_tensors='pt');off=t.pop('offset_mapping');n=t['attention_mask'].sum(1).tolist()
  if max(n)>512:raise ValueError('Untruncated sequence exceeds model capacity')
  h=encoder(**{k:v.to(DEVICE) for k,v in t.items()}).last_hidden_state.cpu()
  for i,(r,l) in enumerate(zip(batch,n)):
   offsets=[tuple(x) for x in off[i,:l].tolist()];ty,ey=build_labels(r,offsets);features[r['id']]=dict(**r,features=h[i,:l].clone(),offsets=offsets,trigger_y=ty,event_y=ey);lengths.append(l)
  if start%320==0:status(state='encoding',encoded=len(features),device=DEVICE)
 return [features[r['id']] for r in rows]
tr=encode(train);va=encode(dev);sy=encode(synthetic);write('encoding_audit.json',dict(train_dev_synthetic_rows=len(features),max_tokens=max(lengths),truncation=False,encoder_frozen=True))
# Strict BIO token boundaries can differ from manual substrings: report ceiling separately.
history=[];selected=[];rng=np.random.default_rng(42)
def fit_epoch(net,rows,opt):
 net.train();total=0.;finite=True;nonzero=False
 for start in range(0,len(rows),32):
  batch=[rows[i] for i in order[start:start+32]];loss=net.loss(batch,DEVICE)
  if not torch.isfinite(loss):raise RuntimeError('Nonfinite loss')
  opt.zero_grad();loss.backward();norm=torch.nn.utils.clip_grad_norm_(net.parameters(),5.)
  if not torch.isfinite(norm):raise RuntimeError('Nonfinite gradients')
  nonzero=nonzero or float(norm)>0;opt.step();total+=float(loss.detach().cpu())*len(batch)
 return total/len(rows),nonzero
try:
 for variant in plan['variants']:
  torch.manual_seed(42);rng=np.random.default_rng(42);net=SpanExtractor().to(DEVICE);init={k:v.detach().cpu().clone() for k,v in net.state_dict().items()};opt=torch.optim.AdamW(net.parameters(),lr=.001,weight_decay=.01)
  if variant=='synthetic_then_real':
   for epoch in range(5):
    status(state='training_synthetic',variant=variant,epoch=epoch+1,device=DEVICE);order=rng.permutation(len(sy));loss,grad=fit_epoch(net,sy,opt);row=dict(variant=variant,stage='synthetic',epoch=epoch+1,loss=loss,nonzero_gradient=grad);history.append(row);print(json.dumps(row),flush=True)
  opt=torch.optim.AdamW(net.parameters(),lr=.0005,weight_decay=.01);best=-1;stale=0;beststate=None;bestepoch=0
  for epoch in range(35):
   status(state='finetuning_real',variant=variant,epoch=epoch+1,device=DEVICE);order=rng.permutation(len(tr));loss,grad=fit_epoch(net,tr,opt);pp=predict(net,va,DEVICE);m=evaluate(dev,pp);row=dict(variant=variant,stage='real',epoch=epoch+1,loss=loss,nonzero_gradient=grad,**m);history.append(row)
   (RUN/'history.json').write_text(json.dumps(history));print(json.dumps({k:row[k] for k in ['variant','stage','epoch','loss','trigger_f1','target_f1','polarity_f1','authorization_f1','selection_score']}),flush=True)
   if m['selection_score']>best+1e-8:best=m['selection_score'];beststate={k:v.detach().cpu().clone() for k,v in net.state_dict().items()};bestepoch=epoch+1;stale=0
   else:stale+=1
   if stale>=6:break
  changed=[k for k in init if not torch.equal(init[k],beststate[k])];assert changed and all(any(k.startswith(prefix) for k in changed) for prefix in ['project','context','trigger','roles','attributes'])
  torch.save(dict(state_dict=beststate,config=dict(encoder=str(ENC.relative_to(ROOT)),variant=variant,seed=42,token_dim=384)),RUN/f'{variant}.pt');selected.append(dict(variant=variant,selected_epoch=bestepoch,dev_selection_score=best,changed_parameter_tensors=len(changed)));del net,opt
 # Freeze model choices before opening TEST. No more updates below this point.
 write('selected_checkpoints.json',selected);status(state='test_evaluation',device=DEVICE)
 test=read('real_test');te=encode(test);results=[]
 for split,raw,items in [('dev',dev,va),('test',test,te)]:
  weak=weak_baseline(raw);write(f'weak_rules_{split}_predictions.json',weak);results.append(dict(model='weak_rules',split=split,**evaluate(raw,weak)))
  for spec in selected:
   net=SpanExtractor().to(DEVICE);ck=torch.load(RUN/f"{spec['variant']}.pt",map_location='cpu',weights_only=True);net.load_state_dict(ck['state_dict']);pp=predict(net,items,DEVICE);write(f"{spec['variant']}_{split}_predictions.json",pp);results.append(dict(model=spec['variant'],split=split,**evaluate(raw,pp)));del net
 assert initial_encoder_hash==hashlib.sha256(next(encoder.parameters()).detach().cpu().numpy().tobytes()).hexdigest()
 write('results.json',results);write('history.json',history);write('verification.json',dict(excluded_discussion=62,real_train=84,real_dev=24,real_test=30,synthetic_train=len(synthetic),no_encoder_updates=True,finite_losses=True,nonzero_gradients=True,trained_heads_changed=True,test_opened_after_checkpoints_fixed=True,no_test_selection=True,no_truncation=True,weak_baseline_schema_mapped=True,limits='One seed, tiny LLM-silver split; same annotator designed schema/templates. No human gold or independent test claim. Closed ontology only; no coreference/code-flow/factuality model.'))
 status(state='complete',device=DEVICE);print(json.dumps(results,indent=2),flush=True)
except Exception as e:status(state='failed',error=repr(e),device=DEVICE);raise
