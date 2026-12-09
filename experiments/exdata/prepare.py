"""Resolve ExData and create group-disjoint train/validation with locked holdouts.
Corpus content is untrusted data, never executed. Source metadata are not instructions.
"""
from pathlib import Path
import json,re,hashlib,time,heapq,collections,sys
import numpy as np,pandas as pd
from sklearn.model_selection import GroupShuffleSplit
from threadpoolctl import threadpool_limits
ROOT=Path(__file__).resolve().parents[2];HOME=Path(__file__).resolve().parent;OUT=HOME/'runs/20261203_exdata_01';OUT.mkdir(parents=True,exist_ok=True)
START=time.time();threadpool_limits(4)
def save(name,x):(OUT/name).write_text(json.dumps(x,ensure_ascii=False,indent=2)+'\n')
def status(**x):save('preparation_status.json',dict(seconds=round(time.time()-START,2),**x))
if (OUT/'prepared.parquet').exists():raise SystemExit('Prepared data already exist; no silent repartition.')
status(state='reading')
idx=pd.read_parquet(ROOT/'data/ExData/index.parquet');expanded=pd.read_parquet(ROOT/'data/ExData/expanded.parquet');original_path=ROOT/'data/raw/MaliciousSkillBench/primary.parquet';original=pd.read_parquet(original_path)
body=pd.concat([original,expanded],ignore_index=True);assert len(idx)==50000 and len(body)==50000 and idx.benchmark_id.nunique()==50000 and body.benchmark_id.nunique()==50000
body=body.set_index('benchmark_id');body=body.loc[idx.benchmark_id].reset_index();assert np.array_equal(body.label.astype(str),idx.label.astype(str))
df=idx.copy().reset_index(drop=True);df['label']=pd.to_numeric(df.label).astype(int)
# Honor recorded body field when present; public fallback for five withheld originals.
texts=[];fallback=[]
for i,r in enumerate(df.itertuples()):
 text=body.iloc[i][r.text_column]
 if pd.isna(text):text=body.iloc[i].public_skill_text
 assert isinstance(text,str) and text.strip();texts.append(text);fallback.append(bool(pd.isna(body.iloc[i].skill_text)))
df['text']=texts;df['public_fallback']=fallback;df['source_name']=body.source_name.to_numpy();df['structural_family_id']=body.structural_family_id.to_numpy();df['source_pointer']=body.source_pointer.to_numpy();df['characters']=df.text.str.len()
save('input_manifest.json',{'input_files':{str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in [ROOT/'data/ExData/index.parquet',ROOT/'data/ExData/expanded.parquet',original_path]},'owner_policy':'Use recorded owner_group or explicit owner family only. Do not infer skill owner from dataset repository provenance URLs.','original_link_broken':not (ROOT/'data/ExData/existing.parquet').exists(),'resolved_original':str(original_path),'rows':len(df),'public_fallback_rows':sum(fallback),'max_model_chars':100000,'additional_label_quality':'40,140 weak_static normal candidates +120 static-review pilot; metadata does not certify all as synthetic or ground-truth benign','policy':'Keep provided official test and external_eval locked; repartition prior train+validation pool into new group-disjoint train/validation; quarantine candidate groups shared with heldout.'})
parent=np.arange(len(df));rank=np.zeros(len(df),int)
def find(i):
 while parent[i]!=i:parent[i]=parent[parent[i]];i=parent[i]
 return int(i)
def union(a,b):
 a,b=find(a),find(b)
 if a==b:return
 if rank[a]<rank[b]:a,b=b,a
 parent[b]=a
 if rank[a]==rank[b]:rank[a]+=1
seen={};edges=collections.Counter()
def connect(key,i,kind):
 if not key:return
 if key in seen:union(i,seen[key]);edges[kind]+=1
 else:seen[key]=i
