"""Executed concise ExData comparison notebook; does not rerun model training."""
from pathlib import Path
import json,io,contextlib,os
ROOT=Path(__file__).resolve().parents[2];os.chdir(ROOT);cells=[]
def md(s):cells.append(dict(cell_type='markdown',metadata={},source=[s+'\n']))
def code(s):cells.append(dict(cell_type='code',metadata={},execution_count=None,outputs=[],source=s.strip().splitlines(keepends=True)))
md('# ExData 모델 비교');md('## 데이터 · 분할')
code('''from pathlib import Path
import json
import pandas as pd
ROOT = Path.cwd()
if not (ROOT / 'data').exists(): ROOT = ROOT.parent
RUN = ROOT / 'experiments/exdata/runs/20261203_exdata_01'
CACHE = ROOT / 'experiments/exdata/cache/20261203_inputs'
prep = json.loads((RUN / 'preparation_summary.json').read_text())
display(pd.DataFrame(prep['counts']).pivot(index='split', columns='label', values='n').fillna(0).astype(int))
display(pd.Series(prep['exclusions']).to_frame('documents'))
print('소유자·패밀리·동일본문·엄격한 근접중복 그룹을 분할 사이에 겹치지 않게 구성')
print('기존 test·external_eval 잠금 유지 / 기존 train+validation 후보에서 새 그룹별 검증 약10% 분리')
print('정상 추가분은 대부분 자동 정적 약라벨이며 모두 독립 검수된 정상이라고 간주하지 않음')
print('끊어진 existing.parquet 링크 대신 보관 원본 data/raw/MaliciousSkillBench/primary.parquet을 ID·라벨 대조 후 읽음')
''')
md('## 모델 · 학습')
code('''plan = json.loads((RUN / 'training_plan.json').read_text())
print('fastText: 고정300차원 → 직접 만든 Transformer2층 → 토큰·청크 attention → 분류')
print('MiniLM: 보안 사전학습 인코더384차원 → 문서 Transformer·attention → 분류; 인코더도 업데이트')
print('두 모델 모두 보안 행동 사전학습 체크포인트에서 새로 시작. 이전 스킬 학습 가중치 사용 안 함.')
print('동일 최종 분류 head 초기값 / 같은 분할·2epochs·클래스 가중 BCE / seed42')
display(pd.read_csv(RUN / 'training_audit.csv').round(5))
display(pd.read_csv(RUN / 'fixed_selections.csv').round(4))
''')
md('## 입력 포함률')
code('''coverage = pd.read_csv(CACHE / 'coverage.csv')
display(coverage.groupby('split')[['ft_used_chunks','ft_token_coverage','minilm_used_chunks','minilm_token_coverage']].mean().round(4))
print('각 토크나이저가 다름: fastText512토큰, MiniLM128토큰 / 최대16청크 / 원문100000자 상한')
print('원문 글자수 상한에 걸린 문서:', int((coverage.char_input_fraction < 1).sum()))
print('포함률 차이가 있는 시스템 비교이며 순수 인코더 교체만의 효과는 아님')
''')
md('## 검증')
code('''history = pd.read_csv(RUN / 'validation_history.csv')
display(history[['model','epoch','train_loss','macro_f1','recall','fpr','target_recall','target_fpr']].round(4))
print('검증TPR95.6% 목표에서 FPR 최소 checkpoint·임계값 선택. test에서 재선택하지 않음.')
display(pd.Series(json.loads((RUN / 'svm_validation.json').read_text())['target_metrics']).to_frame('same-data SVM validation'))
''')
md('## 기존 공식 테스트')
code('''results = pd.read_csv(RUN / 'evaluation_results.csv')
print('high_recall: 검증에서 정한 임계값 / default_0: 기본 logit·margin0 임계값')
display(results.loc[results['split'].eq('test'),
    ['model','policy','n','macro_f1','recall','fpr','tp','fp']].round(4))
''')
md('## 새 외부 정상 후보')
code('''print('외부 평가에는 악성 예시가 없어 recall·MacroF1은 계산하지 않음.')
print('fpr 열은 정상 약라벨 후보를 악성으로 예측한 비율. 독립 확인된 진짜 오탐률과 구분.')
display(results.loc[results['split'].eq('external_eval'),
    ['model','policy','n','fpr','tn','fp']].round(4))
''')
md('## 전체 평가 합산')
code('''print('정상 약라벨 외부 자료와 기존 공식 자료를 합친 기술통계. 클래스·출처 비중이 다른 점에 유의.')
display(results.loc[results['split'].eq('pooled_holdout'),
    ['model','policy','n','macro_f1','recall','fpr','tp','fp']].round(4))
''')
md('## 그룹 신뢰구간')
code('''intervals = pd.read_csv(RUN / 'cluster_paired_intervals.csv')
print('동일 소유자·패밀리·중복 그룹을 함께 재표집하는 paired bootstrap1500회')
print('한 seed / 점별 구간 / 다중비교 보정 없음')
display(intervals.loc[intervals.comparison.eq('minilm384_minus_fasttext_original')]
    .drop(columns='method').round(4))
''')
md('## 출처별 결과')
code('''source = pd.read_csv(RUN / 'source_predictions.csv')
display(source.loc[source.policy.eq('high_recall') & ~source['split'].eq('pooled_holdout')].round(4))
print('검증 점수 재구성 최대 차이:', results.max_validation_score_delta.max())
print('기존 공식 test는 과거에 확인한 자료. 새로운 독립 확증 실험으로 해석하지 않음.')
display(pd.Series(json.loads((RUN / 'training_status.json').read_text())).to_frame('value'))
''')
cur=[];ns={}
def display(v):
 data={'text/plain':repr(v)}
 if hasattr(v,'_repr_html_'):data['text/html']=v._repr_html_()
 cur.append(dict(output_type='display_data',data=data,metadata={}))
ns['display']=display;k=0
for i,c in enumerate(cells):
 c['id']=f'exdata-compare-{i}'
 if c['cell_type']!='code':continue
 k+=1;c['execution_count']=k;cur=c['outputs'];stream=io.StringIO()
 with contextlib.redirect_stdout(stream):exec(''.join(c['source']),ns)
 if stream.getvalue():cur.insert(0,dict(output_type='stream',name='stdout',text=stream.getvalue()))
nb=dict(cells=cells,metadata={'kernelspec':{'display_name':'Python 3','language':'python','name':'python3'},'language_info':{'name':'python','version':'3.12'}},nbformat=4,nbformat_minor=5)
(ROOT/'notebooks/17_exdata_model_comparison.ipynb').write_text(json.dumps(nb,ensure_ascii=False,indent=1)+'\n');print('Notebook saved')
