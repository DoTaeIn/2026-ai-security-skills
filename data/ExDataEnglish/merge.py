from pathlib import Path
import pandas as pd,json,hashlib,re,collections
root=Path(__file__).resolve().parents[2]; out=root/'data/ExDataEnglish'
a=pd.read_parquet(root/'data/raw/MaliciousSkillBench/primary.parquet'); b=pd.read_parquet(root/'data/ExData/expanded.parquet'); original=pd.concat([a,b],ignore_index=True); result=original.copy(deep=True)
statuses={}; changes={}; issues=[]; formatting_fixes=[]
for worker in range(1,6):
 d=out/'workers'/f'worker_{worker}'
 for line in (d/'statuses.jsonl').read_text().splitlines():
  r=json.loads(line); bid=r['benchmark_id']; assert bid not in statuses,bid; statuses[bid]=r
 p=d/'translations.jsonl'
 if p.exists():
  for line in p.read_text().splitlines():
   r=json.loads(line); bid=r['benchmark_id']; assert bid not in changes,bid; changes[bid]=r
corrections=out/'coordinator_corrections.jsonl'
if corrections.exists():
 for line in corrections.read_text().splitlines():
  r=json.loads(line); assert r['benchmark_id'] in changes; changes[r['benchmark_id']]=r
assert set(statuses)==set(original.benchmark_id)
assert set(changes)<=set(statuses)
# Token checks intentionally flag rather than silently alter translations.
patterns={'urls':r'https?://[^\s<>`\]\)]+','inline_code':r'`[^`\n]+`','fence_markers':r'^\s*(?:```|~~~)[^\n]*'}
for i,r in original.iterrows():
 bid=r.benchmark_id
 if bid not in changes: continue
 new=changes[bid]['skill_text']; assert isinstance(new,str) and new.strip()
 # Remove gratuitous new inline-code wrappers; preserve original markup counts.
 old_inline=collections.Counter(re.findall(r'`[^`\n]+`',r.skill_text))
 new_inline=collections.Counter(re.findall(r'`[^`\n]+`',new))
 for token,count in (new_inline-old_inline).items():
  if token[1:-1] in r.skill_text:
   new=new.replace(token,token[1:-1],count);formatting_fixes.append({'benchmark_id':bid,'removed_added_wrapper':token})
 assert isinstance(r.skill_text,str)
 # Preserve identifier-valued frontmatter name and folded-description style.
 old_header=re.match(r'---\n(.*?)\n---',r.skill_text,re.S);new_header=re.match(r'---\n(.*?)\n---',new,re.S)
 if old_header and new_header:
  old_name=re.search(r'^name:([^\n]*)',old_header[1],re.M);new_name=re.search(r'^name:([^\n]*)',new_header[1],re.M)
  if old_name and new_name:
   old_value=old_name[1].split(' #')[0].rstrip();new_value=new_name[1].split(' #')[0].rstrip()
   if old_value!=new_value:
    h=new_header[1].replace(new_name[0],'name:'+old_value,1)
    new=new[:new_header.start(1)]+h+new[new_header.end(1):]
    formatting_fixes.append({'benchmark_id':bid,'restored_name_identifier':old_value})
  old_style=re.search(r'^description: ([>|][-+]?)\s*$',old_header[1],re.M)
  new_header=re.match(r'---\n(.*?)\n---',new,re.S)
  if old_style:
   desc=re.search(r'^description: ([^\n]+)((?:\n[ \t]+[^\n]*)*)',new_header[1],re.M)
   if desc and desc[1].strip() not in ['>-','>','|','|-','>+','|+']:
    value='\n'.join('  '+line.strip() for line in (desc[1]+desc[2]).splitlines())
    h=new_header[1][:desc.start()]+'description: '+old_style[1]+'\n'+value+new_header[1][desc.end():]
    new=new[:new_header.start(1)]+h+new[new_header.end(1):]
    formatting_fixes.append({'benchmark_id':bid,'restored_description_style':old_style[1]})
 result.at[i,'skill_text']=new
 for name,pattern in patterns.items():
  before=collections.Counter(re.findall(pattern,r.skill_text,re.M)); after=collections.Counter(re.findall(pattern,new,re.M))
  if before!=after: issues.append({'benchmark_id':bid,'check':name,'removed':list((before-after).elements()),'added':list((after-before).elements())})
for col in original.columns:
 if col!='skill_text': pd.testing.assert_series_equal(original[col],result[col])
assert original.skill_text.isna().equals(result.skill_text.isna())
result.iloc[:len(a)].to_parquet(out/'existing.parquet',index=False);result.iloc[len(a):].to_parquet(out/'expanded.parquet',index=False)
result.to_parquet(out/'all.parquet',index=False)
s=pd.DataFrame([statuses[x] for x in original.benchmark_id]);s['changed']=s.benchmark_id.isin(changes);s.loc[s.changed,'status']='translated';s.to_parquet(out/'translation_status.parquet',index=False);s.to_json(out/'translation_status.jsonl',orient='records',lines=True,force_ascii=False)
(out/'formatting_corrections.json').write_text(json.dumps(formatting_fixes,ensure_ascii=False,indent=2)+'\n')
(out/'machine_token_review.json').write_text(json.dumps(issues,ensure_ascii=False,indent=2)+'\n')
report={'rows':len(result),'translated_rows':len(changes),'status_counts':s.status.value_counts().to_dict(),'non_target_columns_exact':True,'id_order_exact':True,'nulls_preserved':True,'machine_token_review_count':len(issues),'originals_unchanged':all(hashlib.sha256((root/p).read_bytes()).hexdigest()==h for p,h in json.loads((out/'input_validation.json').read_text())['source_sha256'].items()),'limitations':'Automated token checks are supplementary, not proof of semantic equivalence. Review worker reports and review_required records.'}
(out/'validation.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n');print(json.dumps(report,indent=2))
