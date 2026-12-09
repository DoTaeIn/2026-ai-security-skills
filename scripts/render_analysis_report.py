"""Build a standalone Korean EDA report from aggregate statistics only."""
from pathlib import Path
import base64,html,json
ROOT=Path(__file__).resolve().parents[1];OUT=ROOT/'outputs/dataset_analysis'
s=json.loads((OUT/'summary.json').read_text())
def table(rows):
 return '<table>'+''.join('<tr>'+''.join(f'<td>{html.escape(str(v))}</td>' for v in row)+'</tr>' for row in rows)+'</table>'
def pic(name):
 return '<img src="data:image/png;base64,'+base64.b64encode((OUT/name).read_bytes()).decode()+'">'
top=s['attacks'][0]; pure=[r for r in s['sources'] if r['malicious']==0 or r['benign']==0]
body=f'''<h1>악성 스킬 데이터셋 기본 분석</h1><p class="sub">MaliciousSkillBench · 2026년 11월 26일 · 정적 데이터 탐색</p>
<p>총 <b>{s['total']:,}개</b> 문서를 직접 읽어 분석했다. 정상은 <b>{s['benign']:,}개</b>, 악성은 <b>{s['malicious']:,}개 ({s['malicious_pct']:.2f}%)</b>다. 수치는 벤치마크의 구성이며 실제 스킬 생태계의 악성 발생률을 뜻하지 않는다.</p>
<h2>1 정상과 악성 비율</h2>{pic('class_balance.png')}<p>모두 악성이라고 예측해도 정확도가 {s['malicious_pct']:.2f}%다. 탐지 실험에서는 Macro-F1, 악성 recall, 정상 오탐률을 함께 보고해야 한다.</p>
<h2>2 공격 유형과 복합 공격</h2><p>공격 유형이 있는 악성 문서는 {s['attack_mapped']:,}개 ({s['attack_mapping_pct']:.2f}%)다. 나머지 {s['attack_unmapped']:,}개는 유형 미매핑이며 공격이 없다는 뜻이 아니다. 아래 유형은 다중 라벨이므로 비율 합계가 100%를 넘을 수 있다.</p>{pic('attack_categories.png')}
{table([['공격 유형','문서 수','유형 매핑 악성 중 비율']]+[[r['category'],f"{r['count']:,}",f"{r['pct_mapped_malicious']:.2f}%"] for r in s['attacks']])}
<p>가장 많이 표기된 유형은 {html.escape(top['category'])}다. 공격 유형이 2개 이상인 문서는 {s['multi_attack_mapped']:,}개로, 유형 매핑 악성 중 {100*s['multi_attack_mapped']/s['attack_mapped']:.2f}%다.</p>
<h3>자주 함께 표기된 공격 유형</h3>{table([['유형 A','유형 B','동시 표기 수']]+[[r['a'],r['b'],r['count']] for r in s['top_pairs'][:5]])}<p>동시 출현은 같은 문서에 라벨이 존재한다는 뜻이다. 공격 실행 순서나 인과관계를 의미하지 않으며, 빈도 높은 유형끼리 자연히 함께 나타날 가능성도 있다.</p>
<p>코드 실행·전달 유형 3,320개 중 2,689개(80.99%)는 대표 출처가 SkillTrustBench다. 이 유형의 높은 빈도를 실제 환경 전체의 빈도로 일반화하지 않는다.</p><h2>3 출처에 따른 구성 차이</h2>{pic('source_composition.png')}
{table([['대표 출처','전체','악성','정상','유형 매핑 악성']]+[[r['source_name'],r['total'],r['malicious'],r['benign'],r['attack_mapped']] for r in s['sources']])}
<p>대표 출처 {len(s['sources'])}개 중 {len(pure)}개는 한쪽 클래스만 포함한다. 모델이 위험 행동 대신 출처의 문체나 템플릿을 단서로 사용할 가능성이 있다. source_id는 대표 출처 기준이고, source_ids에 여러 출처가 있는 문서는 {s['multi_source_records']:,}개다. 이 표는 각 원 출처 전체의 위험도를 비교하는 자료가 아니다.</p>
<h2>4 문서 길이와 데이터 품질</h2>{pic('text_lengths.png')}
{table([['클래스','중앙값 문자 수','95백분위','최대 문자 수','5만 문자 초과']]+[[r['label'],f"{r['median_chars']:,.0f}",f"{r['p95_chars']:,.0f}",f"{r['max_chars']:,}",r['over_50000_chars']] for r in s['lengths']])}
<p>길이는 문자 수이며 토큰 수와 다르다. 긴 입력을 단순 절단하면 일부 내용을 보지 못하므로, 실행 전 검토 실험에서 검토 범위와 길이별 결과를 기록한다. 이 분석만으로 악성 구문의 실제 위치는 알 수 없다.</p>
<p>대체 public_skill_text는 {s['sanitized']}개다. 그러나 text_redacted=true는 {s['text_redacted_flag']}개로, 그중 537개에는 skill_text도 존재한다. 데이터 카드의 설명과 플래그 값이 일치하지 않으므로 플래그만으로 542개를 제거하거나 모두 대체본으로 해석하면 안 된다. 의미는 원 제공자 확인이 필요하다.</p><p> exact_hash 기준 중복 행은 {s['exact_hash_duplicate_rows']}개, normalized_hash 기준은 {s['normalized_hash_duplicate_rows']}개다. 악성 샘플의 고유 structural_family_id는 {s['malicious_families']:,}개이고 최대 family 크기는 {s['largest_family']}개다. 해시 중복이 없어도 구조적으로 유사한 문서는 존재할 수 있다.</p>
<h2>5 발표로 연결할 인사이트</h2>
<p><b>관찰과 가설을 구분한다.</b> 출처와 클래스가 결합되어 있다는 관찰은 출처 편향 가능성을 제기한다. 길이의 편차는 긴 문서 검토 누락 가능성을 제기한다. 어느 쪽도 실제 탐지 실패나 공격 성공을 입증한 결과는 아니다.</p>
<ul><li><b>유형별 검토 효과</b> — 기본 실행, LLM 자체 검토, 제안 탐지기 활용 조건을 비교한다. 많이 표기된 유형뿐 아니라 적은 유형에서도 실행 가능한 사례를 선정한다.</li><li><b>복합 위험에 대한 이해</b> — 단일 유형과 복수 유형 샘플에서 검토 효과 차이를 측정한다. 유형 미매핑 샘플도 별도 집단으로 남긴다.</li><li><b>출처에 대한 일반화</b> — 공식 Source-Disjoint와 Malicious-Structural-Disjoint 분할로, 익숙한 템플릿에만 반응하는지 확인한다.</li><li><b>안전성과 사용성의 균형</b> — 공격 성공률 감소와 함께 정상 작업 성공률, 정상 차단률, 검토 시간을 측정한다. 실험 결과를 비교 그래프와 사례 리포트로 제시한다.</li></ul>
<p>사회적 효과는 아직 기대 효과다. 정적 라벨만으로 실제 피해 감소를 주장할 수 없다. 실행 평가에는 격리 환경, 모의 도구, 사례별 성공 조건이 필요하다. Hugging Face 자료는 정적 텍스트와 메타데이터이며 실제 스킬 패키지 전체는 별도 자료다.</p>
<h2>재현 방법과 범위</h2><p>scripts/analyze_dataset.py를 실행한 후 scripts/render_analysis_report.py를 실행한다. Python 의존성은 requirements-analysis.txt에 기록했다. 모든 값은 primary.parquet을 기준으로 집계했으며 split 표는 공식 manifest를 benchmark_id로 연결했다. 학습에 사용하려면 테스트 분포를 보고 특징이나 임계값을 조정하지 말고 train 범위에서 분석을 재실행한다.</p><p>스냅샷 revision <code>{s['repository_revision']}</code></p><p><a href="https://huggingface.co/datasets/ProtectSkills/MaliciousSkillBench">데이터셋 및 정의 출처</a> · outputs/dataset_analysis의 CSV와 summary.json에 집계값 저장</p>'''
css='body{max-width:1060px;margin:48px auto;padding:0 28px;font:16px/1.75 -apple-system,BlinkMacSystemFont,sans-serif;color:#203039;background:#fff}h1{font-size:36px;letter-spacing:-1px}h2{margin-top:56px;font-size:25px}h3{margin-top:30px}.sub{color:#637985}img{display:block;width:100%;max-width:950px;margin:25px auto}table{border-collapse:collapse;width:100%;font-size:14px;margin:24px 0}td{border:1px solid #d8e2e5;padding:10px 12px}tr:first-child{background:#e5f2f0;font-weight:600}tr:nth-child(even){background:#f7fafb}li{margin:12px 0}code{font-size:12px;word-break:break-all}a{color:#087f77}@media print{body{margin:0;font-size:11pt}h2{break-after:avoid}img,table{break-inside:avoid}}'
(OUT/'report.html').write_text('<!doctype html><html lang="ko"><meta charset="utf-8"><title>악성 스킬 데이터 분석</title><style>'+css+'</style><body>'+body+'</body></html>')
print(OUT/'report.html')
