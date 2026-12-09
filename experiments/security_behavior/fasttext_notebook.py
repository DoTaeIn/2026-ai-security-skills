"""Compact executed notebook for original fastText two-stage model."""
from pathlib import Path
import os,json,io,contextlib
ROOT=Path(__file__).resolve().parents[2];os.chdir(ROOT);cells=[]
def md(s):cells.append(dict(cell_type='markdown',metadata={},source=[s+'\n']))
def code(s):cells.append(dict(cell_type='code',metadata={},execution_count=None,outputs=[],source=s.strip().splitlines(keepends=True)))
md('# fastText · 보안 행동 학습');md('## 구조')
code('''from pathlib import Path
import json
import pandas as pd
ROOT = Path.cwd()
if not (ROOT / 'data').exists(): ROOT = ROOT.parent
HOME = ROOT / 'experiments/security_behavior'
RUN = HOME / 'runs/20261203_fasttext_two_stage_01'
CACHE = HOME / 'cache/fasttext_original_v1'
print('고정 fastText300 → 학습 Linear128 + 위치 → 직접 만든 Transformer2층 → 토큰 attention → 청크 attention → 분류')
print('MiniLM·사전학습 Transformer 사용 안 함. fastText는 기존의 압축 영어 사전학습 단어 벡터.')
print('512토큰 / stride448 / 최대32청크. 분류기는 양쪽 모두 같은 무작위 초기값.')
display(pd.Series(json.loads((RUN / 'architecture_checks.json').read_text())).to_frame('value'))
display(pd.DataFrame(json.loads((RUN / 'split_counts.json').read_text())).T)
''')
md('## 보안 문장 학습')
code('''meta = json.loads((ROOT / 'data/processed/security_behavior/metadata.json').read_text())
display(pd.DataFrame(meta['counts']).fillna(0).astype(int))
print('합성 문장: 부정·명시된 권한·대상·행위 속성 및 대조학습 / 공개 자료: 인젝션 분류·MITRE 문장 정렬 보조 학습')
pre = pd.read_csv(RUN / 'pretrain_history.csv')
display(pre[['epoch','train_loss','polarity_macro_f1','authority_macro_f1','target_macro_f1','pair_accuracy_mean','selection_score']].round(4))
display(pd.Series(json.loads((RUN / 'pretrain_selection.json').read_text())).to_frame('value'))
''')
md('## 보안 문장 테스트')
code('''print('처음 보는 합성 문장 틀·대상 이름 / 양쪽 후보에 같은 순서·패러프레이즈 변환 적용')
print('속성 분류와 문장쌍 순위 구별은 서로 다른 과제. 실제 스킬 정확도가 아님.')
display(pd.Series(json.loads((RUN / 'semantic_test.json').read_text())).to_frame('value'))
''')
md('## 스킬 추가 학습')
code('''print('direct_skill_training: 보안 문장 학습 없음 / security_pretrain_then_skill: 보안 문장 → 스킬 학습')
print('두 모델 모두 fastText 고정, 나머지 구조 전체 업데이트. 최대3epoch·같은 클래스 가중치·학습률.')
history = pd.read_csv(RUN / 'skill_validation_history.csv')
display(history[['arm','epoch','train_loss','macro_f1','recall','fpr','target_recall','target_fpr']].round(4))
display(pd.read_csv(RUN / 'training_audit.csv').round(6))
display(pd.read_csv(RUN / 'fixed_selections.csv').round(4))
''')
md('## 스킬 테스트')
code('''results = pd.read_csv(RUN / 'test_results.csv')
print('source-disjoint / seed42 / high_recall: 검증TPR95.6% 목표 임계값, default_0: logit0')
display(results[['model','policy','selected_epoch','macro_f1','recall','fpr','tp','fp']].round(4))
print('SVM 기본 탐지율 유지 + 오탐 감소 여부')
display(pd.read_csv(RUN / 'svm_goal_comparison.csv')[['model','policy','maintains_original_svm_recall','reduces_original_svm_fpr']])
''')
md('## 보안 사전학습 효과')
code('''print('동일 fastText 구조에서 사전학습 유무 비교 / 문서 층화paired bootstrap2000회 / 다중비교·패밀리 의존성 보정 없음')
display(pd.read_csv(RUN / 'paired_intervals.csv').round(4))
display(pd.read_csv(RUN / 'source_predictions.csv').round(4))
''')
md('## 범위')
code('''print('한 분할·한 seed의 탐색 결과. 이전에 확인한 테스트를 재사용했으며 독립 확증이 아님.')
print('과거 MiniLM 수치는 토큰화·청크 길이·학습 이력이 달라 단독 인코더 교체 효과 비교가 아님.')
print('권한은 문장에 적힌 주장 / 합성 문장은 전문가 검수 자연어 정답 데이터가 아님.')
print('검증 점수 재구성 최대 차이:', results.max_validation_score_delta.max())
display(pd.Series(json.loads((RUN / 'status.json').read_text())).to_frame('value'))
''')
cur=[];ns={}
def display(v):
 data={'text/plain':repr(v)}
 if hasattr(v,'_repr_html_'):data['text/html']=v._repr_html_()
 cur.append(dict(output_type='display_data',data=data,metadata={}))
ns['display']=display;k=0
for i,c in enumerate(cells):
 c['id']=f'fasttext-stage-{i}'
 if c['cell_type']!='code':continue
 k+=1;c['execution_count']=k;cur=c['outputs'];stream=io.StringIO()
 with contextlib.redirect_stdout(stream):exec(''.join(c['source']),ns)
 if stream.getvalue():cur.insert(0,dict(output_type='stream',name='stdout',text=stream.getvalue()))
nb=dict(cells=cells,metadata={'kernelspec':{'display_name':'Python 3','language':'python','name':'python3'},'language_info':{'name':'python','version':'3.12'}},nbformat=4,nbformat_minor=5)
(ROOT/'notebooks/16_fasttext_behavior_transfer.ipynb').write_text(json.dumps(nb,ensure_ascii=False,indent=1)+'\n');print('Notebook saved')
