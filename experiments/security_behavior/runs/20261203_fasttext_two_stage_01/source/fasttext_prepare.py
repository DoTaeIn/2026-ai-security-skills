"""Cache original regex tokens and fixed pretrained fastText lookups, not fitted embeddings."""
from pathlib import Path
import json,re,hashlib,time
from collections import Counter
import numpy as np,pandas as pd,compress_fasttext
ROOT=Path(__file__).resolve().parents[2];HOME=Path(__file__).resolve().parent
RAW=ROOT/'data/raw/MaliciousSkillBench';BEHAVIOR=ROOT/'data/processed/security_behavior';CACHE=HOME/'cache/fasttext_original_v1'
def read(name):return [json.loads(line) for line in (BEHAVIOR/f'{name}.jsonl').read_text().splitlines()]
def words(text):return re.findall(r'\w+|[^\w\s]',text) or ['<EMPTY>']
def prepare(update):
 CACHE.mkdir(exist_ok=True);ftpath=ROOT/'data/embeddings/ft_cc.en.300_freqprune_100K_20K_pq_300.bin'
 key=hashlib.sha256((hashlib.sha256(ftpath.read_bytes()).hexdigest()+hashlib.sha256((RAW/'primary.parquet').read_bytes()).hexdigest()+''.join(hashlib.sha256((BEHAVIOR/f'{n}.jsonl').read_bytes()).hexdigest() for n in ['triplets','injection','techniques'])+'regex512stride448cap32_case_sensitive_v1').encode()).hexdigest()
 if (CACHE/'complete.json').exists() and json.loads((CACHE/'complete.json').read_text())['key']==key:return CACHE
 df=pd.read_parquet(RAW/'primary.parquet');df=df.loc[df.text_available & df.skill_text.notna()].reset_index(drop=True)
 triples=read('triplets');injection=read('injection');techniques=read('techniques');aux=set()
 for r in triples:aux.update([r['anchor'],r['positive'],*r['negatives'].values()])
 for r in injection:aux.add(r['text'])
 for r in techniques:aux.update([r['name'],r['text']])
 document_tokens=[];vocab={'<EMPTY>'};total_chunks=0;coverage=[];starts_by_doc=[]
 for i,r in enumerate(df.itertuples()):
  w=words(r.skill_text);vocab.update(w);document_tokens.append(w);starts=[];p=0
  while p<len(w):
   starts.append(p)
   if p+512>=len(w):break
   p+=448
  selected=starts if len(starts)<=32 else [starts[k] for k in np.linspace(0,len(starts)-1,32,dtype=int)];starts_by_doc.append(selected);total_chunks+=len(selected);covered=0;last=0
  for p in selected:end=min(p+512,len(w));covered+=max(0,end-max(p,last));last=max(last,end)
  coverage.append(dict(benchmark_id=r.benchmark_id,total_tokens=len(w),all_chunks=len(starts),used_chunks=len(selected),token_coverage=covered/len(w)))
  if (i+1)%1000==0:update(state='fasttext_tokenizing',documents=i+1,total_documents=len(df))
 aux_tokens={text:words(text)[:512] for text in sorted(aux)}
 for w in aux_tokens.values():vocab.update(w)
 tokens=['<PAD>']+sorted(vocab);lookup={w:i for i,w in enumerate(tokens)}
 (CACHE/'vocabulary.json').write_text(json.dumps(tokens,ensure_ascii=False)+'\n');table=np.lib.format.open_memmap(CACHE/'word_vectors.npy',mode='w+',dtype=np.float32,shape=(len(tokens),300));table[0]=0
 ft=compress_fasttext.models.CompressedFastTextKeyedVectors.load(str(ftpath))
 for i,w in enumerate(tokens[1:],1):
  table[i]=np.asarray(ft[w],np.float32)
  if i%5000==0:update(state='fasttext_fixed_lookup',vocabulary_done=i,vocabulary_total=len(tokens))
 table.flush();del table,ft
 chunks=np.lib.format.open_memmap(CACHE/'chunk_ids.npy',mode='w+',dtype=np.int32,shape=(total_chunks,512));chunks[:]=0;lengths=np.zeros(total_chunks,np.int16);doc_chunks=np.full((len(df),32),-1,np.int32);k=0
 for doc,(w,starts) in enumerate(zip(document_tokens,starts_by_doc)):
  for slot,p in enumerate(starts):
   wi=w[p:p+512];chunks[k,:len(wi)]=[lookup[t] for t in wi];lengths[k]=len(wi);doc_chunks[doc,slot]=k;k+=1
 chunks.flush();np.save(CACHE/'chunk_lengths.npy',lengths);np.save(CACHE/'document_chunks.npy',doc_chunks);np.save(CACHE/'document_ids.npy',df.benchmark_id.to_numpy(str));pd.DataFrame(coverage).to_csv(CACHE/'coverage.csv',index=False)
 (CACHE/'aux_tokens.json').write_text(json.dumps({text:[lookup[t] for t in w] for text,w in aux_tokens.items()},ensure_ascii=False)+'\n')
 meta={'key':key,'documents':len(df),'chunks':total_chunks,'vocabulary':len(tokens),'dimension':300,'fasttext_frozen':True,'fasttext_sha256':hashlib.sha256(ftpath.read_bytes()).hexdigest(),'case_sensitive':True,'lookup_policy':'All source texts only supply token IDs for fixed externally pretrained vectors; no trainable token embeddings, vocabulary frequency filtering or ID-dependent learned parameters. Includes evaluation text for deterministic frozen lookup only.','transformer':'Original custom 2-layer128D Transformer, random initialization, no pretrained Transformer.','chunk_tokens':512,'stride':448,'max_chunks':32}
 (CACHE/'complete.json').write_text(json.dumps(meta,ensure_ascii=False,indent=2)+'\n');return CACHE
