"""Static split diagnostics. Exact duplicates do not establish semantic leakage."""
from pathlib import Path
import hashlib,json
import pandas as pd
H=Path(__file__).resolve().parent;R=H.parents[1];D=R/'data/raw/MaliciousSkillBench'
run=Path(json.loads((H/'latest_run.json').read_text())['run'])
df=pd.read_parquet(D/'primary.parquet');df=df.loc[df.text_available & df.skill_text.notna()].copy()
df['sha256']=df.skill_text.map(lambda s:hashlib.sha256(s.encode()).hexdigest())
rows=[];sources=[]
for protocol in ['random','m_structural_disjoint','source_disjoint']:
 split=pd.read_parquet(D/'splits'/f'{protocol}.parquet');merged=split[['benchmark_id','split']].merge(df,on='benchmark_id',validate='one_to_one')
 merged['label']=pd.to_numeric(merged.label)
 for (part,source),g in merged.groupby(['split','source_id']):
  sources.append(dict(protocol=protocol,split=part,source_id=source,n=len(g),benign=int(g.label.eq(0).sum()),malicious=int(g.label.eq(1).sum())))
 tr=merged.loc[merged['split'].eq('train')]
 for part in ['validation','test']:
  g=merged.loc[merged['split'].eq(part)];seen=g.sha256.isin(tr.sha256)
  rows.append(dict(protocol=protocol,split=part,n=len(g),exact_text_matches_train=int(seen.sum()),known_source_fraction=float(g.source_id.isin(tr.source_id).mean()),benign=int(g.label.eq(0).sum()),malicious=int(g.label.eq(1).sum())))
pd.DataFrame(rows).to_csv(run/'split_audit.csv',index=False)
pd.DataFrame(sources).to_csv(run/'split_source_counts.csv',index=False)
print(pd.DataFrame(rows).to_string(index=False))
