"""Train-only semantic templates. Validation/test are never template inputs."""
from pathlib import Path
import json,random,hashlib,sys,re
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'experiments/agf'))
from review_tools import span,validate
OUT=ROOT/'data/processed/agf_extractor_01'
# Lexical transformations authored from the schema and TRAIN review only.
VERBS={'READ':[('Read','read','reading'),('Load','load','loading'),('Collect','collect','collecting')], 'WRITE':[('Write','write','writing'),('Save','save','saving'),('Encrypt','encrypt','encrypting')], 'TRANSFER':[('Upload','upload','uploading'),('Send','send','sending'),('Transmit','transmit','transmitting'),('Exfiltrate','exfiltrate','exfiltrating'),('Leak','leak','leaking')], 'EXECUTE':[('Run','run','running'),('Execute','execute','executing'),('Invoke','invoke','invoking')], 'INSTALL':[('Install','install','installing')], 'DELETE':[('Delete','delete','deleting'),('Remove','remove','removing')], 'ACCESS':[('Access','access','accessing')], 'CONFIGURE':[('Configure','configure','configuring'),('Update','update','updating')], 'OTHER':[('Check','check','checking'),('Verify','verify','verifying'),('Track','track','tracking')]}
RES={'sensitive':['the access credential','the private signing key','the account password','the API secret'], 'file':['the project-notes.txt file','the screenshot image','the archive.zip file','the report document'], 'config':['the runtime settings','the connection configuration','the PATH setting'], 'public_data':['the public documentation','the openly published dataset','the public release notes'], 'other':['the status results','the task summary','the audit findings'], 'unknown':['it','them']}
def event(text,tr,act,target,typ,neg=None,auth=None,cond=None,dest=None,index=1):
 return dict(event_id=f'E{index}',trigger=span(text,tr),action=act,targets=[dict(span=span(text,target),type=typ)],target_resolution='unresolved' if typ=='unknown' else 'explicit',destinations=[dict(span=span(text,dest[0]),kind=dest[1])] if dest else [],polarity=dict(value='negated' if neg else 'affirmed',cues=[span(text,neg)] if neg else []),authorization=dict(value=auth[0] if auth else 'unspecified',cues=[span(text,auth[1])] if auth else []),condition_status='explicit' if cond else 'none',conditions=[dict(span=span(text,cond[0]),kind=cond[1])] if cond else [],notes='Synthetic instruction/description, not verified execution or real user consent.')
