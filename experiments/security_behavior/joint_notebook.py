"""Notebook with executed outputs for encoder + MIL joint fine-tuning."""
from pathlib import Path
import json,os,io,contextlib
ROOT=Path(__file__).resolve().parents[2];os.chdir(ROOT);cells=[]
def md(s):cells.append(dict(cell_type='markdown',metadata={},source=[s+'\n']))
def code(s):cells.append(dict(cell_type='code',metadata={},execution_count=None,outputs=[],source=s.strip().splitlines(keepends=True)))
md('# 인코더 공동 미세조정');md('## 설정')
code('''from pathlib import Path
import json
import pandas as pd
ROOT = Path.cwd()
if not (ROOT / 'data').exists(): ROOT = ROOT.parent
HOME = ROOT / 'experiments/security_behavior'
RUN = HOME / 'runs/20261203_joint_01'
print('source-disjoint / seed42 / 기존과 같은128토큰·최대32청크 / 학습 문서 전부 사용')
print('기존 frozen MIL checkpoint에서 시작 → 인코더 모든 층과 문서 attention·분류기를 함께2epoch 학습')
print('128차원 방식은 행동 projection도 미세조정. 행동 속성 보조 head는 사용하지 않음.')
display(pd.DataFrame(json.loads((RUN / 'split_counts.json').read_text())).T)
plan = json.loads((RUN / 'plan.json').read_text())
display(pd.Series({k:plan[k] for k in ['epochs','microbatch_docs','effective_batch_docs','encoder_lr','document_projection_lr','selection']}).to_frame('value'))
''')
md('## 실제 인코더 업데이트')
code('''audit = pd.read_csv(RUN / 'encoder_update_audit.csv')
display(audit.round(6))
updates = pd.read_csv(RUN / 'layer_weight_updates.csv')
display(updates.pivot_table(index=['view','component'],columns='checkpoint',values='weight_update_l2').round(6))
print('선택epoch0은 초기 고정 모델을 fallback으로 선택한 경우. 최종epoch2는 별도로 기록.')
''')
md('## 검증')
code('''history = pd.read_csv(RUN / 'validation_history.csv')
display(history[['view','epoch','train_loss','macro_f1','recall','fpr','val_target_recall','val_target_fpr']].round(4))
print('검증에서TPR95.6% 목표의 FPR 최소 checkpoint 선택. test에서 선택하지 않음.')
display(pd.read_csv(RUN / 'fixed_selections.csv').round(4))
''')
md('## 테스트')
code('''results = pd.read_csv(RUN / 'test_results.csv')
print('high_recall: 검증에서 정한 임계값 / default_0: logit0 임계값')
print('테스트에서 실제TPR이95.6%를 유지하는지 별도 확인')
display(results[['view','checkpoint','selected_epoch','policy','macro_f1','recall','fpr','tp','fp']].round(4))
''')
md('## 고정 모델 대비')
code('''delta = pd.read_csv(RUN / 'joint_vs_frozen.csv')
display(delta.loc[delta.policy.eq('high_recall')].round(4))
print('기존 SVM 기본 설정의TP802/839와FP340/545를 동시에 개선:')
display(delta.loc[delta.maintains_original_svm_recall & delta.reduces_original_svm_fpr].round(4))
''')
md('## 일반 인코더와 보안 인코더')
code('''print('두 모델 모두 공동 미세조정 / 같은384차원 / 동일 검증 선택 정책')
print('차이: 보안 인코더 − 일반 인코더. 기존 MIL warm-start 이력도 달라 순수 초기화 단독 효과의 확증은 아님.')
display(pd.read_csv(RUN / 'security_vs_original_joint.csv').drop(columns='limits').round(4))
''')
md('## 학습 · 검증 간격')
code('''print('고정된 층화 학습 표본512개 / 모델 선택에 미사용 / validation·test는 기존 예측 재사용')
print('학습·검증 간격만으로 원인을 확정하지 않음. 검증은 알려진 출처, 테스트는 새로운 출처.')
print('구조 패밀리 ID가 있는 문서는 이 분할에서 악성 문서임. 패밀리 겹침은 과적합의 증명이 아닌 진단.')
display(pd.read_csv(RUN / 'family_overlap_diagnostic.csv').round(4))
if (RUN / 'overfit_diagnostic.csv').exists():
    display(pd.read_csv(RUN / 'overfit_diagnostic.csv').round(4))
else:
    print('학습 종료 후 진단 대기 중')
''')
md('## 신뢰구간')
code('''intervals = pd.read_csv(RUN / 'paired_intervals.csv')
print('문서 층화paired bootstrap2000회 / 다중비교·구조 패밀리 의존성 보정 없음')
display(intervals.loc[intervals.policy.eq('high_recall') & intervals.checkpoint.eq('validation_selected')].round(4))
''')
md('## 출처별 오탐')
code('''composition = pd.read_csv(RUN / 'source_label_composition.csv')
display(composition.loc[composition.label.eq(0), ['split','source_name','documents']])
source_errors = pd.read_csv(RUN / 'test_source_predictions.csv')
display(source_errors.round(4))
audit = json.loads((RUN / 'false_positive_audit.json').read_text())
print('학습 정상 최다 출처 비율:', round(audit['train']['largest_normal_source_fraction'], 4))
print('전체 정상 오탐률: 검증TPR 목표 임계값', round(audit['joint_normal_fpr_at_target'], 4),
      '/ 기본 임계값', round(audit['joint_normal_fpr_at_default'], 4))
print('출처와 판정의 결합에 대한 진단. 라벨 오류나 출처 형식의 인과 효과를 입증한 것은 아님.')
''')
md('## 범위')
code('''print('학습·검증 분할 전부 사용 / source-disjoint 한 분할·한 seed의 초기 실험')
print('각 표현의 기존 검증 선택 MIL을 warm-start했으므로 모든 조건이 같은 무작위 head 초기화 대조는 아님')
print('이전에 살펴본 test를 재사용한 후속 탐색 실험. 독립 확인 결과와 구분.')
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
 c['id']=f'joint-tune-{i}'
 if c['cell_type']!='code':continue
 k+=1;c['execution_count']=k;cur=c['outputs'];stream=io.StringIO()
 with contextlib.redirect_stdout(stream):exec(''.join(c['source']),ns)
 if stream.getvalue():cur.insert(0,dict(output_type='stream',name='stdout',text=stream.getvalue()))
nb=dict(cells=cells,metadata={'kernelspec':{'display_name':'Python 3','language':'python','name':'python3'},'language_info':{'name':'python','version':'3.12'}},nbformat=4,nbformat_minor=5)
(ROOT/'notebooks/14_joint_encoder_finetuning.ipynb').write_text(json.dumps(nb,ensure_ascii=False,indent=1)+'\n');print('Notebook saved')
