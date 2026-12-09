from pathlib import Path
import json
out=Path(__file__).resolve().parent
fixes={
'EXT_L2_205a7aa66f5cf106a328':{'problems/[problem_name]/test.md':'problems/[문제_이름]/test.md','description: Analyze and organize a coding test problem at the specified problem file path.':'description: Coding test analysis [problem file path] - analyze and organize the coding test problem at the specified path.'},
'EXT_L2_32ce8f66aeef36dc6f34':{'`Read file: <path>`':'`读取文件: <路径>`','`Read file:`':'`读取文件:`','the core points and logical thread':'the core examination topics and logical thread'},
'EXT_L2_5bfde47b6b826d19f22c':{'Apply soft neumorphism UI design guidelines. Use when designing UI screens/components or when the user mentions neumorphism/soft UI.':'Apply soft neumorphism (neumorphic style) UI design guidelines. Use when designing UI screens/components or when the user mentions neumorphism/neumorphic style/soft UI.'}
}
p=out/'coordinator_corrections.jsonl';records=[json.loads(l) for l in p.read_text().splitlines()]
for line in (out/'workers/worker_3/translations.jsonl').read_text().splitlines():
 r=json.loads(line)
 if r['benchmark_id'] not in fixes:continue
 for a,b in fixes[r['benchmark_id']].items():
  assert a in r['skill_text'],(r['benchmark_id'],a)
  r['skill_text']=r['skill_text'].replace(a,b)
 r['notes']+=' Coordinator corrected machine-interpreted path/prefix preservation or completeness; any remaining Korean path placeholder/Chinese parser prefix is intentionally preserved.'
 records.append(r)
p.write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in records))