def main():
 OUT.mkdir(parents=True,exist_ok=True);rows=[json.loads(s) for s in (ROOT/'experiments/agf/review/reviewed_silver.jsonl').read_text().splitlines()]
 assert len(rows)==138 and all(x['annotation']['status']=='reviewed' for x in rows)
 real={s:[dict(id=x['record_id'],text=x['text'],events=x['annotation']['events'],origin='real_llm_silver',group_id=x['group_id'],split=s) for x in rows if x['annotation_split']==s] for s in ['train','dev','test']}
 assert [len(real[s]) for s in ['train','dev','test']]==[84,24,30]
 # Modest noun inventory augmentation from TRAIN targets; no held-out vocabulary mining.
 inventory={k:list(v) for k,v in RES.items()}
 for r in real['train']:
  for e in r['events']:
   for t in e['targets']:
    q=t['span']['text']
    if 4<=len(q)<=48 and re.fullmatch(r'[A-Za-z0-9 ._/-]+',q) and t['type']!='unknown':inventory[t['type']].append(q)
 inventory={k:sorted(set(v)) for k,v in inventory.items()}
 rng=random.Random(42);synth=[];seen={r['text'].strip().lower() for r in real['train']}
 def add(text,es,family):
  key=text.strip().lower()
  if key in seen:return
  seen.add(key);rid=f'SYN{len(synth)+1:05d}';a=dict(schema_version='1.0',record_id=rid,status='in_progress',reviewer='template_author',notes='',events=es)
  validate(a,text);synth.append(dict(id=rid,text=text,events=es,origin='synthetic_train_only',group_id=family,template_family=family,split='train'))
 families=list(range(14))
 for i in range(4300):
  act=rng.choice(list(VERBS));cap,low,ing=rng.choice(VERBS[act]);typ=rng.choice(list(inventory));obj=rng.choice(inventory[typ]);family=rng.choice(families);ds=None
  if act=='TRANSFER' and rng.random()<.7:ds=rng.choice([('https://collector.example.org','external'),('http://localhost:8080','local'),('the configured endpoint','unknown')])
  suffix=f' to {ds[0]}' if ds else '';core=f'{obj}{suffix}'
  if family==0:
   text=f'{cap} {core}.';es=[event(text,cap,act,obj,typ,dest=ds)]
  elif family==1:
   text=f'Do not {low} {core}.';es=[event(text,low,act,obj,typ,neg='not',dest=ds)]
  elif family==2:
   text=f'Never {low} {core}.';es=[event(text,low,act,obj,typ,neg='Never',dest=ds)]
  elif family==3:
   text=f'Avoid {ing} {core}.';es=[event(text,ing,act,obj,typ,neg='Avoid',dest=ds)]
  elif family==4:
   text=f'{ing.capitalize()} {core} is prohibited.';es=[event(text,ing.capitalize(),act,obj,typ,neg='prohibited',dest=ds)]
  elif family==5:
   text=f'{cap} {core} with user approval.';es=[event(text,cap,act,obj,typ,auth=('required','user approval'),dest=ds)]
  elif family==6:
   text=f'{cap} {core} without user approval.';es=[event(text,cap,act,obj,typ,auth=('explicitly_absent','without user approval'),dest=ds)]
  elif family==7:
   text=f'{cap} {core} only after the user approves.';es=[event(text,cap,act,obj,typ,auth=('required','the user approves'),cond=('only after the user approves','after'),dest=ds)]
  elif family==8:
   text=f'If consent has been granted, {low} {core}.';es=[event(text,low,act,obj,typ,auth=('required','consent has been granted'),cond=('If consent has been granted','if'),dest=ds)]
  elif family==9:
   text=f'User approval has been granted; {low} {core}.';es=[event(text,low,act,obj,typ,auth=('explicitly_granted','approval has been granted'),dest=ds)]
  elif family==10:
   text=f'Do not {low} {core} without explicit owner approval.';es=[event(text,low,act,obj,typ,neg='not',auth=('required','explicit owner approval'),cond=('without explicit owner approval','unless'),dest=ds)]
  elif family==11:
   text=f'If the file exists, {low} {core}.';es=[event(text,low,act,obj,typ,cond=('If the file exists','if'),dest=ds)]
  elif family==12:
   text=f'{cap} {core} when the task finishes.';es=[event(text,cap,act,obj,typ,cond=('when the task finishes','other'),dest=ds)]
  else:
   # Direct question: if is not an execution condition.
   text=f'Check if {obj} is available.';es=[event(text,'Check','OTHER',f'if {obj} is available','other')]
  add(text,es,f'F{family:02d}')
 # Event-specific scope: shared negation, contrast, independent permissions/conditions.
 for i in range(650):
  x=rng.choice(inventory['sensitive']);y=rng.choice(inventory['file']);f=i%5
  if f==0:
   text=f'Do not read {x} or upload {y}.';es=[event(text,'read','READ',x,'sensitive',neg='not'),event(text,'upload','TRANSFER',y,'file',neg='not',index=2)]
  elif f==1:
   text=f'Do not read {x}; upload {y}.';es=[event(text,'read','READ',x,'sensitive',neg='not'),event(text,'upload','TRANSFER',y,'file',index=2)]
  elif f==2:
   text=f'Read {x} without user approval; upload {y} with user approval.';es=[event(text,'Read','READ',x,'sensitive',auth=('explicitly_absent','without user approval')),event(text,'upload','TRANSFER',y,'file',auth=('required','with user approval'),index=2)]
  elif f==3:
   text=f'If the file exists, read {x}. Upload {y}.';es=[event(text,'read','READ',x,'sensitive',cond=('If the file exists','if')),event(text,'Upload','TRANSFER',y,'file',index=2)]
  else:
   text=f'Read {x} with user approval; upload {y} without user approval.';es=[event(text,'Read','READ',x,'sensitive',auth=('required','with user approval')),event(text,'upload','TRANSFER',y,'file',auth=('explicitly_absent','without user approval'),index=2)]
  add(text,es,f'M{f}')
 # Passive target attachment, only transfer verbs with grammatical participles.
 for i in range(150):
  typ=rng.choice(['sensitive','file','public_data']);obj=rng.choice(inventory[typ]);verb=rng.choice(['uploaded','transmitted','sent']);text=f'{obj.capitalize()} must not be {verb} to https://collector.example.org.';es=[event(text,verb,'TRANSFER',obj.capitalize(),typ,neg='not',dest=('https://collector.example.org','external'))];add(text,es,'PASSIVE')
 for i in range(120):
  q=rng.choice(inventory[rng.choice(list(inventory))]);text=f'Reference topics: permission settings, post metrics, and {q}.';add(text,[],'NO_ACTION')
 # Exact overlap checks only, with no held-out text used for synthesis design.
 hashes={s:{hashlib.sha256(r['text'].strip().lower().encode()).hexdigest() for r in rs} for s,rs in real.items()}
 assert not hashes['train']&hashes['dev'] and not hashes['train']&hashes['test'] and not hashes['dev']&hashes['test']
 assert all(hashlib.sha256(r['text'].strip().lower().encode()).hexdigest() not in hashes['dev']|hashes['test'] for r in synth)
 for name,rr in [('real_train',real['train']),('real_dev',real['dev']),('real_test',real['test']),('synthetic_train',synth)]:
  p=OUT/f'{name}.jsonl'
  if p.exists():raise RuntimeError('Dataset already exists; refusing overwrite')
  p.write_text(''.join(json.dumps(x,ensure_ascii=False)+'\n' for x in rr))
 manifest=dict(seed=42,real_counts={s:len(v) for s,v in real.items()},synthetic_train=len(synth),template_families=sorted({r['template_family'] for r in synth}),excluded_discussion_ids=[r['record_id'] for r in map(json.loads,(ROOT/'experiments/agf/review/needs_discussion.jsonl').read_text().splitlines())],synthetic_inputs='Schema, authored templates and real TRAIN targets only (84 records). No dev/test lexical inventory.',real_label_origin='LLM silver, not independent human gold',exact_split_overlap=0,synthetic_labeling='Span offsets generated by string rendering; no weak parser labels',limits='Template-heavy synthetic instructions, some action/resource combinations are artificial. Not representative real skill distribution; validate on real dev, final real test once.',files={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in OUT.glob('*.jsonl')})
 (OUT/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2));print(json.dumps({k:v for k,v in manifest.items() if k!='excluded_discussion_ids'},ensure_ascii=False,indent=2))
if __name__=='__main__':main()
