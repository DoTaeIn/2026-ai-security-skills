"""Executed language diagnostics, not a causal intervention or retraining."""
from pathlib import Path
import os,json,io,contextlib
ROOT=Path(__file__).resolve().parents[2];os.chdir(ROOT);cells=[]
def md(s):cells.append(dict(cell_type='markdown',metadata={},source=[s+'\n']))
def code(s):cells.append(dict(cell_type='code',metadata={},execution_count=None,outputs=[],source=s.strip().splitlines(keepends=True)))
md('# ExData 언어별 성능');md('## 언어 구성')
code('''from pathlib import Path
import json
import pandas as pd
ROOT = Path.cwd()
if not (ROOT / 'data').exists(): ROOT = ROOT.parent
OUT = ROOT / 'experiments/exdata/runs/20261203_exdata_01/language_audit'
languages = pd.read_csv(OUT / 'document_languages.csv')
print('langid1.1.6 자동 주언어 추정 / 코드·frontmatter·URL·주석 제거 후 본문 표본')
print('영어 추정·기타 언어 추정·판별 불가. 혼합 언어와 코드 문서 감지 오류 가능.')
display(languages.loc[languages['split'].isin(['train','validation','test','external_eval'])]
    .groupby(['split','label','language_bucket']).size().to_frame('documents'))
''')
md('## 공식 테스트')
code('''rates = pd.read_csv(OUT / 'language_performance.csv')
print('기존 high_recall 정책의 저장된 예측 / 재학습·임계값 조정 없음')
display(rates.loc[rates['split'].eq('test')].round(4))
print('언어별 악성·정상 표본 수를 함께 확인. 소수의 비영어 악성만으로 다국어 탐지력을 일반화하지 않음.')
''')
md('## 외부 정상 후보')
code('''print('외부는 정상 약라벨 후보만 있으므로 fpr는 악성 판정률이며 독립 확인된 오탐률과 다름')
display(rates.loc[rates['split'].eq('external_eval')].drop(columns=['recall']).round(4))
''')
md('## 같은 출처')
code('''source = pd.read_csv(OUT / 'cohort_language_performance.csv')
display(source.loc[source.model.eq('minilm384')].round(4))
print('같은 출처에서도 내용·문서 길이·약라벨 품질 차이가 남아 있어 인과 효과로 해석하지 않음.')
''')
md('## 입력 미인식 토큰')
code('''token = pd.read_csv(OUT / 'tokenization_by_language.csv')
print('실제 MiniLM 선택 청크 입력에서 UNK 비율 / CLS·SEP·패딩 제외 / 겹친 토큰은 입력 횟수대로 계산')
display(token.loc[token.documents.ge(20)].round(4))
print('낮은 비영어 오탐이 곧 비영어 의미 이해를 뜻하지 않음. 언어·출처 단서를 쓸 가능성은 별도 검증 필요.')
''')
md('## 범위')
code('''print('현재 MiniLM·fastText는 영어 기반 모델, 보안 행동 합성 문장쌍도 영어.')
print('언어 자동 감지 결과는 검수된 언어 정답이 아님. 혼합 언어는 주언어 하나로 압축됨.')
print('언어만 바꾼 같은 의미의 원문·검수 번역문 쌍 비교는 아직 하지 않음.')
print('통계적 차이는 연관성. 출처·내용·길이·라벨 비율을 통제한 언어 효과의 크기는 미확정.')
display(pd.Series(json.loads((OUT / 'status.json').read_text())).to_frame('value'))
''')
cur=[];ns={}
def display(v):
 data={'text/plain':repr(v)}
 if hasattr(v,'_repr_html_'):data['text/html']=v._repr_html_()
 cur.append(dict(output_type='display_data',data=data,metadata={}))
ns['display']=display;k=0
for i,c in enumerate(cells):
 c['id']=f'exdata-language-{i}'
 if c['cell_type']!='code':continue
 k+=1;c['execution_count']=k;cur=c['outputs'];stream=io.StringIO()
 with contextlib.redirect_stdout(stream):exec(''.join(c['source']),ns)
 if stream.getvalue():cur.insert(0,dict(output_type='stream',name='stdout',text=stream.getvalue()))
nb=dict(cells=cells,metadata={'kernelspec':{'display_name':'Python 3','language':'python','name':'python3'},'language_info':{'name':'python','version':'3.12'}},nbformat=4,nbformat_minor=5)
(ROOT/'notebooks/18_exdata_language_analysis.ipynb').write_text(json.dumps(nb,ensure_ascii=False,indent=1)+'\n');print('Notebook saved')