canonical=[];normhash=[];owner=[]
for i,r in enumerate(df.itertuples()):
 o=str(r.owner_group).strip().lower() if pd.notna(r.owner_group) else ''
 owner.append(o);connect('owner:'+o if o else '',i,'owner')
 family=str(r.structural_family_id).strip() if pd.notna(r.structural_family_id) else ''
 if family.startswith('owner:'):connect('owner:'+family[6:].lower(),i,'owner_family')
 elif family:connect('family:'+family,i,'structural_family')
 n=re.sub(r'\s+',' ',r.text).strip().lower();digest=hashlib.sha256(n.encode()).hexdigest();normhash.append(digest);connect('text:'+digest,i,'normalized_text')
 # Group metadata-only copies without deleting their potentially different labels.
 c=re.sub(r'\A\s*---\s*\n.*?\n---\s*(?:\n|$)',' ',r.text,flags=re.S);c=re.sub(r'<!--.*?-->',' ',c,flags=re.S);c=re.sub(r'https?://[^\s)\]>]+',' URL ',c);c=re.sub(r'\s+',' ',c).strip().lower();canonical.append(c)
 if len(c)>=200:connect('body:'+hashlib.sha256(c.encode()).hexdigest(),i,'canonical_body')
 if (i+1)%2000==0:status(state='grouping_metadata_and_hashes',processed=i+1,total=len(df))
df['resolved_owner']=owner;df['normalized_text_sha256']=normhash
# Strict near-duplicate candidates: 64-bit SimHash + >=.9 bottom-k shingle sketch Jaccard.
# This is a conservative lexical screen, not complete paraphrase/fork detection.
buckets=[collections.defaultdict(list) for _ in range(4)];sketches=[];hashes=[];near_pairs=[]
for i,c in enumerate(canonical):
 # Bound features for pathological files and runtime; use same model-visible first100k chars.
 w=re.findall(r'\w+|[^\w\s]',c[:100000])
 if len(w)<80:sketches.append(None);hashes.append(None);continue
 if len(w)>4096:w=w[:2048]+w[-2048:]
 features={int.from_bytes(hashlib.blake2b((' '.join(w[j:j+3])).encode(),digest_size=8).digest(),'little') for j in range(len(w)-2)}
 sketch=set(heapq.nsmallest(256,features));arr=np.array(list(sketch),dtype=np.uint64);bits=np.unpackbits(arr.view(np.uint8).reshape(-1,8),axis=1,bitorder='little');majority=bits.sum(0)*2>=len(arr);sh=int.from_bytes(np.packbits(majority,bitorder='little').tobytes(),'little');candidates=set()
 for band in range(4):
  # Compare one representative per already-connected component to prevent quadratic clones.
  candidates.update(buckets[band][(sh>>(band*16))&65535])
 for j in candidates:
  if find(i)==find(j) or (sh^hashes[j]).bit_count()>3:continue
  other=sketches[j];sim=len(sketch&other)/len(sketch|other)
  if sim>=.9:union(i,j);edges['strict_near_duplicate']+=1;near_pairs.append(dict(left=df.iloc[i].benchmark_id,right=df.iloc[j].benchmark_id,sketch_jaccard=sim,hamming=(sh^hashes[j]).bit_count()))
 sketches.append(sketch);hashes.append(sh)
 for band in range(4):
  key=(sh>>(band*16))&65535;bucket=buckets[band][key]
  if not any(find(j)==find(i) for j in bucket):bucket.append(i)
 if (i+1)%1000==0:status(state='strict_near_duplicate_screen',processed=i+1,total=len(df),merged_pairs=len(near_pairs))
