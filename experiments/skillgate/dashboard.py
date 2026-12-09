"""Build a compact notebook containing executed code and experiment outputs."""
from pathlib import Path
import json,io,contextlib,os
ROOT=Path(__file__).resolve().parents[2];os.chdir(ROOT);cells=[]
def md(s):cells.append(dict(cell_type='markdown',metadata={},source=[s+'\n']))
def code(s):cells.append(dict(cell_type='code',metadata={},execution_count=None,outputs=[],source=s.strip().splitlines(keepends=True)))
md('# SkillGate 실험')
md('## 설정')
code('''from pathlib import Path
import json
import pandas as pd
ROOT = Path.cwd()
if not (ROOT / 'data').exists(): ROOT = ROOT.parent
HOME = ROOT / 'experiments/skillgate'
RUN = Path(json.loads((HOME / 'latest_run.json').read_text())['run'])
TEST = RUN / 'selected_test'
STRICT = HOME / 'runs/strict_mlp_20261202_01'
pd.set_option('display.max_rows', 120)
display(pd.Series(json.loads((RUN / 'status.json').read_text())).to_frame('value'))
display(pd.Series(json.loads((TEST / 'status.json').read_text())).to_frame('value'))
display(pd.Series(json.loads((HOME / 'plan.json').read_text())['experiments']).to_frame('표현 / 분류기'))
''')
md('## 검증')
code('''validation = pd.read_csv(RUN / 'validation_results.csv')
validation = pd.concat([
    validation.loc[~validation.experiment.str.startswith('F_learning_')],
    pd.read_csv(RUN / 'corrected_learning_curves.csv'),
    pd.read_csv(STRICT / 'validation_results.csv')], ignore_index=True)
print('검증 실험:', len(validation), '| learning curve 수정 전 45개는 대체됨')
display(validation.groupby(['protocol', 'experiment'])[['macro_f1','fpr','recall']].mean().round(4))
''')
md('## 테스트')
code('''test = pd.read_csv(TEST / 'results.csv')
print('모델 선택: validation macro F1 → 동점이면 낮은 FPR / test로 재선택하지 않음')
display(test.groupby(['protocol','family','experiment'])[['macro_f1','fpr','recall']].agg(['mean','std']).round(4))
print('검증 점수 재구성 최대 차이:', test.max_validation_score_delta.max())
display(test.loc[test.max_validation_score_delta > 0.001,
                 ['protocol','seed','experiment','refit','max_validation_score_delta']])
''')
md('## 탐지율과 오탐')
code('''points = pd.read_csv(TEST / 'operating_points.csv')
print('앞의 두 열: 검증에서 정한 임계값을 테스트에 고정 적용')
print('마지막 열: 테스트 ROC의 기술통계, 배포용 임계값 아님')
display(points.groupby(['protocol','experiment'])[
    ['fixed_validation_threshold_fpr','fixed_validation_threshold_test_recall',
     'descriptive_test_roc_fpr_at_tpr_0956']].mean().round(4))
''')
md('## 신뢰구간')
code('''intervals = pd.read_csv(TEST / 'paired_test_intervals.csv')
print('SVM 대비 Macro F1 차이 / 문서 층화 bootstrap 1,000회 / 다중비교·패밀리 의존성 보정 없음')
display(intervals.loc[intervals.protocol.eq('source_disjoint'),
    ['seed','experiment','delta_macro_f1','ci_low','ci_high']].round(4))
''')
md('## 결합 모델')
code('''official = pd.read_csv(HOME / 'runs/official_baseline_test_20261202/results.csv')
hybrid = pd.read_csv(HOME / 'runs/hybrid_20261202_01/selected_test_results.csv')
display(official)
display(hybrid.groupby(['protocol','family'])[['macro_f1','fpr','recall']].mean().round(4))
''')
md('## 데이터 크기')
code('''curves = pd.read_csv(RUN / 'corrected_learning_curves.csv')
display(curves.groupby(['protocol','experiment'])[['macro_f1','fpr','recall']].mean().round(4))
full = validation.loc[validation.experiment.eq('F_bsg_paths'), ['protocol','seed','macro_f1']]
check = curves.loc[curves.experiment.eq('F_learning_100')].merge(full, on=['protocol','seed'], suffixes=('_curve','_full'))
print('100%와 전체 그래프 모델 F1 최대 차이:', (check.macro_f1_curve - check.macro_f1_full).abs().max())
''')
md('## 추출 및 출처')
code('''display(pd.read_csv(RUN / 'split_audit.csv'))
coverage = pd.read_csv(RUN / 'graph_coverage.csv')
print('문서:', len(coverage), '| 행위 0개:', int(coverage.events.eq(0).sum()), '| 추출 제한 도달:', int(coverage.clipped.sum()))
display(coverage[['total_chars','parsed_units','events']].describe().round(2))
chunks = pd.read_csv(HOME / 'cache/minilm_coverage.csv')
display(chunks[['tokens','used_chunks','token_coverage']].describe().round(3))
probes = pd.read_json(RUN / 'source_probe.jsonl', lines=True)
print('출처 probe는 validation의 알려진 출처에 대한 진단이며 인과적 편향 증명이 아님')
display(probes.groupby(['protocol','view'])[['known_source_fraction','source_accuracy_known']].mean().round(4))
''')
md('## 범위')
code('''print('그래프: dependency + 규칙. 완전한 SRL/OpenIE/상호참조/실행 흐름 아님')
print('코드: Markdown 내부 Python AST 통계. 전체 패키지 데이터 흐름 분석 아님')
print('J: 동일 문서 dropout-view. 검수된 패러프레이즈·hard negative 학습은 미실시')
print('D: FastText 역할 평균. 역할별 사전학습 Transformer는 미실시')
print('B: sparse TF-IDF MLP와 SVD MLP를 별도 기록')
review = pd.read_csv(RUN / 'graph_review_50.csv')
display(review.review_status.value_counts().to_frame('documents'))
for previous in json.loads((HOME / 'latest_run.json').read_text()).get('previous', []):
    print(previous, json.loads((HOME / 'runs' / previous / 'status.json').read_text())['state'])
print('현재 sweep 모델 실패:', json.loads((RUN / 'status.json').read_text())['failures'])
''')
ns={};cur=[]
def display(v):
 data={'text/plain':repr(v)}
 if hasattr(v,'_repr_html_'):data['text/html']=v._repr_html_()
 cur.append(dict(output_type='display_data',data=data,metadata={}))
ns['display']=display;k=0
for i,c in enumerate(cells):
 c['id']=f'skillgate-{i}'
 if c['cell_type']!='code':continue
 k+=1;c['execution_count']=k;cur=c['outputs'];b=io.StringIO()
 with contextlib.redirect_stdout(b):exec(''.join(c['source']),ns)
 if b.getvalue():cur.insert(0,dict(output_type='stream',name='stdout',text=b.getvalue()))
nb=dict(cells=cells,metadata={'kernelspec':{'display_name':'Python 3','language':'python','name':'python3'},'language_info':{'name':'python','version':'3.12'}},nbformat=4,nbformat_minor=5)
(ROOT/'notebooks/09_skillgate_experiments.ipynb').write_text(json.dumps(nb,ensure_ascii=False,indent=1)+'\n')
print('Notebook saved:',len(ns['validation']),len(ns['test']))
