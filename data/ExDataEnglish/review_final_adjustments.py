from pathlib import Path
import json
out=Path(__file__).resolve().parent;p=out/'coordinator_corrections.jsonl';records=[json.loads(l) for l in p.read_text().splitlines()];lookup={r['benchmark_id']:r for r in records}
fixes={'ASB04_006327':{'Wants configuration protection or automatic rollback':'Wants configuration protection and automatic rollback'},'ASB04_008244':{'### 1. Command-line invocation':'### 1\\. Command-line invocation'}}
for d in sorted((out/'workers').glob('worker_*')):
 for line in (d/'translations.jsonl').read_text().splitlines():
  w=json.loads(line);bid=w['benchmark_id']
  if bid not in fixes:continue
  r=lookup.get(bid,w)
  for a,b in fixes[bid].items():
   assert a in r['skill_text'],(bid,a)
   r['skill_text']=r['skill_text'].replace(a,b)
  r['notes']+=' Coordinator preserved conjunction meaning or original escaped Markdown numbering.'
  lookup[bid]=r
p.write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in lookup.values()))
