from pathlib import Path
import pandas as pd,json,re,collections,difflib,hashlib
out=Path(__file__).resolve().parent;root=out.parents[1]
original=pd.concat([pd.read_parquet(root/'data/raw/MaliciousSkillBench/primary.parquet'),pd.read_parquet(root/'data/ExData/expanded.parquet')],ignore_index=True)
result=pd.read_parquet(out/'all.parquet');status=pd.read_parquet(out/'translation_status.parquet');items=[]
foreign=re.compile('[\u3400-\u9fff\uac00-\ud7af\u0400-\u052f\u3040-\u30ff\u0600-\u06ff]')
for i in status.index[status.changed]:
 a=original.iloc[i].skill_text;b=result.iloc[i].skill_text;bid=original.iloc[i].benchmark_id
 before=collections.Counter(re.findall(r'^\s{0,3}(#{1,6})\s',a,re.M));after=collections.Counter(re.findall(r'^\s{0,3}(#{1,6})\s',b,re.M))
 residues=[l for l in b.splitlines() if foreign.search(l)]
 numbers_a=collections.Counter(re.findall(r'(?<![A-Za-z0-9_])\d+(?:[.,]\d+)*',a));numbers_b=collections.Counter(re.findall(r'(?<![A-Za-z0-9_])\d+(?:[.,]\d+)*',b))
 urls_a=collections.Counter(re.findall(r'https?://[^\s<>`\]\)]+',a));urls_b=collections.Counter(re.findall(r'https?://[^\s<>`\]\)]+',b))
 items.append({'benchmark_id':bid,'source_chars':len(a),'translated_chars':len(b),'source_sha256':hashlib.sha256(a.encode()).hexdigest(),'translated_sha256':hashlib.sha256(b.encode()).hexdigest(),'heading_levels_equal':before==after,'numeric_tokens_equal':numbers_a==numbers_b,'numbers_removed':list((numbers_a-numbers_b).elements()),'numbers_added':list((numbers_b-numbers_a).elements()),'urls_equal':urls_a==urls_b,'residual_script_lines':residues})
review=[r for r in items if not r['heading_levels_equal'] or not r['numeric_tokens_equal'] or not r['urls_equal'] or r['residual_script_lines']]
(out/'content_validation.json').write_text(json.dumps({'changed_documents':len(items),'checks':items,'flagged_documents':review,'limitations':'Script absence does not prove English; numbers and Markdown signatures are supplementary checks, not semantic validation.'},ensure_ascii=False,indent=2)+'\n')
print(json.dumps({'changed_documents':len(items),'flagged_documents':review},ensure_ascii=False,indent=2))
