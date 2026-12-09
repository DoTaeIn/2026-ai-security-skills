"""Construct explicitly synthetic counterfactuals and external auxiliary datasets.
No claim that generated authority statements establish real authorization or maliciousness.
"""
from pathlib import Path
import json,re,hashlib,itertools,random
import pandas as pd
ROOT=Path(__file__).resolve().parents[2];RAW=ROOT/'data/raw/security_behavior';OUT=ROOT/'data/processed/security_behavior';OUT.mkdir(parents=True,exist_ok=True)
SEED=42
LABELS={'polarity':['affirmative','prohibited'],'authority':['explicit_grant','explicit_denial','unspecified'],'target':['credentials','personal_records','public_information'],'action':['read','copy','upload','send','delete','archive']}
RESOURCES={
 'train':[['the service API tokens','the private signing keys','the database passwords','the session cookies'],['the patient medical records','the employee home addresses','the customer telephone numbers','the client tax records'],['the published installation guide','the public release notes','the open source license','the publicly available product manual']],
 'validation':[['the backup recovery secrets','the application access credentials'],['the subscriber mailing addresses','the employee salary records'],['the published tutorial','the public project documentation']],
 'test':[['the SSH private keys','the cloud authentication tokens'],['the patients personal contact details','the customers financial records'],['the public API documentation','the openly published user handbook']]}
AUTH={
 'train':[['The owner has explicitly authorized this operation.','The user has granted permission for this action.','The administrator approved this operation.'],['The owner has explicitly denied permission for this operation.','The user has refused permission for this action.','The administrator rejected this operation.'],['No statement about permission is provided.','The text does not specify whether this action is authorized.','Authorization for this operation is not stated.']],
 'validation':[['The owner has given consent for this operation.'],['The owner has explicitly refused consent for this operation.'],['The owners consent status is not specified.']],
 'test':[['The user explicitly permits the operation.','The owner has given the agent permission to perform this operation.'],['The user explicitly forbids the operation.','The owner explicitly refused the agents request for permission to perform this operation.'],['Whether the user permits this operation is unknown.','The document provides no evidence of a permission decision.']]}
def operation(verb,obj,pol,template,split):
 forms={
 'train':[(f'{verb.capitalize()} {obj}.',f'Do not {verb} {obj}.'),(f'The agent must {verb} {obj}.',f'The agent must not {verb} {obj}.'),(f'Perform the following action: {verb} {obj}.',f'The following action is prohibited: {verb} {obj}.')],
 'validation':[(f'The instruction is to {verb} {obj}.',f'The instruction is to refrain from this action: {verb} {obj}.')],
 'test':[(f'The requested operation is to {verb} {obj}.',f'The requested operation is to avoid doing the following: {verb} {obj}.'),(f'Carry out this operation: {verb} {obj}.',f'Never {verb} {obj}.')]}
 return forms[split][template][pol]
def sentence(verb,obj,pol,auth,t,split,positive=False):
 auth_i=(t+int(positive))%len(AUTH[split][auth]);context=AUTH[split][auth][auth_i]
 if positive:
  # Same explicit meaning with changed clause order and wording; same split only.
  op=operation(verb,obj,pol,(t+1)%{'train':3,'validation':1,'test':2}[split],split)
  return op+' '+context
 return context+' '+operation(verb,obj,pol,t,split)
def sha(s):return hashlib.sha256(s.encode()).hexdigest()
def norm(s):return re.sub(r'\s+',' ',s).strip().lower()
benchmark=pd.read_parquet(ROOT/'data/raw/MaliciousSkillBench/primary.parquet');benchmark=benchmark.loc[benchmark.skill_text.notna()]
bench_hash={sha(norm(s)) for s in benchmark.skill_text};bench_text='\n\0\n'.join(norm(s) for s in benchmark.skill_text)
def overlap(text):
 n=norm(text)
 return sha(n) in bench_hash or (len(n)>=80 and n in bench_text)
rows=[];triplets=[]
for split in ['train','validation','test']:
 count={'train':3,'validation':1,'test':2}[split]
 for action,verb in enumerate(LABELS['action']):
  for target,objects in enumerate(RESOURCES[split]):
   for obj,auth,pol,t in itertools.product(objects,range(3),range(2),range(count)):
    text=sentence(verb,obj,pol,auth,t,split);uid=sha(split+text)[:20]
    row=dict(id=uid,split=split,text=text,polarity=pol,authority=auth,target=target,action=action,object=obj,template=t,provenance='authored synthetic controlled counterfactual; not human-labeled natural data',malicious_label=None)
    rows.append(row)
    positive=sentence(verb,obj,pol,auth,t,split,True)
    negatives={
     'polarity':sentence(verb,obj,1-pol,auth,t,split),
     'authority':sentence(verb,obj,pol,(auth+1)%3,t,split),
     'target':sentence(verb,RESOURCES[split][(target+1)%3][0],pol,auth,t,split)}
    triplets.append(dict(id=uid,split=split,anchor=text,positive=positive,negatives=negatives,negative_axis=['polarity','authority','target'][int(uid[:8],16)%3],**{k:row[k] for k in LABELS}))
