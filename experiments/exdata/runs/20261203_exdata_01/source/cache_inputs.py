"""Shared ExData IDs and frozen token lookups for both encoders; never execute text."""
from pathlib import Path
import sys,json,re,time,hashlib
import numpy as np,pandas as pd,compress_fasttext
from transformers import AutoTokenizer
from threadpoolctl import threadpool_limits
ROOT=Path(__file__).resolve().parents[2];HOME=Path(__file__).resolve().parent;RUN=HOME/'runs/20261203_exdata_01';CACHE=HOME/'cache/20261203_inputs';CACHE.mkdir(parents=True,exist_ok=True);threadpool_limits(4);START=time.time()
def status(**kw):
 x=dict(seconds=round(time.time()-START,2),**kw);(CACHE/'status.json').write_text(json.dumps(x)+'\n');print(json.dumps(x),flush=True)
def chunks(tok,size,stride):
 starts=[];a=0
 while a<len(tok):
  starts.append(a)
  if a+size>=len(tok):break
  a+=stride
 if not starts:starts=[0]
 selected=starts if len(starts)<=16 else [starts[k] for k in np.linspace(0,len(starts)-1,16,dtype=int)];covered=0;end=0
 for a in selected:b=min(a+size,len(tok));covered+=max(0,b-max(a,end));end=max(end,b)
 return selected,len(starts),covered/max(1,len(tok))
if (CACHE/'complete.json').exists():raise SystemExit('Cache exists; not silently rebuilding.')
try:
 d=pd.read_parquet(RUN/'prepared.parquet');d=d.loc[d.split.ne('excluded')].reset_index(drop=True);ids=d.benchmark_id.to_numpy(str);np.save(CACHE/'ids.npy',ids);d.drop(columns=['text','source_pointer']).to_parquet(CACHE/'metadata.parquet',index=False)
 ft_tokens=[];ft_starts=[];ml_tokens=[];ml_starts=[];vocab=set();coverage=[];tok=AutoTokenizer.from_pretrained(ROOT/'data/embeddings/all-MiniLM-L6-v2',local_files_only=True)
 for i,r in enumerate(d.itertuples()):
  text=r.text[:100000];w=re.findall(r'\w+|[^\w\s]',text) or ['<EMPTY>'];ft_tokens.append(w);vocab.update(w);fs,fc,ff=chunks(w,512,448);ft_starts.append(fs)
  mt=tok.encode(text,add_special_tokens=False,truncation=False,verbose=False);ms,mc,mf=chunks(mt,126,110);ml_tokens.append(mt);ml_starts.append(ms)
  coverage.append(dict(benchmark_id=r.benchmark_id,split=r.split,original_characters=len(r.text),model_input_characters=len(text),char_input_fraction=len(text)/len(r.text),ft_total_tokens=len(w),ft_all_chunks=fc,ft_used_chunks=len(fs),ft_token_coverage=ff,minilm_total_tokens=len(mt),minilm_all_chunks=mc,minilm_used_chunks=len(ms),minilm_token_coverage=mf))
  if (i+1)%1000==0:status(state='tokenizing_both',processed=i+1,total=len(d))
 pd.DataFrame(coverage).to_csv(CACHE/'coverage.csv',index=False)
 original=ROOT/'experiments/security_behavior/cache/fasttext_original_v1';old_vocab=json.loads((original/'vocabulary.json').read_text());old_table=np.load(original/'word_vectors.npy',mmap_mode='r');extra=sorted(vocab-set(old_vocab));vocabulary=old_vocab+extra;lookup={w:i for i,w in enumerate(vocabulary)};(CACHE/'ft_vocabulary.json').write_text(json.dumps(vocabulary,ensure_ascii=False)+'\n')
 table=np.lib.format.open_memmap(CACHE/'ft_vectors.npy',mode='w+',dtype=np.float32,shape=(len(vocabulary),300));table[:len(old_vocab)]=old_table
 if extra:
  ft=compress_fasttext.models.CompressedFastTextKeyedVectors.load(str(ROOT/'data/embeddings/ft_cc.en.300_freqprune_100K_20K_pq_300.bin'))
  for j,w in enumerate(extra):
   table[len(old_vocab)+j]=np.asarray(ft[w],np.float32)
   if j%10000==0:status(state='extending_fixed_fasttext_lookup',done=j,total=len(extra),vocabulary=len(vocabulary))
  del ft
 table.flush();del table,old_table
 for kind,rows,starts,size in [('ft',ft_tokens,ft_starts,512),('minilm',ml_tokens,ml_starts,128)]:
  count=sum(map(len,starts));array=np.lib.format.open_memmap(CACHE/f'{kind}_chunk_ids.npy',mode='w+',dtype=np.int32,shape=(count,size));array[:]=0;lens=np.zeros(count,np.int16);refs=np.full((len(d),32),-1,np.int32);k=0
  for doc,(tokens,ss) in enumerate(zip(rows,starts)):
   for slot,a in enumerate(ss):
    values=[lookup[w] for w in tokens[a:a+512]] if kind=='ft' else tok.build_inputs_with_special_tokens(tokens[a:a+126]);array[k,:len(values)]=values;lens[k]=len(values);refs[doc,slot]=k;k+=1
   if (doc+1)%5000==0:status(state='writing_token_cache',kind=kind,processed=doc+1,total=len(d))
  array.flush();del array;np.save(CACHE/f'{kind}_chunk_lengths.npy',lens);np.save(CACHE/f'{kind}_document_chunks.npy',refs)
 meta={'rows':len(d),'ids_sha256':hashlib.sha256('|'.join(ids).encode()).hexdigest(),'prepared_sha256':hashlib.sha256((RUN/'prepared.parquet').read_bytes()).hexdigest(),'ft_vocabulary':len(vocabulary),'new_fixed_ft_words':len(extra),'max_chunks':16,'slots':32,'max_chars':100000,'ft_window':512,'ft_stride':448,'minilm_window':128,'minilm_stride':110,'lookup_policy':'Full input text supplies ID lookup into fixed externally pretrained fastText vectors; no learned token ID parameters or fitted vocabulary/IDF statistics. Includes heldout text for deterministic frozen lookup only.','float_dtype':'float32','source_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
 (CACHE/'complete.json').write_text(json.dumps(meta,indent=2)+'\n');status(state='complete',rows=len(d),ft_vocabulary=len(vocabulary))
except BaseException as e:status(state='failed',error=repr(e));raise
