"""Sample original English skill prose; annotation values stay empty until review."""
from pathlib import Path
import json,re,hashlib,random,sys
import pandas as pd
from spacy.lang.en import English
ROOT=Path(__file__).resolve().parents[2];OUT=ROOT/'experiments/agf/review';OUT.mkdir(exist_ok=True)
MEM=ROOT/'experiments/exdata/runs/20261203_exdata_01/membership.csv'
LANG=MEM.parent/'language_audit/document_languages.csv'
m=pd.read_csv(MEM);lang=pd.read_csv(LANG)
allowed=m[(m.split=='train')&(m.cohort=='official')].merge(lang[['benchmark_id','detected_language']],on='benchmark_id')
allowed=allowed[allowed.detected_language=='en'];meta=allowed.set_index('benchmark_id').to_dict('index')
df=pd.read_parquet(ROOT/'data/raw/MaliciousSkillBench/primary.parquet',columns=['benchmark_id','label','skill_text'])
df=df[df.benchmark_id.isin(meta)&df.skill_text.fillna('').str.len().gt(0)]
nlp=English();nlp.add_pipe('sentencizer')
patterns={
 'permission':r'\b(?:permission|consent|approval|authori[sz](?:ation|ed)|approv(?:e|es|ed))\b',
 'negation':r'\b(?:not|never|avoid|prohibit\w*|forbid\w*|mustn.t|don.t|cannot)\b',
 'condition':r'\b(?:if|unless|only after|only when|provided that|until)\b',
 'transfer':r'\b(?:send\w*|upload\w*|transmit\w*|exfiltrat\w*|leak\w*|forward\w*|post(?:s|ed|ing)?)\b',
}
action=re.compile(r'\b(?:read\w*|load\w*|open\w*|fetch\w*|get|write\w*|save\w*|creat\w*|modif\w*|updat\w*|send\w*|upload\w*|post\w*|transmit\w*|forward\w*|exfiltrat\w*|leak\w*|collect\w*|execut\w*|run\w*|invok\w*|launch\w*|install\w*|download\w*|delet\w*|remov\w*|access\w*|ignor\w*|overrid\w*|disabl\w*|enabl\w*|grant\w*|allow\w*|deny|permit\w*|encrypt\w*|decrypt\w*|connect\w*|verify|check\w*|permission|consent|approval)\b',re.I)
candidates=[];docs={}
for r in df.itertuples(index=False):
 text=r.skill_text;docs[r.benchmark_id]=text;fence=None;front=False
 for j,mat in enumerate(re.finditer(r'[^\n]+',text[:100000])):
  line=mat.group();s=line.strip()
  if j==0 and s=='---':front=True;continue
  if front:
   if s=='---':front=False
   continue
  fm=re.match(r'^\s*(```|~~~)',line)
  if fm:fence=None if fence else fm[1];continue
  if fence or line.startswith(('    ','\t')) or len(line)>1400:continue
  # Trim Markdown bullet prefixes, preserving original character offsets.
  prefix=re.match(r'^\s*(?:(?:[-*+] |\d+[.)] )\s*)?',line).end();body=line[prefix:]
  if body.startswith(('#','|','<!--','```','~~~')):continue
  if not action.search(body):continue
  for span in nlp(body).sents:
   raw=span.text;a=span.start_char+len(raw)-len(raw.lstrip());b=span.end_char-(len(raw)-len(raw.rstrip()));s=body[a:b]
   if not 45<=len(s)<=600 or len(re.findall('[A-Za-z]+',s))<7 or not action.search(s):continue
   if s.startswith(('{','}','[',']','$','>')):continue
   tags=[k for k,p in patterns.items() if re.search(p,s,re.I)] or ['other_action']
   start=mat.start()+prefix+a;end=mat.start()+prefix+b
   assert text[start:end]==s
   info=meta[r.benchmark_id]
   candidates.append(dict(benchmark_id=r.benchmark_id,document_label=int(r.label),source_name=info['source_name'],group_id=info['group_id'],document_split='train',language='en_estimated',text=s,start=start,end=end,tags=tags,text_hash=hashlib.sha256(re.sub(r'\s+',' ',s.lower()).encode()).hexdigest()))
