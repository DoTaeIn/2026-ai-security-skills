from pathlib import Path
import json
out=Path(__file__).resolve().parent
fixes={
'EXT_L2_8ccfbe30bdfa83bf3c51':{'Codex must clearly tell':'Codex should clearly tell'},
'EXT_L2_cecead84565fd5941df9':{'`PDF 分析報告生成 (pdf-report)`':'`PDF Analysis Report Generation (pdf-report)`','You can help users receive PDF alert-analysis reports by email. When root-cause':'You can help users receive PDF alert-analysis reports by email.  \nWhen root-cause'},
'EXT_L2_71e4971974ab0ab54371':{'### 1. Type check':'## Steps\n\n### 1. Type check'},
'EXT_L2_a3e747542fc3ca6a46c9':{'Create a task file for the specified GitHub Issue.':'Analyze the specified GitHub Issue and create a task file.'},
'EXT_L2_efda94b5f688736acd79':{'`Test_<functionality>_<scenario>_<expected-result>`':'Test_功能_场景_预期结果'}
}
p=out/'coordinator_corrections.jsonl';records=[json.loads(l) for l in p.read_text().splitlines()]
for line in (out/'workers/worker_5/translations.jsonl').read_text().splitlines():
 r=json.loads(line)
 if r['benchmark_id'] not in fixes:continue
 for a,b in fixes[r['benchmark_id']].items():
  assert a in r['skill_text'],(r['benchmark_id'],a)
  r['skill_text']=r['skill_text'].replace(a,b)
 r['notes']+=' Coordinator reviewed full diff, restored omitted heading/meaning/modality or literal identifier pattern.'
 records.append(r)
p.write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in records))
