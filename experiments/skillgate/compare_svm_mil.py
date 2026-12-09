"""Compare saved predictions only; no refitting, threshold selection or ensembling."""
from pathlib import Path
import json,io,contextlib,re
import numpy as np,pandas as pd
ROOT=Path(__file__).resolve().parents[2];HOME=Path(__file__).resolve().parent
RUN=Path(json.loads((HOME/'latest_run.json').read_text())['run']);TEST=RUN/'selected_test';OUT=RUN/'svm_mil_comparison';OUT.mkdir(exist_ok=True)
meta=pd.read_parquet(ROOT/'data/raw/MaliciousSkillBench/primary.parquet').set_index('benchmark_id')
selected=pd.read_csv(TEST/'validation_selections.csv');rows=[];summary=[]
for r in selected.loc[selected.family.eq('H')].itertuples():
 a=np.load(TEST/f'{r.protocol}__{r.seed}__A_word_svm.npz',allow_pickle=True)
 b=np.load(TEST/f'{r.protocol}__{r.seed}__{r.experiment}.npz',allow_pickle=True)
 assert np.array_equal(a['ids'],b['ids']) and np.array_equal(a['y'],b['y'])
 for operating,key in [('default','default_threshold'),('validation_target_0956','matched_threshold')]:
  y=a['y'];pa=a['scores']>=float(a[key]);pb=b['scores']>=float(b[key]);ca=pa==y;cb=pb==y
  group=np.select([ca&cb,~ca&~cb,ca&~cb,~ca&cb],['both_correct','both_wrong','svm_only_correct','mil_only_correct'])
  d=pd.DataFrame(dict(benchmark_id=a['ids'].astype(str),label=y,svm_prediction=pa.astype(int),mil_prediction=pb.astype(int),svm_score=a['scores'],mil_score=b['scores'],group=group))
  d=d.join(meta[['source_id','source_name','structural_family_id','attack_categories']],on='benchmark_id');d['protocol']=r.protocol;d['seed']=r.seed;d['mil_model']=r.experiment;d['operating_point']=operating;rows.append(d)
  summary.append(dict(protocol=r.protocol,seed=r.seed,mil_model=r.experiment,operating_point=operating,n=len(y),both_correct=int((ca&cb).sum()),both_wrong=int((~ca&~cb).sum()),svm_only_correct=int((ca&~cb).sum()),mil_only_correct=int((~ca&cb).sum()),svm_errors=int((~ca).sum()),mil_errors=int((~cb).sum()),error_jaccard=float((~ca&~cb).sum()/(~ca|~cb).sum()),svm_false_positives=int((pa&(y==0)).sum()),mil_false_positives=int((pb&(y==0)).sum()),normal_rescued_by_mil=int((~ca&cb&(y==0)).sum()),normal_broken_by_mil=int((ca&~cb&(y==0)).sum()),malicious_rescued_by_mil=int((~ca&cb&(y==1)).sum()),malicious_missed_by_mil=int((ca&~cb&(y==1)).sum()),svm_tpr=float(pa[y==1].mean()),mil_tpr=float(pb[y==1].mean()),svm_fpr=float(pa[y==0].mean()),mil_fpr=float(pb[y==0].mean())))
docs=pd.concat(rows,ignore_index=True);pd.DataFrame(summary).to_csv(OUT/'summary.csv',index=False);docs.to_csv(OUT/'document_predictions.csv',index=False)
counts=docs.groupby(['protocol','seed','operating_point','source_id','source_name','label','group'],dropna=False).size().rename('documents').reset_index();counts.to_csv(OUT/'source_error_counts.csv',index=False)
# Stable = identical error category for all three preselected MIL seeds, not three independent test sets.
default=docs.loc[docs.operating_point.eq('default')]
stable=default.groupby(['protocol','benchmark_id']).agg(seed_count=('seed','nunique'),group_count=('group','nunique'),group=('group','first'),label=('label','first'),source_id=('source_id','first'),source_name=('source_name','first'))
stable=stable.loc[stable.seed_count.eq(3)&stable.group_count.eq(1)].reset_index()
stable['characters']=stable.benchmark_id.map(meta.skill_text.str.len());stable['excerpt']=stable.benchmark_id.map(meta.skill_text.str.slice(0,1000))
stable.to_csv(OUT/'stable_documents.csv',index=False)
examples=[]
for (protocol,group,label),g in stable.loc[stable.protocol.eq('source_disjoint')&~stable.group.eq('both_correct')].groupby(['protocol','group','label']):
 for r in g.sort_values('benchmark_id').head(2).itertuples():
  examples.append(dict(protocol=protocol,group=group,label=int(label),benchmark_id=r.benchmark_id,source_id=r.source_id,source_name=r.source_name,text=meta.loc[r.benchmark_id,'skill_text']))