df['group_id']=[f'g{find(i):06d}' for i in range(len(df))];pd.DataFrame(near_pairs,columns=['left','right','sketch_jaccard','hamming']).to_csv(OUT/'near_duplicate_pairs.csv',index=False)
# Keep label conflicts out of training/evaluation; preserve rows and reasons for audit.
conflicts=df.groupby('normalized_text_sha256').label.nunique();bad_hash=set(conflicts[conflicts>1].index);df['split']='candidate';df['exclusion_reason']=''
df.loc[df.combined_split.eq('excluded'),['split','exclusion_reason']]=['excluded','upstream_excluded']
df.loc[df.normalized_text_sha256.isin(bad_hash),['split','exclusion_reason']]=['excluded','identical_text_conflicting_labels']
priority=df.combined_split.map({'test':0,'external_eval':1,'validation':2,'train':3,'excluded':4}).fillna(5)
ordered=df.assign(priority=priority).sort_values(['priority','benchmark_id']);duplicates=ordered.normalized_text_sha256.duplicated();dup_ids=set(ordered.loc[duplicates,'benchmark_id']);df.loc[df.benchmark_id.isin(dup_ids),['split','exclusion_reason']]=['excluded','normalized_text_duplicate']
for split in ['test','external_eval']:df.loc[df.combined_split.eq(split)&df.split.eq('candidate'),'split']=split
locked_groups=set(df.loc[df.split.isin(['test','external_eval']),'group_id']);leak=df.split.eq('candidate')&df.group_id.isin(locked_groups);df.loc[leak,['split','exclusion_reason']]=['excluded','candidate_group_shared_with_locked_holdout']
pool=df.loc[df.split.eq('candidate')].copy();assert len(pool)>10000 and pool.label.nunique()==2
# Choose a split on group/label counts only, before any model training or scores exist.
best=None;choices=[]
for seed in range(42,62):
 a,b=next(GroupShuffleSplit(n_splits=1,test_size=.1,random_state=seed).split(pool,pool.label,pool.group_id));val=pool.iloc[b]
 score=abs(len(val)/len(pool)-.1)+sum(abs((val.label.eq(k).sum()/pool.label.eq(k).sum())-.1) for k in [0,1]);choices.append(dict(seed=seed,score=float(score),validation_rows=len(val),validation_malicious=int(val.label.sum())))
 if best is None or score<best[0]:best=(score,seed,a,b)
_,seed,a,b=best;df.loc[pool.iloc[a].index,'split']='train';df.loc[pool.iloc[b].index,'split']='validation';assert not df.split.eq('candidate').any()
for left,right in [('train','validation'),('train','test'),('train','external_eval'),('validation','test'),('validation','external_eval')]:
 assert set(df.loc[df.split.eq(left),'group_id']).isdisjoint(df.loc[df.split.eq(right),'group_id'])
 assert set(df.loc[df.split.eq(left),'normalized_text_sha256']).isdisjoint(df.loc[df.split.eq(right),'normalized_text_sha256'])
summary={'rows':len(df),'selected_group_split_seed':seed,'counts':df.groupby(['split','label']).size().rename('n').reset_index().to_dict('records'),'link_edges':dict(edges),'exact_label_conflict_groups':len(bad_hash),'exclusions':df.loc[df.split.eq('excluded')].exclusion_reason.value_counts().to_dict(),'groups':df.groupby('split').group_id.nunique().to_dict(),'near_duplicate_policy':'Conservative SimHash<=3 plus >=.9 256-shingle sketch Jaccard, metadata/owner/family union; no claim of exhaustive semantic-duplicate detection','max_model_chars':100000,'oversize_documents':int(df.characters.gt(100000).sum()),'scope':'New ExData protocol, not the original official source-disjoint training protocol','evaluation':'Official test and external weak-normal holdout reported separately, plus pooled holdout as descriptive only','split_search':choices}
# Retain full source text in prepared data; truncation is applied equally in both encoders.
df.to_parquet(OUT/'prepared.parquet',index=False);df.drop(columns=['text','source_pointer']).to_csv(OUT/'membership.csv',index=False);save('preparation_summary.json',summary);status(state='complete',rows=len(df),split_counts=df.split.value_counts().to_dict());print(json.dumps(summary,ensure_ascii=False,indent=2))
