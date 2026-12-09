from pathlib import Path
import pandas as pd,json,hashlib
root=Path(__file__).resolve().parents[2]; out=root/'data/ExDataEnglish'
paths=['data/raw/MaliciousSkillBench/primary.parquet','data/ExData/expanded.parquet','data/ExData/index.parquet']
a,b,index=[pd.read_parquet(root/p) for p in paths]; df=pd.concat([a,b],ignore_index=True)
assert len(df)==len(index)==50000
assert df.benchmark_id.is_unique and index.benchmark_id.is_unique
assert df.benchmark_id.tolist()==index.benchmark_id.tolist()
assert df.label.astype(str).tolist()==index.label.astype(str).tolist()
index.to_parquet(out/'index.parquet',index=False)
report={'rows':len(df),'source_rows':[len(a),len(b)],'id_order_matches':True,'labels_match':True,'missing_skill_text_ids':df.loc[df.skill_text.isna(),'benchmark_id'].tolist(),'source_sha256':{p:hashlib.sha256((root/p).read_bytes()).hexdigest() for p in paths},'existing_source_resolution':'Read actual raw primary.parquet; original broken symlink left unchanged','scope':'Only skill_text may change. index remains identical, including source pointers to original data.'}
(out/'input_validation.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps(report,indent=2))
