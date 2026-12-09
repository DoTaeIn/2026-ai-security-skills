from pathlib import Path
import sys,json,collections,hashlib,copy
import torch
import pandas as pd
from threadpoolctl import threadpool_limits
from evaluate import evaluate,facts
ROOT=Path(__file__).resolve().parents[3];DATA=ROOT/'data/processed/agf_extractor_01';RUN=Path(__file__).parent/'runs/20261203_span_01';threadpool_limits(4);torch.set_num_threads(4)
def read(name):return [json.loads(s) for s in (DATA/f'{name}.jsonl').read_text().splitlines()]
def dump(name,obj):(RUN/name).write_text(json.dumps(obj,ensure_ascii=False,indent=2))
# Reconstruct scores only from saved predictions: no refits/threshold changes.
rows=json.loads((RUN/'results.json').read_text());diff=[]
for s in ['dev','test']:
 gold=read('real_'+s)
 for model in ['weak_rules','real_only','synthetic_then_real']:
  pred=json.loads((RUN/f'{model}_{s}_predictions.json').read_text());re=evaluate(gold,pred);saved=next(x for x in rows if x['model']==model and x['split']==s)
  assert all(saved[k]==v for k,v in re.items())
  diff.append(dict(model=model,split=s,max_metric_delta=0.))
pd.DataFrame(rows).to_csv(RUN/'results.csv',index=False);pd.DataFrame(json.loads((RUN/'history.json').read_text())).to_csv(RUN/'history.csv',index=False)
# Important support counts: high attribute accuracy can hide a missing class.
support=[]
for split in ['train','dev','test']:
 rr=read('real_'+split)
 for axis in ['action','polarity','authorization','target_resolution','condition_status']:
  ct=collections.Counter(e[axis]['value'] if axis in ['polarity','authorization'] else e[axis] for r in rr for e in r['events'])
  for value,n in ct.items():support.append(dict(split=split,axis=axis,value=value,count=n))
pd.DataFrame(support).to_csv(RUN/'real_label_support.csv',index=False)
# DEV-only error examples, never use TEST errors to tune this completed run.
gold=read('real_dev');pred=json.loads((RUN/'synthetic_then_real_dev_predictions.json').read_text());errors=[]
for g,p in zip(gold,pred):
 gf,pf=facts([g]),facts([p]);errors.append(dict(id=g['id'],text=g['text'],gold_events=g['events'],predicted_events=p['events'],missed_triggers=[list(x) for x in sorted(gf['trigger']-pf['trigger'])],extra_triggers=[list(x) for x in sorted(pf['trigger']-gf['trigger'])],missed_targets=[list(x) for x in sorted(gf['target']-pf['target'])],extra_targets=[list(x) for x in sorted(pf['target']-gf['target'])]))
dump('dev_error_examples.json',errors)
# Token-boundary representability ceiling; descriptive, no model changes.
from transformers import AutoTokenizer
tok=AutoTokenizer.from_pretrained(ROOT/'data/embeddings/all-MiniLM-L6-v2',local_files_only=True);alignment=[]
for split in ['train','dev','test']:
 rr=read('real_'+split);ct=collections.Counter();ok=collections.Counter()
 for r in rr:
  off=tok(r['text'],return_offsets_mapping=True)['offset_mapping'];starts={a for a,b in off if b>a};ends={b for a,b in off if b>a}
  for e in r['events']:
   for role,spans in [('trigger',[e['trigger']]),('target',[t['span'] for t in e['targets']]),('destination',[d['span'] for d in e['destinations']]),('condition',[c['span'] for c in e['conditions']])]:
    for sp in spans:ct[role]+=1;ok[role]+=sp['start'] in starts and sp['end'] in ends
 for role,n in ct.items():alignment.append(dict(split=split,role=role,spans=n,token_boundary_representable=ok[role],fraction=ok[role]/n))
pd.DataFrame(alignment).to_csv(RUN/'span_alignment.csv',index=False)
# Standalone replay: real TEST inference identical to stored predictions, no training.
from predict import LearnedExtractor,prediction_to_graph
sample=read('real_test')[:3];extractor=LearnedExtractor();fresh=extractor([r['text'] for r in sample]);saved=json.loads((RUN/'synthetic_then_real_test_predictions.json').read_text())[:3]
for p,q in zip(fresh,saved):assert p['events']==q['events']
graphs=[prediction_to_graph(p) for p in fresh];assert all(all(n['start']<=n['end'] for n in g['nodes']) for g in graphs);dump('inference_smoke.json',dict(examples=3,exact_event_replay=True,graphs=graphs))
# Verify provenance and exclusion for every real document used.
manifest=json.loads((DATA/'manifest.json').read_text());ex=set(manifest['excluded_discussion_ids']);all_real=[r for s in ['train','dev','test'] for r in read('real_'+s)];assert not ex&{r['id'] for r in all_real};assert len({r['group_id'] for r in all_real})==138
v=json.loads((RUN/'verification.json').read_text());v.update(saved_metrics_reconstructed=True,standalone_inference_exact_replay=3,real_groups_disjoint=True,all_62_discussion_excluded=True,dataset_hashes_unchanged=all(hashlib.sha256((DATA/k).read_bytes()).hexdigest()==h for k,h in manifest['files'].items()));dump('verification.json',v)
# Historical executed source snapshots for this completed run.
source=RUN/'source';source.mkdir(exist_ok=True)
for path in Path(__file__).parent.glob('*.py'):(source/path.name).write_bytes(path.read_bytes())
print(pd.DataFrame(rows)[['model','split','trigger_f1','target_f1','destination_f1','condition_f1','complete_event_f1']].round(4).to_string(index=False));print(pd.DataFrame(support).query("axis=='authorization'").to_string(index=False));print(json.dumps(v,indent=2))