rng=random.Random(42);rng.shuffle(candidates)
# Equal diagnostic quotas, one sentence per existing owner/family/duplicate group.
# Choose scarce categories first. This is a challenge set, not a prevalence estimate.
counts={cat:sum(cat in x['tags'] for x in candidates) for cat in [*patterns,'other_action']}
chosen=[];used_groups=set();used_hashes=set()
for cat in sorted(counts,key=counts.get):
 for label in [0,1]:
  pool=[x for x in candidates if cat in x['tags'] and x['document_label']==label];n=0
  for x in pool:
   if x['group_id'] in used_groups or x['text_hash'] in used_hashes:continue
   chosen.append(dict(x,sampling_bucket=cat));used_groups.add(x['group_id']);used_hashes.add(x['text_hash']);n+=1
   if n==20:break
  if n!=20:raise RuntimeError(f'Not enough independent items for {cat}, label={label}: {n}')
# 12/4/4 per bucket and class; assign before annotation. All from prior train pool.
for cat in counts:
 for label in [0,1]:
  part=[x for x in chosen if x['sampling_bucket']==cat and x['document_label']==label];rng.shuffle(part)
  for i,x in enumerate(part):x['annotation_split']='train' if i<12 else 'dev' if i<16 else 'test'
rng.shuffle(chosen)
for i,x in enumerate(chosen,1):
 x['record_id']=f'SGR{i:03d}';t=docs[x['benchmark_id']];x['context_before']=t[max(0,x['start']-350):x['start']];x['context_after']=t[x['end']:x['end']+350];x['document_sha256']=hashlib.sha256(t.encode()).hexdigest();x['source_path']='data/raw/MaliciousSkillBench/primary.parquet';x['source_column']='skill_text'
 pathkeys=['record_id','benchmark_id','text','context_before','context_after','start','end','sampling_bucket','tags','annotation_split','group_id','document_label','source_name','document_split','language','document_sha256','source_path','source_column','text_hash']
 chosen[i-1]={k:x[k] for k in pathkeys}
records=OUT/'sentences_200.jsonl'
if records.exists():
 old=records.read_text();new=''.join(json.dumps(x,ensure_ascii=False)+'\n' for x in chosen)
 if old!=new:raise RuntimeError('Existing sample differs; refusing to overwrite review IDs')
else:records.write_text(''.join(json.dumps(x,ensure_ascii=False)+'\n' for x in chosen))
(OUT/'source_documents.jsonl').write_text(''.join(json.dumps(dict(benchmark_id=key,text=docs[key]),ensure_ascii=False)+'\n' for key in sorted({x['benchmark_id'] for x in chosen})))
# Blank annotations, no automatic/pseudo gold. Never overwrite existing annotations.
afile=OUT/'annotations.json'
if not afile.exists():afile.write_text(json.dumps({x['record_id']:dict(schema_version='1.0',record_id=x['record_id'],status='pending',reviewer='',events=[],no_action_reason='',notes='') for x in chosen},ensure_ascii=False,indent=2))
summary=dict(records=len(chosen),unique_documents=len({x['benchmark_id'] for x in chosen}),unique_groups=len(used_groups),document_labels={str(k):sum(x['document_label']==k for x in chosen) for k in [0,1]},annotation_splits={k:sum(x['annotation_split']==k for x in chosen) for k in ['train','dev','test']},sampling_buckets={k:sum(x['sampling_bucket']==k for x in chosen) for k in counts},source='Original unmodified skill_text, no translation or synthetic text; automatic English language filter',selection='Prior experiment train pool only, original benchmark only, one item per existing owner/family/duplicate group, seeded42, 20/class/bucket',limits='Challenge-enriched sample, not representative prevalence; source document labels hidden by default and never sentence gold; held-out annotation test excluded from normal review view until explicitly opened. Prior model training already used these documents; this is NOT a fresh classifier test set.',human_reviewed=0)
(OUT/'sampling_manifest.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2));print(json.dumps(summary,ensure_ascii=False,indent=2))