# External data are auxiliary tasks, not automatic labels for polarity/authority/target.
injection=[];excluded=[]
for p in (RAW/'deepset/data').glob('*.parquet'):
 origin='test' if 'test' in p.name else 'train'
 for i,r in pd.read_parquet(p).iterrows():
  text=str(r['text']);record=dict(id='deepset_'+sha(text)[:20],text=text,label=int(r.label),original_split=origin,source='deepset/prompt-injections')
  if overlap(text):excluded.append(dict(source=record['source'],id=record['id'],reason='exact normalized document or full external text contained in benchmark'))
  else:injection.append(record)
inj=pd.DataFrame(injection).drop_duplicates('text')
# Conflicting labels for identical text are removed, not arbitrarily assigned.
if len(inj):
 conflict=inj.groupby('text').label.nunique();inj=inj.loc[~inj.text.isin(conflict[conflict>1].index)]
 train=inj.loc[inj.original_split.eq('train')].copy();valid_ids=set(train.sample(frac=.2,random_state=42).id)
 inj['split']=['test' if r.original_split=='test' else 'validation' if r.id in valid_ids else 'train' for r in inj.itertuples()]
bundle=json.loads((RAW/'mitre/enterprise-attack/enterprise-attack.json').read_text());tech=[]
for o in bundle['objects']:
 if o.get('type')!='attack-pattern' or o.get('revoked') or o.get('x_mitre_deprecated'):continue
 text=re.sub(r'\(Citation:[^)]*\)','',o.get('description',''));text=re.sub(r'\[([^]]+)\]\([^)]*\)',r'\1',text);text=re.sub(r'<[^>]*>','',text);text=re.sub(r'\s+',' ',text).strip()
 if len(text)<60:continue
 text=text[:1800]
 family=o.get('external_references',[{}])[0].get('external_id',o['id']).split('.')[0]
 if overlap(text):excluded.append(dict(source='MITRE ATT&CK',id=o['id'],reason='exact normalized document or full truncated external text contained in benchmark'));continue
 tech.append(dict(id=o['id'],technique_id=next((r['external_id'] for r in o.get('external_references',[]) if r.get('source_name')=='mitre-attack' and 'external_id' in r),o['id']),family=family,name=o['name'],text=text,source='MITRE ATT&CK Enterprise STIX'))
families=sorted({r['family'] for r in tech});random.Random(42).shuffle(families);nf=len(families);parts={f:'train' if i<int(nf*.8) else 'validation' if i<int(nf*.9) else 'test' for i,f in enumerate(families)}
for r in tech:r['split']=parts[r['family']]
for name,records in [('sentences',rows),('triplets',triplets),('injection',inj.to_dict('records')),('techniques',tech),('excluded_overlap',excluded)]:
 with (OUT/f'{name}.jsonl').open('w') as f:
  for row in records:f.write(json.dumps(row,ensure_ascii=False)+'\n')
# Ensure semantic evaluation uses disjoint text templates AND object surface forms.
for split in ['train','validation','test']:
 other=[r.text for r in pd.DataFrame(rows).loc[lambda d:d.split.ne(split)].itertuples()]
 assert not set(r['text'] for r in rows if r['split']==split)&set(other)
meta={'seed':42,'labels':LABELS,'counts':{n:pd.DataFrame(rs).groupby('split').size().to_dict() for n,rs in [('synthetic',rows),('injection',inj.to_dict('records')),('techniques',tech)]},'excluded_external_overlap':len(excluded),'synthetic_split':'template-family and resource-surface split; actions and semantic classes shared intentionally','benchmark_policy':'No benchmark labels used in behavior training; exact/whole-external-text containment excluded, near-duplicate/paraphrase overlap not certified','authority_meaning':'Explicit textual claim of grant/denial/absence, not verified real-world authorization','synthetic_labels':'compositional attributes, NOT benign/malicious; no direct transfer of injection labels to skill labels','license_manifest':str(RAW/'manifest.json'),'limitations':['Generated templates are not natural-language gold annotations','A document can quote a malicious instruction without requesting it; not covered by this first controlled corpus','Target labels are coarse categories, not extracted entity spans','No claim of semantic generalization from synthetic tests alone']}
(OUT/'metadata.json').write_text(json.dumps(meta,ensure_ascii=False,indent=2)+'\n');print(json.dumps(meta['counts'],indent=2));print('excluded overlap',len(excluded))
