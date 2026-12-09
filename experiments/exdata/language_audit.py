"""Descriptive language audit on ExData; no retraining, no causal language claim."""
from pathlib import Path
import json,re,time
import numpy as np,pandas as pd,regex
from langid.langid import LanguageIdentifier,model
from threadpoolctl import threadpool_limits
ROOT=Path(__file__).resolve().parents[2];H=Path(__file__).resolve().parent;R=H/'runs/20261203_exdata_01';OUT=R/'language_audit';OUT.mkdir(exist_ok=True);START=time.time();threadpool_limits(1);identifier=LanguageIdentifier.from_modelstring(model,norm_probs=True)
def status(**kw):
 p=OUT/'status.json';q=p.with_suffix('.tmp');q.write_text(json.dumps(dict(seconds=round(time.time()-START,2),**kw))+'\n');q.replace(p)
def clean(text):
 text=re.sub(r'\A\s*---\s*\n.*?\n---\s*(?:\n|$)',' ',text,flags=re.S);text=re.sub(r'```.*?(?:```|\Z)|~~~.*?(?:~~~|\Z)',' ',text,flags=re.S);text=re.sub(r'<!--.*?-->',' ',text,flags=re.S);text=re.sub(r'`[^`]*`',' ',text);text=re.sub(r'\[([^]]+)\]\([^)]*\)',r'\1',text);text=re.sub(r'https?://\S+',' ',text);text=re.sub(r'<[^>]+>',' ',text);return re.sub(r'\s+',' ',text).strip()
def sample(text):
 if len(text)<=4000:return text
 middle=len(text)//2;return text[:2000]+' '+text[middle-500:middle+500]+' '+text[-1000:]
status(state='detecting');d=pd.read_parquet(R/'prepared.parquet');rows=[]
# Saved prior document IDs use the same official texts/method for <=100k-char records.
prior_path=ROOT/'experiments/security_behavior/runs/20261203_joint_01/language_audit/document_languages.csv';prior=pd.read_csv(prior_path).set_index('benchmark_id') if prior_path.exists() else pd.DataFrame();reused=0
for i,r in enumerate(d.itertuples()):
 if r.benchmark_id in prior.index and len(r.text)<=100000:
  old=prior.loc[r.benchmark_id];lang=old.detected_language;confidence=None if pd.isna(old.language_probability) else float(old.language_probability);letters=int(old.prose_letters);chars=int(old.prose_characters);han=float(old.han_letter_fraction);hangul=float(old.hangul_letter_fraction);reused+=1
 else:
  prose=clean(r.text[:100000]);chars=len(prose);letters=len(regex.findall(r'\p{L}',prose));han=len(regex.findall(r'\p{Script=Han}',prose))/max(1,letters);hangul=len(regex.findall(r'\p{Script=Hangul}',prose))/max(1,letters)
  if letters<80:lang='undetermined';confidence=None
  else:lang,confidence=identifier.classify(sample(prose));confidence=float(confidence)
 rows.append(dict(benchmark_id=r.benchmark_id,label=int(r.label),split=r.split,cohort=r.cohort,source_name=r.source_name,group_id=r.group_id,detected_language=lang,language_probability=confidence,language_bucket='en_estimated' if lang=='en' else 'undetermined' if lang=='undetermined' else 'other_estimated',prose_characters=chars,prose_letters=letters,han_letter_fraction=han,hangul_letter_fraction=hangul))
 if (i+1)%1000==0:status(state='detecting',processed=i+1,total=len(d),reused_official_estimates=reused)
languages=pd.DataFrame(rows);languages.to_csv(OUT/'document_languages.csv',index=False);languages.groupby(['split','label','language_bucket']).size().rename('documents').to_csv(OUT/'split_language_counts.csv');languages.groupby(['split','label','detected_language']).size().rename('documents').to_csv(OUT/'split_detected_language_counts.csv')
lookup=languages.set_index('benchmark_id');records=[]
for model_name in ['fasttext_original','minilm384','tfidf_svm']:
 for split in ['test','external_eval']:
  z=np.load(R/f'{model_name}_{split}_high_recall.npz');q=lookup.loc[z['ids']].copy();assert np.array_equal(q.label,z['y']);q['prediction']=z['scores']>=float(z['threshold']);q['model']=model_name;records.append(q.reset_index())
pred=pd.concat(records,ignore_index=True);pred.to_csv(OUT/'evaluation_document_predictions.csv',index=False)
for name,groups in [('language_performance',['split','model','language_bucket']),('source_language_performance',['split','model','source_name','language_bucket']),('detected_language_performance',['split','model','detected_language'])]:
 summary=[]
 for key,g in pred.groupby(groups):
  yy=g.label.to_numpy();pp=g.prediction.to_numpy();n0=int((yy==0).sum());n1=int((yy==1).sum());fp=int(((yy==0)&pp).sum());fn=int(((yy==1)&~pp).sum());summary.append(dict(zip(groups,key))|dict(n=len(g),normal=n0,malicious=n1,false_positives=fp,false_negatives=fn,fpr=fp/n0 if n0 else None,recall=(n1-fn)/n1 if n1 else None))
 pd.DataFrame(summary).to_csv(OUT/f'{name}.csv',index=False)
notes={'language_method':'langid1.1.6 dominant-language automatic estimate on prose sampled up to4000 chars after stripping code/frontmatter/URLs/comments from first100k chars','not_gold':'single label does not capture mixed-language spans; normalized probabilities not calibrated; code-only docs may be undetermined or misidentified','prior_reuse':'Official rows <=100k chars reuse prior same-method language audit; augmented/fallback/oversize rows freshly detected','evaluation':'Saved high-recall-policy predictions; no new training or threshold changes','causal_limit':'Source/topic/length/label distribution confound marginal language rates. Within-source comparison descriptive; language-preserving paired translation evaluation not performed.','weak_normal':'External records are weak-label benign candidates; fpr is predicted-malicious rate vs those labels, not confirmed security error.','model_language':'MiniLM card en and compressed fastText en; synthetic behavior pretraining sentences English.'}
(OUT/'method.json').write_text(json.dumps(notes,ensure_ascii=False,indent=2)+'\n');status(state='complete',documents=len(languages),prediction_rows=len(pred),reused_official_estimates=reused)
print(pd.read_csv(OUT/'language_performance.csv').round(4).to_string(index=False));print(languages.loc[languages.split.isin(['train','validation'])].groupby(['split','label','language_bucket']).size().to_string())
