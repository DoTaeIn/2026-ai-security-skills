# MaliciousSkillBench 정상 학습 2,500건 보강판

[v3 목록](manifest.csv)은 v2의 학습 정상 1,890건에 정상 후보 610건을 추가한다. 학습 정상은 총 2,500건이며 악성은 공식 학습 5,992건이다. v2의 모든 기존 ID와 분할 역할을 보존했다. [입력 해시와 중복 감사](audit.json)

| 분할 | 정상 | 악성 |
|---|---:|---:|
| 학습 | 2,500 | 5,992 |
| 개발 검증 | 244 | 666 |
| 시험 | 695 | 839 |

추가 610건은 기존 GitSkills 수집분에서 가져왔다. Google 계열, Adobe, AWS와 기존 보강 수집에 등장한 출판자를 제외했고 저장소 소유자별로 한 건을 골랐다. 원문 SHA-256과 Git blob SHA-1을 검증했다. 원본 벤치마크, 신규 검토 후보 및 과거 평가에 사용한 원문과 정확·정규화·엄격한 준중복을 대조했다. 과거 영어판 검증·시험·외부 평가와 연결된 ID, 문서 그룹, 기록된 소유자를 제외했다. 공식 원본에는 원출판자 메타데이터가 일부 빠져 있고, 번역·의역과 계열 연결이 탐지 기준을 벗어날 수 있다.

| 새 행의 `cohort` | 수 | 정상 근거 |
|---|---:|---|
| `legacy_curated_normal` | 65 | 기존 프로젝트의 문서별 정적 검토와 원본 Git 커밋 |
| `legacy_weak_static_normal` | 545 | 자동 정적 선별, 고정 GitSkills 미러 리비전과 파일 바이트 지문 |

545건의 규칙 기반 약라벨에는 개별 원본 Git 커밋, 문서 단위 라이선스 검토, 독립 검토자 두 명의 판정이 확인되지 않았다. 저장소 SPDX 기록을 보존했다. 이 버전의 실험은 해당 약라벨을 포함한다.

각 행의 Parquet 경로는 프로젝트의 `data/` 기준이다. ID와 본문 컬럼 처리 방식은 [v1 사용법](../combined_v1/README.md)과 같다.

```sh
.venv-skillgate/bin/python experiments/msb_extension/expand_normal_training.py data/MaliciousSkillBenchExtension/combined_v3
.venv-skillgate/bin/python experiments/msb_extension/train_weight_comparison.py data/MaliciousSkillBenchExtension/combined_v3/manifest.csv '03_실험과_결과/MaliciousSkillBench_normal_balance_v3'
```
