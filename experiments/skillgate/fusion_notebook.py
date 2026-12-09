"""Render saved fusion results as a short executed notebook."""
from pathlib import Path
import json,io,contextlib,os
ROOT=Path(__file__).resolve().parents[2];os.chdir(ROOT);cells=[]
def md(s):cells.append(dict(cell_type='markdown',metadata={},source=[s+'\n']))
def code(s):cells.append(dict(cell_type='code',metadata={},execution_count=None,outputs=[],source=s.strip().splitlines(keepends=True)))
md('# SVM + MIL');md('## 설정')
code('''from pathlib import Path
import json
import pandas as pd
ROOT = Path.cwd()
if not (ROOT / 'data').exists(): ROOT = ROOT.parent
HOME = ROOT / 'experiments/skillgate'
RUN = Path(json.loads((HOME / 'latest_run.json').read_text())['run'])
OUT = RUN / 'svm_mil_fusion_20261203'
print('기존 모델 고정 / validation 50%로 점수 보정·결합 학습, 나머지 50%로 비율·임계값 선택')
print('목표: 선택용 validation에서 max(95.6%, SVM 기본 탐지율)를 만족하며 정상 FPR 최소화')
print('weighted: 보정된 SVM·MIL 확률 가중합 / stacking: 두 점수 → 작은 로지스틱 분류기')
print('기존에 확인한 test의 후속 탐색 실험이며 새로운 독립 검증이 아님')
display(pd.Series(json.loads((OUT / 'status.json').read_text())).to_frame('value'))
''')
md('## 검증 선택')
code('''selection = pd.read_csv(OUT / 'validation_selections.csv')
display(selection[['protocol','seed','method','mil_model','mil_weight','target_recall','recall','fpr']].round(4))
''')
md('## 출처가 다른 테스트')
code('''results = pd.read_csv(OUT / 'test_results.csv')
source = results.loc[results.protocol.eq('source_disjoint')]
display(source[['seed','method','mil_weight','macro_f1','recall','fpr','tp','fp',
                'maintains_original_svm_recall','reduces_original_svm_fpr']].round(4))
print('기존 SVM 탐지율 이상 + 기존 SVM 오탐률 미만인 결합:')
display(source.loc[source.method.isin(['weighted','stacking']) &
    source.maintains_original_svm_recall & source.reduces_original_svm_fpr])
''')
md('## 전체 분할')
code('''print('동일 테스트 문서를 세 seed에서 평가한 결과. 독립 데이터셋 세 개가 아님')
display(results.groupby(['protocol','method'])[['macro_f1','recall','fpr']].agg(['mean','std']).round(4))
''')
md('## SVM 대비 변화')
code('''print('변화량: 결합 − SVM / FPR 음수는 오탐 감소, TPR 음수는 악성 탐지 감소')
cols = ['seed','method','recall_change_vs_original_svm','fpr_change_vs_original_svm']
display(source.loc[source.method.isin(['weighted','stacking','SVM_same_selection']), cols].round(4))
intervals = pd.read_csv(OUT / 'paired_intervals.csv')
print('문서 층화 paired bootstrap 2,000회 / 다중비교·구조 패밀리 의존성 보정 없음')
display(intervals.loc[intervals.protocol.eq('source_disjoint')].drop(columns='bootstrap').round(4))
''')
md('## 대조군')
code('''print('SVM_same_selection: 결합과 동일한 선택용 validation에서 SVM 임계값만 조정')
print('OR: 하나라도 악성이면 악성 → SVM의 탐지를 보존하지만 정상 오탐을 줄일 수 없음')
print('AND: 둘 다 악성이어야 악성 → 오탐 감소와 악성 미탐 증가 가능')
display(source.loc[source.method.isin(['SVM_original','OR_control','AND_control']),
                   ['seed','method','tp','fp','recall','fpr']].round(4))
''')
cur=[];ns={}
def display(v):cur.append(dict(output_type='display_data',data={'text/plain':repr(v),'text/html':v._repr_html_()},metadata={}))
ns['display']=display;k=0
for i,c in enumerate(cells):
 c['id']=f'fusion-{i}'
 if c['cell_type']!='code':continue
 k+=1;c['execution_count']=k;cur=c['outputs'];stream=io.StringIO()
 with contextlib.redirect_stdout(stream):exec(''.join(c['source']),ns)
 if stream.getvalue():cur.insert(0,dict(output_type='stream',name='stdout',text=stream.getvalue()))
nb=dict(cells=cells,metadata={'kernelspec':{'display_name':'Python 3','language':'python','name':'python3'},'language_info':{'name':'python','version':'3.12'}},nbformat=4,nbformat_minor=5)
(ROOT/'notebooks/11_svm_mil_fusion.ipynb').write_text(json.dumps(nb,ensure_ascii=False,indent=1)+'\n')
print('Notebook saved')
