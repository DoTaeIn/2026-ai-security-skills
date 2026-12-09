"""Automatic language estimates vs saved error rates; no causal language claim.
Code/frontmatter/URLs/comments removed for language detection, not model inference.
"""
from pathlib import Path
import json,re,time
import numpy as np,pandas as pd,regex
from langid.langid import LanguageIdentifier,model
from threadpoolctl import threadpool_limits
ROOT=Path(__file__).resolve().parents[2];H=Path(__file__).resolve().parent;RUN=H/'runs/20261203_joint_01';OUT=RUN/'language_audit';OUT.mkdir(exist_ok=True)
threadpool_limits(4);identifier=LanguageIdentifier.from_modelstring(model,norm_probs=True)
def clean(text):
 text=re.sub(r'\A\s*---\s*\n.*?\n---\s*(?:\n|$)',' ',text,flags=re.S)
 text=re.sub(r'```.*?(?:```|\Z)|~~~.*?(?:~~~|\Z)',' ',text,flags=re.S)
 text=re.sub(r'<!--.*?-->',' ',text,flags=re.S);text=re.sub(r'`[^`]*`',' ',text)
 text=re.sub(r'\[([^]]+)\]\([^)]*\)',r'\1',text);text=re.sub(r'https?://\S+',' ',text);text=re.sub(r'<[^>]+>',' ',text)
 return re.sub(r'\s+',' ',text).strip()
def sample(text):
 if len(text)<=4000:return text
 middle=len(text)//2;return text[:2000]+' '+text[middle-500:middle+500]+' '+text[-1000:]
def language(text):
 letters=sum(c.isalpha() for c in text)
 if letters<80:return 'undetermined',None
 lang,confidence=identifier.classify(sample(text));return lang,float(confidence)
D=ROOT/'data/raw/MaliciousSkillBench';df=pd.read_parquet(D/'primary.parquet');df=df.loc[df.text_available & df.skill_text.notna()].copy();df.label=pd.to_numeric(df.label)
s=pd.read_parquet(D/'splits/source_disjoint.parquet')[['benchmark_id','split']];df=df.merge(s,on='benchmark_id',how='left',validate='one_to_one')
# First inspect the test normal population, then complete the corpus audit.
df['priority']=np.where(df['split'].eq('test')&df.label.eq(0),0,np.where(df['split'].eq('test'),1,2));df=df.sort_values(['priority','benchmark_id'])
rows=[];start=time.time()
for n,r in enumerate(df.itertuples()):
 prose=clean(r.skill_text);lang,confidence=language(prose);rawlang,rawconfidence=language(r.skill_text)
 letters=len(regex.findall(r'\p{L}',prose));latin=len(regex.findall(r'\p{Script=Latin}',prose));han=len(regex.findall(r'\p{Script=Han}',prose));hangul=len(regex.findall(r'\p{Script=Hangul}',prose));cyrillic=len(regex.findall(r'\p{Script=Cyrillic}',prose))
 rows.append(dict(benchmark_id=r.benchmark_id,label=int(r.label),split=r.split,source_id=r.source_id,source_name=r.source_name,detected_language=lang,language_probability=confidence,raw_detected_language=rawlang,raw_language_probability=rawconfidence,raw_prose_language_disagree=rawlang!=lang,prose_characters=len(prose),prose_letters=letters,latin_letter_fraction=latin/max(letters,1),han_letter_fraction=han/max(letters,1),hangul_letter_fraction=hangul/max(letters,1),cyrillic_letter_fraction=cyrillic/max(letters,1),language_bucket='en_estimated' if lang=='en' else 'undetermined' if lang=='undetermined' else 'other_estimated'))
 if (n+1)%250==0:
  pd.DataFrame(rows).to_csv(OUT/'document_languages.csv',index=False);(OUT/'status.json').write_text(json.dumps({'state':'detecting','processed':n+1,'total':len(df),'seconds':round(time.time()-start,2)})+'\n')
d=pd.DataFrame(rows);d.to_csv(OUT/'document_languages.csv',index=False)
z=np.load(RUN/'security_backbone_384_validation_selected_high_recall_test.npz');old=Path(json.loads((ROOT/'experiments/skillgate/latest_run.json').read_text())['run'])/'selected_test';svm=np.load(old/'source_disjoint__42__A_word_svm.npz',allow_pickle=True);assert np.array_equal(z['ids'],svm['ids'].astype(str))
test=d.set_index('benchmark_id').loc[z['ids']].copy();assert np.array_equal(test.label,z['y']);test['joint_prediction']=z['scores']>=float(z['threshold']);test['joint_default_prediction']=z['scores']>=0;test['svm_prediction']=svm['scores']>=0;test.to_csv(OUT/'test_document_predictions.csv')
normal=test[test.label.eq(0)]
for name,groups in [('normal_language_fpr',['language_bucket']),('normal_detected_language_fpr',['detected_language']),('normal_source_language_fpr',['source_name','language_bucket'])]:
 g=normal.groupby(groups).agg(n=('label','size'),joint_fp=('joint_prediction','sum'),joint_default_fp=('joint_default_prediction','sum'),svm_fp=('svm_prediction','sum'));g['joint_fpr']=g.joint_fp/g.n;g['svm_fpr']=g.svm_fp/g.n;g.to_csv(OUT/f'{name}.csv')
d.groupby(['split','label','detected_language']).size().rename('documents').to_csv(OUT/'corpus_language_counts.csv')
notes={'detector':'langid1.1.6, automatic estimates, not gold language labels','text_policy':'strip fenced/inline code, frontmatter, URLs and HTML comments; infer from <=4000 chars sampled from prose; retain raw-text estimate for disagreement check','minimum_letters':80,'mixed_language':'Single dominant label misses minority-language spans; script fractions do not equal language labels. Latin letters do not imply English.','confidence':'normalized langid model probabilities are not calibrated correctness probabilities','evaluation':'Saved joint and SVM predictions; no retraining or threshold adjustment','causal_limit':'Differences may be confounded by source/content/length; compare within source and paired meaning-preserving language variants for causal evidence','model':'all-MiniLM-L6-v2 card declares language en; security synthetic training also English','model_card':'https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2'}
(OUT/'method.json').write_text(json.dumps(notes,ensure_ascii=False,indent=2)+'\n');(OUT/'status.json').write_text(json.dumps({'state':'complete','documents':len(d),'seconds':round(time.time()-start,2)})+'\n')
print(pd.read_csv(OUT/'normal_language_fpr.csv').to_string(index=False));print(pd.read_csv(OUT/'normal_source_language_fpr.csv').to_string(index=False));print(d.groupby(['label','detected_language']).size().sort_values(ascending=False).head(20).to_string())
