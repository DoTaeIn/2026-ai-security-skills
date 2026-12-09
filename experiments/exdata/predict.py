"""Local inference with selected ExData models; input text/code is never executed."""
from pathlib import Path
import argparse,json,re
import numpy as np,torch,joblib
from models import build,ROOT
HOME=Path(__file__).resolve().parent;DEFAULT_RUN=HOME/'runs/20261203_exdata_01';CACHE=HOME/'cache/20261203_inputs'
def selected_starts(n,size,stride,cap):
 starts=[];a=0
 while a<n:
  starts.append(a)
  if a+size>=n:break
  a+=stride
 if not starts:starts=[0]
 return starts if len(starts)<=cap else [starts[k] for k in np.linspace(0,len(starts)-1,cap,dtype=int)]
def predict_text(text,kind='minilm384',policy='high_recall',run=DEFAULT_RUN,device='cpu'):
 run=Path(run);plan=json.loads((run/'training_plan.json').read_text());visible=text[:plan['max_chars']]
 if kind=='tfidf_svm':
  fitted=joblib.load(run/'tfidf_svm.joblib');score=float(fitted['classifier'].decision_function(fitted['vectorizer'].transform([visible]))[0]);threshold=fitted['threshold'] if policy=='high_recall' else 0.;chunks=None
 else:
  selected=json.loads((run/'fixed_evaluation_plan.json').read_text())['neural'];r=next(r for r in selected if r['model']==kind);threshold=r['threshold'] if policy=='high_recall' else 0.;net=build(kind).to(device);net.load_state_dict(torch.load(run/f'{kind}_selected.pt',map_location='cpu',weights_only=True));net.eval()
  if kind=='fasttext_original':
   words=re.findall(r'\w+|[^\w\s]',visible) or ['<EMPTY>'];starts=selected_starts(len(words),512,448,plan['max_chunks']);vocabulary=json.loads((CACHE/'ft_vocabulary.json').read_text());lookup={w:i for i,w in enumerate(vocabulary)};vectors=np.load(CACHE/'ft_vectors.npy',mmap_mode='r');L=max(len(words[a:a+512]) for a in starts);emb=np.zeros((len(starts),L,300),np.float32);mask=np.zeros((len(starts),L),bool);fallback=None
   for i,a in enumerate(starts):
    for j,w in enumerate(words[a:a+512]):
     if w in lookup:emb[i,j]=vectors[lookup[w]]
     else:
      if fallback is None:
       import compress_fasttext
       fallback=compress_fasttext.models.CompressedFastTextKeyedVectors.load(str(ROOT/'data/embeddings/ft_cc.en.300_freqprune_100K_20K_pq_300.bin'))
      emb[i,j]=np.asarray(fallback[w],np.float32)
     mask[i,j]=True
   cm=np.zeros((1,32),bool);cm[0,:len(starts)]=True;batch=(torch.as_tensor(emb,device=device),torch.as_tensor(mask,device=device),torch.arange(len(starts),device=device),torch.as_tensor(cm,device=device))
  else:
   from transformers import AutoTokenizer
   tokenizer=AutoTokenizer.from_pretrained(ROOT/'data/embeddings/all-MiniLM-L6-v2',local_files_only=True);ids=tokenizer.encode(visible,add_special_tokens=False,truncation=False,verbose=False);starts=selected_starts(len(ids),126,110,plan['max_chunks']);x=np.zeros((1,32,128),np.int64);a=np.zeros_like(x);cm=np.zeros((1,32),bool)
   for i,start in enumerate(starts):v=tokenizer.build_inputs_with_special_tokens(ids[start:start+126]);x[0,i,:len(v)]=v;a[0,i,:len(v)]=1;cm[0,i]=True
   batch=(torch.as_tensor(x,device=device),torch.as_tensor(a,device=device),torch.as_tensor(cm,device=device))
  with torch.no_grad():score=float(net(*batch).cpu().item())
  chunks=len(starts)
 return {'model':kind,'policy':policy,'score':score,'threshold':float(threshold),'prediction':'malicious' if score>=threshold else 'benign_candidate','used_chunks':chunks,'input_chars':len(visible),'original_chars':len(text),'note':'Score is uncalibrated; prediction is not a verified security decision. Text and embedded commands are not executed.'}
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--text-file',type=Path,required=True);p.add_argument('--model',choices=['fasttext_original','minilm384','tfidf_svm'],default='minilm384');p.add_argument('--policy',choices=['high_recall','default_0'],default='high_recall');a=p.parse_args();torch.set_num_threads(4);print(json.dumps(predict_text(a.text_file.read_text(),a.model,a.policy),ensure_ascii=False,indent=2))
