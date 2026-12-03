# SkillGate50000English

이 데이터셋은 SkillGate 50,000건의 `benchmark_id`, 라벨, 출처, 학습·검증·평가 분할을 유지한 영어 번역판입니다. `summary.json`에서 실제 제공되는 영어 본문 수와 상태별 집계를 확인할 수 있습니다.

| 본문 상태 | 건수 |
| --- | ---: |
| 기존 영어 우세 원문 | 44,931 |
| 재검토로 확인한 영어 원문 | 29 |
| 새 영어 번역 완료 | 4,426 |
| 부분 번역, 추가 검토 필요 | 0 |
| 번역 제외 보안 사례 | 614 |
| 총계 | 50,000 |

| 파일 | 내용 |
| --- | --- |
| `index.parquet` | 50,000행과 번역 상태, 원본 및 영어 본문의 위치 |
| `translations.parquet` | 새 영어 번역 본문과 출처 언어, 원문 및 번역 SHA-256, 번역 모델, 검토 상태 |
| `translation_status.csv` | 문서별 번역 상태와 분할을 확인할 수 있는 표 |
| `malicious_english_summaries.csv` | 악성 라벨 사례 614건의 영어 설명, 행동·영향 범주, 벤치마크 근거 유형 |
| `summary.json` | 원문 언어별 번역 결과와 건수 |

`english_complete=true`인 49,386건은 영어 우세 원문이 있거나 번역 검사를 통과한 행입니다. `english_parquet`, `english_row_0_indexed`, `english_text_column`을 사용해 영어 본문을 읽습니다. 파일 경로는 프로젝트 루트 기준이고 행 번호는 0부터 시작합니다. `original_english`와 `english_verified`는 기존 Parquet의 원문을 연결합니다.

`restricted_security_content`는 기존 악성 라벨이 있는 비영어·혼합·판별 유보 행 614건입니다. 이전에는 이미 영어 본문이 있는 139건에 `partial_translation_review`가 붙어 있었습니다. 원문을 대조해 남은 비영어 설명과 의미가 어긋난 번역을 수정하고, 이름과 식별자 등 언어 감지기가 잘못 표시한 구간을 확인했습니다. 부분 번역과 처리 대기는 각각 0건입니다.

악성 사례 영어 설명은 기존 벤치마크 메타데이터를 바탕으로 작성했습니다. `benchmark_id`로 통합 인덱스와 연결합니다. 행동 범주는 522건, 영향 범주는 38건에 기록돼 있습니다. 빈 범주 필드는 벤치마크에서 해당 정보가 제공되지 않은 경우입니다. 영어 설명은 `english_summary`에 있으며, 영어 본문 완료 건수는 49,386건입니다.

GPT‑6.1 Terra·Sol 에이전트 12개가 번역 배치를 나눠 맡았고, 추가 Terra 에이전트가 보안 단서로 보류된 문서를 검토했습니다. 대량 처리에는 Argos와 NLLB-200을, 일부 번역과 불확실 사례 보정에는 ChatGPT 에이전트를 사용했습니다. 번역 대상은 일반 설명문, 제목, 목록 및 표입니다. 펜스 코드, 인라인 코드, 명령 구문, 링크 주소와 파일 경로를 보호했습니다. 원문 그대로 유지한 코드 블록에는 비영어 주석이나 예시가 포함될 수 있습니다. 검증에서 50,000개 ID와 분할이 원본과 일치했고, 번역본의 코드 블록은 원문과 일치했습니다. 별도 언어 모델은 새 본문 4,426건 중 4,425건을 영어 우세로 판정했고 한 건은 문장이 짧아 판정을 유보했습니다. [Argos Translate](https://github.com/argosopentech/argos-translate) · [NLLB-200](https://huggingface.co/facebook/nllb-200-distilled-600M)
