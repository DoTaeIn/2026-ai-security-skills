"""Render transfer outputs without retraining."""
from pathlib import Path
import os,json,io,contextlib
ROOT=Path(__file__).resolve().parents[2];os.chdir(ROOT);cells=[]
def md(s):cells.append(dict(cell_type='markdown',metadata={},source=[s+'\n']))
def code(s):cells.append(dict(cell_type='code',metadata={},execution_count=None,outputs=[],source=s.strip().splitlines(keepends=True)))
md('# 행동 벡터 · 스킬 분류');md('## 설정')
code('''from pathlib import Path
import json
import pandas as pd
ROOT = Path.cwd()
if not (ROOT / 'data').exists(): ROOT = ROOT.parent
HOME = ROOT / 'experiments/security_behavior'
RUN = HOME / 'runs/20261203_skill_transfer_01'
CACHE = HOME / 'cache/skill_128_v1'
print('공식 3개 분할 × 3 seeds × 표현 5개 × pooling 2개')
print('행동 인코더 고정 → 청크 간 Transformer + pooling + 분류기를 스킬 라벨로 학습')
print('모든 표현에 같은 128토큰·최대32청크 적용. 이전256토큰 실험과 직접적인 인코더 대조가 아님.')
print('original_384: 기존 MiniLM / frozen_security_projection_128: 인코더 고정·보안 projection 학습')
print('attributes_only_128: 합성 속성 학습 / security_behavior_128: 속성+공개 보안 자료 학습')
print('security_backbone_384: 보안 학습 인코더의 projection 이전 벡터')
display(pd.Series(json.loads((RUN / 'status.json').read_text())).to_frame('value'))
''')
md('## 청크')
code('''coverage = pd.read_csv(CACHE / 'coverage.csv')
display(coverage[['total_tokens','all_chunks','used_chunks','token_coverage']].describe().round(3))
print('일부 청크만 사용한 문서:', int((coverage.all_chunks > coverage.used_chunks).sum()))
''')
md('## 검증 선택')
code('''selection = pd.read_csv(RUN / 'validation_selections.csv')
print('high_recall: validation TPR95.6% 목표에서 FPR 최소 / macro_f1: 기본 임계값0에서 macro F1 최대')
print('pooling과 임계값은 test에서 고르지 않음')
display(selection.loc[selection.protocol.eq('source_disjoint'),
    ['seed','view','policy','pooling','macro_f1','val_target_fpr','val_target_recall']].round(4))
''')
md('## 출처가 다른 테스트')
code('''results = pd.read_csv(RUN / 'test_results.csv')
source = results.loc[results.protocol.eq('source_disjoint')]
print('정확한95.6% 탐지율은 검증에서 목표로 지정. 새 출처 테스트에서는 유지되지 않을 수 있음.')
display(source.groupby(['policy','view'])[['macro_f1','recall','fpr']].agg(['mean','std']).round(4))
''')
md('## 기존 SVM 비교')
code('''comparison = pd.read_csv(RUN / 'source_svm_comparison.csv')
print('기존 SVM 기본 임계값 기준: TP802/839, FP340/545')
display(comparison.loc[comparison.policy.eq('high_recall')].round(4))
print('SVM 탐지율 이상 + SVM 오탐률 미만:')
display(comparison.loc[comparison.maintains_original_svm_recall & comparison.reduces_original_svm_fpr])
''')
md('## 전체 분할')
code('''display(results.groupby(['protocol','policy','view'])[['macro_f1','recall','fpr']].mean().round(4))
print('검증 점수 재구성 최대 차이:', results.max_validation_score_delta.max())
''')
md('## 신뢰구간')
code('''intervals = pd.read_csv(RUN / 'source_paired_intervals.csv')
print('결합이 아닌 표현 교체 효과 / 같은128토큰 대조군 대비 / 문서 층화 bootstrap1500회')
print('다중비교·구조 패밀리 의존성 보정 없음. 세 seeds는 같은 테스트 문서를 공유.')
display(intervals.loc[intervals.reference.eq('original_384') & intervals.policy.eq('high_recall'),
    ['seed','view','delta_macro_f1','f1_lo','f1_hi','delta_fpr','fpr_lo','fpr_hi','delta_tpr','tpr_lo','tpr_hi']].round(4))
''')
md('## 탐지율 통제 진단')
code('''points = pd.read_csv(RUN / 'source_operating_points.csv')
print('아래 ROC 수치는 테스트에서 동일TPR의 순위 품질을 설명하는 통계이며 배포용 임계값이 아님')
display(points.loc[points.policy.eq('high_recall')].groupby('view')
    [['fixed_validation_threshold_recall','fixed_validation_threshold_fpr','descriptive_test_roc_fpr_at_tpr_0956']].mean().round(4))
''')
md('## 범위')
code('''limits = json.loads((RUN / 'interpretation_limits.json').read_text())
print('인코더의 스킬 라벨 end-to-end 미세조정은 하지 않음. 문서 분류 계층의 전이학습 실험.')
print('기존에 확인한 테스트를 다시 쓴 탐색 실험. 새로운 독립 검증으로 해석하지 않음.')
print('기존 행동 학습의 합성 문장 정확도와 실제 스킬 분류 성능을 구분.')
print('학습 기록:', RUN / 'history.csv')
''')
cur=[];ns={}
def display(v):
 data={'text/plain':repr(v)}
 if hasattr(v,'_repr_html_'):data['text/html']=v._repr_html_()
 cur.append(dict(output_type='display_data',data=data,metadata={}))
ns['display']=display;k=0
for i,c in enumerate(cells):
 c['id']=f'behavior-transfer-{i}'
 if c['cell_type']!='code':continue
 k+=1;c['execution_count']=k;cur=c['outputs'];stream=io.StringIO()
 with contextlib.redirect_stdout(stream):exec(''.join(c['source']),ns)
 if stream.getvalue():cur.insert(0,dict(output_type='stream',name='stdout',text=stream.getvalue()))
nb=dict(cells=cells,metadata={'kernelspec':{'display_name':'Python 3','language':'python','name':'python3'},'language_info':{'name':'python','version':'3.12'}},nbformat=4,nbformat_minor=5)
(ROOT/'notebooks/13_behavior_skill_transfer.ipynb').write_text(json.dumps(nb,ensure_ascii=False,indent=1)+'\n');print('Notebook saved')