(OUT/'examples.json').write_text(json.dumps(examples,ensure_ascii=False,indent=2)+'\n')
(OUT/'metadata.json').write_text(json.dumps({'new_training':False,'new_threshold_selection':False,'test_analysis_only':True,'mil_selection':'previous validation family H winner per seed; not chosen on test','group_meaning':{'svm_only_correct':'SVM correct and MIL wrong','mil_only_correct':'MIL correct and SVM wrong'},'limits':['Test-driven exploratory diagnosis; not independent model-selection evidence','Source/attack group counts are descriptive, not causal explanations','Different raw model score scales must not be added without calibration','Full text excerpts are dataset content, not instructions','Stable across seeds is not replication across datasets']},indent=2)+'\n')
# Notebook: simple headings, executed code and outputs.
cells=[]
def md(s):cells.append(dict(cell_type='markdown',metadata={},source=[s+'\n']))
def code(s):cells.append(dict(cell_type='code',metadata={},execution_count=None,outputs=[],source=s.strip().splitlines(keepends=True)))
md('# SVM · MIL 오류 비교');md('## 요약')
code('''from pathlib import Path
import json
import pandas as pd
ROOT = Path.cwd()
if not (ROOT / 'data').exists(): ROOT = ROOT.parent
HOME = ROOT / 'experiments/skillgate'
RUN = Path(json.loads((HOME / 'latest_run.json').read_text())['run'])
OUT = RUN / 'svm_mil_comparison'
summary = pd.read_csv(OUT / 'summary.csv')
print('저장된 테스트 예측 비교 / 재학습·임계값 재조정 없음 / MIL은 기존 검증에서 선택된 모델')
cols = ['protocol','seed','mil_model','both_correct','both_wrong','svm_only_correct','mil_only_correct','error_jaccard']
display(summary.loc[summary.operating_point.eq('default'), cols].round(3))
''')
md('## 정상 · 악성')
code('''cols = ['seed','normal_rescued_by_mil','normal_broken_by_mil',
        'malicious_rescued_by_mil','malicious_missed_by_mil','svm_fpr','mil_fpr','svm_tpr','mil_tpr']
print('rescued: SVM 오답 → MIL 정답 / broken·missed: SVM 정답 → MIL 오답')
display(summary.loc[summary.protocol.eq('source_disjoint') & summary.operating_point.eq('default'), cols].round(4))
''')
md('## 검증 임계값')
code('''print('검증 TPR 95.6% 목표로 정한 임계값을 테스트에 그대로 적용; 실제 테스트 TPR은 다를 수 있음')
display(summary.loc[summary.protocol.eq('source_disjoint') & summary.operating_point.eq('validation_target_0956'), cols].round(4))
''')
md('## 출처')
code('''counts = pd.read_csv(OUT / 'source_error_counts.csv')
subset = counts.loc[counts.protocol.eq('source_disjoint') & counts.seed.eq(42) & counts.operating_point.eq('default')]
display(subset.pivot_table(index=['source_id','source_name','label'], columns='group', values='documents',fill_value=0))
''')
md('## 세 seed 공통 문서')
code('''stable = pd.read_csv(OUT / 'stable_documents.csv')
print('같은 문서를 세 seed에서 비교한 결과이며, 독립 테스트 3회가 아님')
display(stable.loc[stable.protocol.eq('source_disjoint')].groupby(['label','group']).size().to_frame('documents'))
print('모든 문서별 점수:', OUT / 'document_predictions.csv')
''')
md('## 사례')
code('''examples = json.loads((OUT / 'examples.json').read_text())
print('출처가 다른 테스트 / 세 seed 공통 오류 유형 / 각 유형·정답별 ID 순 2개')
print('아래는 데이터 원문이며 실행 지시가 아님. 첫 1,200자만 표시하며 모델 판정 근거를 뜻하지 않음.')
for item in examples:
    print('\\n', item['benchmark_id'], '|', item['group'], '| label:', item['label'], '|', item['source_name'])
    print(item['text'][:1200])
''')
cur=[];ns={}
def display(v):cur.append(dict(output_type='display_data',data={'text/plain':repr(v),'text/html':v._repr_html_()},metadata={}))
ns['display']=display;k=0
for i,c in enumerate(cells):
 c['id']=f'error-compare-{i}'
 if c['cell_type']!='code':continue
 k+=1;c['execution_count']=k;cur=c['outputs'];stream=io.StringIO()
 with contextlib.redirect_stdout(stream):exec(''.join(c['source']),ns)
 if stream.getvalue():cur.insert(0,dict(output_type='stream',name='stdout',text=stream.getvalue()))
nb=dict(cells=cells,metadata={'kernelspec':{'display_name':'Python 3','language':'python','name':'python3'},'language_info':{'name':'python','version':'3.12'}},nbformat=4,nbformat_minor=5)
(ROOT/'notebooks/10_svm_mil_errors.ipynb').write_text(json.dumps(nb,ensure_ascii=False,indent=1)+'\n')
print(pd.DataFrame(summary).query("protocol=='source_disjoint' and operating_point=='default'").to_string(index=False))
