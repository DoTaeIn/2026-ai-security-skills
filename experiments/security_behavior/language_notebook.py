"""Executed language/FPR audit, without model retraining."""
from pathlib import Path
import json,os,io,contextlib
ROOT=Path(__file__).resolve().parents[2];os.chdir(ROOT);cells=[]
def md(s):cells.append(dict(cell_type='markdown',metadata={},source=[s+'\n']))
def code(s):cells.append(dict(cell_type='code',metadata={},execution_count=None,outputs=[],source=s.strip().splitlines(keepends=True)))
md('# 언어 · 정상 오탐');md('## 언어 구성')
code('''from pathlib import Path
import pandas as pd
import json
ROOT = Path.cwd()
if not (ROOT / 'data').exists(): ROOT = ROOT.parent
OUT = ROOT / 'experiments/security_behavior/runs/20261203_joint_01/language_audit'
languages = pd.read_csv(OUT / 'document_languages.csv')
print('langid1.1.6 자동 추정 / 코드·frontmatter·URL·주석 제거 후 본문 최대4000자 표본')
print('en_estimated: 영어 추정 / other_estimated: 그 외 추정 / undetermined: 본문 글자80개 미만')
print('혼합 언어를 단일 언어로 오판할 수 있음. 언어 라벨·확률은 검수된 정답이 아님.')
display(languages.loc[languages['split'].isin(['train','validation','test'])]
        .groupby(['split','label','language_bucket']).size().to_frame('documents'))
''')
md('## 정상 테스트')
code('''summary = pd.read_csv(OUT / 'normal_language_fpr.csv')
display(summary.round(4))
display(pd.read_csv(OUT / 'normal_detected_language_fpr.csv').round(4))
print('영어 추정 문서에 속한 오탐 비율:', round(291 / 301, 4))
''')
md('## 같은 출처 비교')
code('''display(pd.read_csv(OUT / 'normal_source_language_fpr.csv').round(4))
print('자동 비영어 추정 표본10개로 언어 효과를 일반화하지 않음. 출처·내용·길이 차이도 있음.')
''')
md('## 확인 범위')
code('''print('현재 인코더 모델 카드 언어: en')
print('https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2')
print('현재 보안 사전학습 합성 문장쌍도 영어.')
print('모델 재학습·임계값 조정 없음. 기존 테스트 결과의 후속 분석.')
print('언어만 바꾼 동일 의미 문서쌍 평가나 다국어 인코더 대조 실험은 하지 않음.')
print('원문과 정리된 본문의 감지 언어 불일치:', int(languages.raw_prose_language_disagree.sum()))
''')
cur=[];ns={}
def display(v):cur.append(dict(output_type='display_data',data={'text/plain':repr(v),'text/html':v._repr_html_()},metadata={}))
ns['display']=display;k=0
for i,c in enumerate(cells):
 c['id']=f'language-audit-{i}'
 if c['cell_type']!='code':continue
 k+=1;c['execution_count']=k;cur=c['outputs'];stream=io.StringIO()
 with contextlib.redirect_stdout(stream):exec(''.join(c['source']),ns)
 if stream.getvalue():cur.insert(0,dict(output_type='stream',name='stdout',text=stream.getvalue()))
nb=dict(cells=cells,metadata={'kernelspec':{'display_name':'Python 3','language':'python','name':'python3'},'language_info':{'name':'python','version':'3.12'}},nbformat=4,nbformat_minor=5)
(ROOT/'notebooks/15_language_false_positives.ipynb').write_text(json.dumps(nb,ensure_ascii=False,indent=1)+'\n');print('Notebook saved')
