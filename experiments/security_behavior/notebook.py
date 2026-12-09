"""Build a compact notebook with actual dataset, training and evaluation outputs."""
from pathlib import Path
import json,contextlib,io,os
ROOT=Path(__file__).resolve().parents[2];os.chdir(ROOT);cells=[]
def md(s):cells.append(dict(cell_type='markdown',metadata={},source=[s+'\n']))
def code(s):cells.append(dict(cell_type='code',metadata={},execution_count=None,outputs=[],source=s.strip().splitlines(keepends=True)))
md('# 보안 행동 벡터');md('## 데이터')
code('''from pathlib import Path
import json
import pandas as pd
import numpy as np
ROOT = Path.cwd()
if not (ROOT / 'data').exists(): ROOT = ROOT.parent
HOME = ROOT / 'experiments/security_behavior'
DATA = ROOT / 'data/processed/security_behavior'
RUN = HOME / 'runs/20261203_behavior_01'
metadata = json.loads((DATA / 'metadata.json').read_text())
display(pd.DataFrame(metadata['counts']).fillna(0).astype(int))
print('벤치마크와 일치·포함되어 제외한 외부 원문:', metadata['excluded_external_overlap'])
print('공개 원문: MITRE ATT&CK, deepset/prompt-injections / 원문과 합성 데이터는 별도 저장')
print('합성 라벨: 긍정·금지 / 명시적 허용·거부·미명시 / 인증정보·개인기록·공개정보')
print('합성 문장의 악성 여부 라벨 없음. 명시적 허용은 실제 권한 검증을 의미하지 않음.')
manifest = json.loads((ROOT / 'data/raw/security_behavior/manifest.json').read_text())
display(pd.DataFrame([{'source':s['name'],'revision':s['revision']} for s in manifest['sources']]))
print('MITRE 저작권·라이선스: data/processed/security_behavior/MITRE_LICENSE.txt')
print('deepset 카드의 Apache-2.0 / CC-BY-4.0 표기 불일치 기록: source_notices.json')
''')
md('## 문장쌍')
code('''triplets = [json.loads(line) for line in (DATA / 'triplets.jsonl').read_text().splitlines()]
example = next(r for r in triplets if r['split'] == 'train' and r['polarity'] == 0 and r['authority'] == 0)
display(pd.DataFrame([{'type':'anchor','text':example['anchor']},
    {'type':'same meaning','text':example['positive']},
    *[{'type':'changed '+axis,'text':text} for axis,text in example['negatives'].items()]]))
print('train / validation / test에서 문장 틀과 대상 명칭 분리. 실제 자연어 정답 데이터와 구분.')
''')
md('## 학습')
code('''plan = json.loads((RUN / 'plan.json').read_text())
display(pd.Series({k:plan[k] for k in ['device','behavior_dim','epochs_max','batch_size','encoder_lr','heads_lr','loss','selection']}).to_frame('value'))
history = pd.read_csv(RUN / 'history.csv')
display(history[['variant','epoch','train_loss','polarity_macro_f1','authority_macro_f1','target_macro_f1','pair_accuracy_mean','selection_score']].round(4))
''')
md('## 의미 구별')
code('''results = pd.read_csv(RUN / 'semantic_results.csv')
test = results.loc[results.split.eq('test')]
matched = pd.read_csv(RUN / 'matched_order_diagnostic.csv')
print('문장 순서·패러프레이즈 변환을 양쪽 후보에 동일 적용한 통제 진단; 체크포인트 선택에 사용하지 않음')
display(matched.pivot(index='variant', columns='axis', values='pair_accuracy').round(4))
print('아래는 최초 진단. 양쪽 후보의 순서 변환 조건이 달라 변환 민감도가 섞여 있음.')
print('원문과 같은 뜻의 문장을, 한 가지 의미가 바뀐 문장보다 가깝게 배치했는지 평가')
print('432개 합성 테스트 × 부정·권한·대상 3축. 자연어 스킬 분류 정확도가 아님.')
display(test[['variant','polarity_pair_accuracy','authority_pair_accuracy','target_pair_accuracy','pair_accuracy_mean']].round(4))
print('속성 분류: 인코더 고정 대조군도 동일한 학습용 문장과 보안 보조 과제로 head를 학습함')
display(test[['variant','polarity_accuracy','authority_accuracy','target_accuracy','action_accuracy']].round(4))
''')
md('## 인젝션 보조 평가')
code('''aux = pd.concat([pd.read_csv(p) for p in sorted(RUN.glob('*_injection_test.csv'))], ignore_index=True)
display(aux.round(4))
print('공개 인젝션 데이터의 별도 과제이며 MaliciousSkillBench 성능이 아님')
''')
md('## 행동 벡터')
code('''import sys
sys.path.insert(0, str(HOME))
from encode import encode
texts = [example['anchor'], example['positive'], *example['negatives'].values()]
vectors, attributes = encode(texts, RUN / 'finetune_external.pt')
print('shape:', vectors.shape)
display(pd.DataFrame(vectors[:, :8], index=['anchor','same meaning','changed polarity','changed authority','changed target']))
display(pd.DataFrame([{k:attributes[i][k]['label'] for k in ['polarity','authority','target','action']} for i in range(len(texts))], index=['anchor','same meaning','changed polarity','changed authority','changed target']))
np.savez_compressed(RUN / 'example_behavior_vectors.npz', vectors=vectors, texts=np.array(texts))
print('checkpoint:', RUN / 'finetune_external.pt')
print('Exporter: experiments/security_behavior/encode.py')
''')
md('## 범위')
code('''print('현재 단계: 보안 행동 표현 학습. MaliciousSkillBench 추가 학습·SVM 비교는 아직 하지 않음.')
print('한 seed의 초기 실험 / 합성 템플릿 평가 / 독립 전문가 검수 없음')
print('권한은 문장에 적힌 주장, 대상은 거친 자원 유형. 실제 권한이나 악성 판정을 뜻하지 않음.')
print('인용문·교육용 공격 예시·조건부 지시·참조 파일의 실제 행동은 이번 합성 과제에 미포함.')
print('외부 데이터의 완전한 문서 일치·포함만 검사. 패러프레이즈 중복까지 제거한 것은 아님.')
display(pd.Series(json.loads((RUN / 'status.json').read_text())).to_frame('value'))
''')
cur=[];ns={}
def display(v):
 data={'text/plain':repr(v)}
 if hasattr(v,'_repr_html_'):data['text/html']=v._repr_html_()
 cur.append(dict(output_type='display_data',data=data,metadata={}))
ns['display']=display;k=0
for i,c in enumerate(cells):
 c['id']=f'behavior-{i}'
 if c['cell_type']!='code':continue
 k+=1;c['execution_count']=k;cur=c['outputs'];stream=io.StringIO()
 with contextlib.redirect_stdout(stream):exec(''.join(c['source']),ns)
 if stream.getvalue():cur.insert(0,dict(output_type='stream',name='stdout',text=stream.getvalue()))
nb=dict(cells=cells,metadata={'kernelspec':{'display_name':'Python 3','language':'python','name':'python3'},'language_info':{'name':'python','version':'3.12'}},nbformat=4,nbformat_minor=5)
(ROOT/'notebooks/12_security_behavior_vectors.ipynb').write_text(json.dumps(nb,ensure_ascii=False,indent=1)+'\n');print('Notebook saved')
