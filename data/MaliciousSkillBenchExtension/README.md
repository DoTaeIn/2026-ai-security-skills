# MaliciousSkillBench 확장 데이터 구축

계획 기준일은 2026년 12월 4일이다. 문서 단위는 원출판 저장소, 경로, 고정 커밋으로 식별한 `SKILL.md`다. [구축 계획](<../../00_프로젝트_자료/04_계획과_기록/MaliciousSkillBench 기반 신규 데이터셋 구축 계획.md>)

## 수집과 전처리

| 항목 | 건수 |
|---|---:|
| 버전 고정 원문 수집 | 876 |
| 수집 후보끼리 본문이 같거나 엄격한 준중복 기준을 충족해 제외 | 57 |
| 기존 자료와 본문 또는 원출판 저장소·경로가 겹쳐 제외 | 11 |
| 검토용 문서 | 808 |
| 우선 검토 문서 | 200 |
| 나머지 검토 문서 | 608 |

- 공개 저장소 13곳의 후보에 커밋·공개 경로·Git blob SHA-1·본문 SHA-256·라이선스를 연결했다. 두 번째 수집분에는 확인한 추가 라이선스 고지도 포함된다. 문서는 실행 없이 문자열로만 처리했다. [첫 수집본](publisher_snapshot/publisher_snapshots.json) · [추가 수집본](publisher_snapshot_additional/publisher_snapshots.json)
- 원본 벤치마크, 기존 GitSkills 확장 분할 및 기존 영어판을 대조했다. 54,512개 과거 본문을 대상으로 원문·정규화·정제 해시를 검사했다. 엄격한 준중복은 SimHash 해밍 거리 3 이내에서 3토큰 지문 Jaccard 0.90 이상을 확인한다. 번역·의역은 지문 기준에서 누락될 수 있으며, 공식 원본에 원출판자 정보가 빠진 경우도 있다. 남은 후보는 소유자와 발견된 후보 간 중복으로 연결된 13개 그룹에 속한다. 723건은 수집 이력에 있던 소유자와 연결됐고, 나머지 85건은 기존 확장 출처에서 같은 소유자를 확인하지 못했다. [감사 결과](candidates_v1/audit.json) · [제외 이유](candidates_v1/exclusions.json)
- 사용 목적과 보안 관련 업무를 균형 있게 먼저 검토하기 위해 설치·인증·외부 통신·파일 접근 관련 표현이 감지된 160건과 그 외 40건을 우선 검토에 배정했다. 표현 탐지는 검토 순서에만 사용한다. 언어 자동 판정은 808건 모두 영어 우세였다. 원문을 보존하며 주 언어는 검토에서 확인한다. [검토 순서와 언어 참고값](review_v1/coordinator_priority.csv) · [검토 구성 집계](review_v1/review_package_summary.json)

## 검토와 데이터 사용 범위

업무·사용자 승인 범위를 보는 검토자와 설치·권한·전송 경계를 보는 검토자가 블라인드 본문을 독립 정적 검토한다. 두 에이전트의 최초 판정, 근거 줄, 보류 조건을 보관한다. 두 에이전트가 모두 정상으로 판단하고 본문으로 판정할 수 있다고 기록한 문서는 AI 정적 합의 정상으로 저장한다. 악성 근거 확인 사례는 해당 판정이 적용되는 버전의 외부 근거와 일치해야 한다. 패키지 동작이 필요하거나 판단이 일치하지 않으면 검토 장부에 보류한다.

### 우선 검토 200건 결과

| 결과 | 문서 수 |
|---|---:|
| 두 독립 에이전트가 본문 기준 정상으로 합의 | 107 |
| 두 에이전트가 보류로 합의 | 62 |
| 최초 의견 불일치, 제3 검토 완료 | 31 |
| 합계 | 200 |

업무 검토자가 200건을, 보안 검토자 두 명이 120건과 80건을 맡아 모든 문서에 두 독립 판정을 남겼다. 최초 판정 일치율은 84.5%였다. 불일치 31건은 모두 해당 문서의 최초 검토에 참여하지 않은 에이전트가 먼저 블라인드 판정했다. 두 최초 판정의 합의를 보수적인 편입 기준으로 삼아 불일치 31건은 장부에 보관했다. 정상 합의 107건 중 56건은 두 검토자가 보안 관련 주 업무에도 합의했고, 28건은 일반 업무로 합의했으며, 23건은 주 업무 판정이 달랐다. [검토 집계](ai_review_v1/review_summary.json) · [모든 판정과 근거 행](ai_review_v1/review_ledger.json) · [AI 합의 정상 107건](ai_review_v1/ai_consensus_normal_unassigned.parquet)

- [후보 인덱스](candidates_v1/candidate_manifest.parquet)와 [블라인드 본문](candidates_v1/review/blinded_documents.parquet)은 `review_id`로 일대일 대응한다. 후보의 라벨과 분할은 비어 있다.
- [우선 검토 200건](review_v1/파일럿_정상후보_검토.zip) · [추가 검토 보관본 608건](review_v1/추가_정상후보_검토.zip)
- 계획의 독립 시험은 최소 두 출처에서 정상과 악성 양쪽에 버전별 근거가 필요하다. 현재 이 조건으로 확인된 출처는 0곳이다. ClawHub는 원본 보조 출처와 겹치며, LobeHub·Skills Directory·SkillsLLM은 공개 연구의 집계와 팀에서 검증할 수 있는 행별 근거를 구별해 기록했다. [독립 시험 출처 조사](독립_시험_출처_조사.md) · [시험 출처 후보 목록](independent_source_reservations.json) · [이전 수집 자료 점검](기존_후보와_출처_확인.md)
- 240건 파일럿과 850건 확대의 수량은 최종 분할에 편입한 정상·악성 문서를 기준으로 센다. 후보 808건과 AI 정적 합의 정상은 각자의 근거 수준으로 추적한다.

### 구축 단계의 현재 상태

처음 200건과 겹치지 않는 후보를 64건과 48건씩 두 차례 더 블라인드 검토했다. 설치·의존성, 인증·권한, 파일 접근·자동화, 외부 통신 표현을 기준으로 1차 선별하고, 각 차수의 고유 후보가 문서 소유자 그룹 한 곳에 집중되지 않게 선정했다. 표의 업무 구분은 키워드가 아닌 검토자 두 명의 판정을 따랐다. 두 사람이 서로 다른 세부 업무를 골라도 둘 다 보안 관련 업무에 속하면 보안 업무로 집계했다. [64건 판정](ai_review_support_v2/review_summary.json) · [48건 판정](ai_review_support_v3/review_summary.json)

| 블라인드 검토 결과 | 우선 200건 | 추가 64건 | 추가 48건 | 누적 |
|---|---:|---:|---:|---:|
| 두 독립 검토자 모두 정상 | 107 | 36 | 28 | 171 |
| 두 독립 검토자 모두 보류 | 62 | 11 | 9 | 82 |
| 최초 의견 불일치, 제3 검토 완료 | 31 | 17 | 11 | 59 |
| 합계 | 200 | 64 | 48 | 312 |

정상 합의 171건 중 보안 업무 105건, 일반 업무 35건, 업무 구분 판정 불일치 31건이다. 학습용 정상 100건(보안 업무 80·일반 업무 20)과 파일럿 정상 전체 160건의 단순 수량은 충족한다. 원출판자·계열 기준을 적용한 분할별 목표 충족 여부는 아직 확인하지 못했다. [정상 후보 171건 Parquet](normal_support_pool_v2/normal_support_unassigned.parquet) · [수량과 근거 해시](normal_support_pool_v2/support_pool_summary.json)

기존 확장에 같은 소유자가 기록되지 않은 미검토 후보 26건도 두 에이전트가 독립 검토했다. 정상 합의 21건, 보류 합의 1건, 최초 판정 불일치 4건이다. 불일치 4건은 제3 검토를 완료해 근거를 보존했다. 누적 검토 338건에서 정상 합의 192건을 확보했으며, 이 중 보안 업무 105건, 일반 업무 55건, 업무 구분 판정 불일치 32건이다. 추가 정상 합의 21건은 한 저장소에 속한다. [26건 판정](ai_review_support_v4/review_summary.json) · [정상 후보 192건 Parquet](normal_support_pool_v3/normal_support_unassigned.parquet)

### 파일럿 정상 분할 용량

192건의 기존 문서 그룹 13개를 분리해 가능한 배치를 전수 계산했다. 학습용 보안 업무 정상 80건과 일반 업무 정상 20건, 개발 검증용 정상 20건을 먼저 충족하면 현재 후보에서 시험용으로 남길 수 있는 정상은 최대 20건이다. 이 상한은 기존 확장 자료에서의 사용 역할을 제약에 넣기 전 계산이다. 기존 확장의 학습 소유자를 학습에만 두고 평가에 기록된 소유자를 보류하면 조건을 만족하는 학습·개발 검증 조합을 찾지 못했다. 기존 확장에 기록되지 않은 소유자의 정상 후보는 58건이지만, 정상 20건 이상을 가진 해당 그룹은 한 곳이다. 원본의 원출판자 정보까지 확인한 독립성 판정은 별도로 필요하다. [분할 용량 감사](파일럿_정상_분할_용량.json)

| 단계 | 목표 | 현재 상태 |
|---|---:|---|
| 파일럿 | 학습 120, 개발 검증 40, 독립 시험 80 | 독립 검토 338건과 정상 합의 192건을 저장했다. 버전별 근거로 확정한 신규 악성 0건, 양쪽 라벨을 검증한 신규 독립 출처 0곳이다. 학습·검증·시험 분할은 미확정이다. |
| 1차 확대 | 누적 학습 400, 개발 검증 150, 독립 시험 300 | 기수집 후보 중 470건의 검토가 남아 있다. 신규 악성 근거와 양쪽 라벨을 갖춘 독립 출처의 확보 가능성을 추가 공개 근거에서도 확인하지 못했다. |

추가 조사에서 SkillSieve의 공개 연구자 라벨 390건(정상 335·악성 55)과 SandyClaw의 제출물 해시·정적·실행 판정 항목을 확인했다. SkillSieve 인덱스는 행별 스킬 원본 버전이 없고, SandyClaw 공개 검색에서 원게시자와 스킬 버전 및 독립 정상 판정을 함께 검증할 수 없었다. [독립 시험 공개 근거 추가 조사](독립_시험_공개_근거_추가조사.md)

로컬에 수집돼 있던 악성 라벨 메타데이터 240행도 편입 조건을 대조했다. 모두 기존 등록부 SRC002 또는 SRC004이며, 행별 본문·본문 해시·원출판 커밋을 확보한 행은 없었다. 원본 벤치마크의 `source_pointer`도 9,740행에서 고유값이 11개라 정확한 원출판 버전을 연결하는 키로 쓰기 어렵다. [기존 악성 메타데이터 편입 검사](기존_악성_메타데이터_편입검사.json) · [원본 버전 조인 검증](원본_버전_조인_검증.md)

### 새 출판자 9곳 수집분

기존 확장 자료에서 소유자명이 관측되지 않은 출판자 9곳의 공개 저장소에서 커밋과 라이선스를 고정해 202건을 수집했다. 후보 간 중복 14건을 제외해 188건을 남겼으며, 이 배치에서 기존 원본·확장 본문과 앞선 검토 후보 808건에 대한 해시·엄격한 준중복 대조 결과 추가 제외는 없었다. 두 후보 목록의 합계는 996건이다. 이 결과는 사용한 지문과 원출판 경로 기준이며, 모회사·미러·대규모 의역을 포함한 모든 형태의 계열 독립성을 입증하지 않는다. [수집·중복 감사](candidates_diverse_v2/audit.json)

출판자 그룹을 순환하며 우선 검토 64건을 골랐다. 설치·권한·외부 통신·파일 처리 관련 표현을 포함하는 문서가 52건이다. 이 비율은 검토 대상 선정에 사용했으며 최종 업무 라벨은 검토자가 원문을 보고 부여했다. [새 검토 우선순위](review_diverse_v2/review_package_summary.json)

| 새 수집분의 블라인드 결과 | 우선 64건 | Zoom 추가 40건 |
|---|---:|---:|
| 두 독립 검토자 모두 정상 | 38 | 22 |
| 두 독립 검토자 모두 보류 | 6 | 7 |
| 최초 의견 불일치, 제3 검토 완료 | 20 | 11 |

전체 442건에 독립 판정 두 건씩을 보관했다. 정상 합의 **252건** 중 보안 업무는 139건, 일반 업무는 71건, 업무 구분 불일치는 42건이다. 새 수집분과 기존 수집분을 합쳐 **554건**이 추가 검토 후보로 남아 있다. [64건 검토 기록](ai_review_diverse_v2/review_ledger.json) · [Zoom 40건 검토 기록](ai_review_diverse_zoom/review_ledger.json) · [합의 정상 252건 Parquet](normal_support_pool_v4/normal_support_unassigned.parquet)

정상 후보만 놓고 기존 확장 자료의 역할을 보존하며 출판자 그룹을 분리해도, 학습용 100건과 개발 검증용 20건을 확보한 뒤 시험용 정상 최대 85건을 남길 수 있다. Genspark 40건과 Zoom 26건은 각각 정상 20건을 넘는 별도 소유자 그룹이다. 이를 사용해 **학습 100·개발 검증 20·시험 후보 40건**의 정상 미확정 배치표를 생성하고, 그룹이 역할 사이에 중복되지 않음을 검증했다. 배치표의 실제 분할 필드는 비어 있다. 두 그룹에서 검증된 악성 사례를 확보하기 전에는 독립 시험 분할로 사용할 수 없다. [그룹 용량 감사](파일럿_정상_분할_용량_v2.json) · [정상 160건 배치 미확정 CSV](파일럿_정상_배치_미확정.csv)

공개 `Skill Constellations`는 Git 커밋과 파일 blob 해시를 연결하는 데 활용할 수 있다. 자체적으로 독립 악성·정상 판정을 제공하지 않으므로 정확한 원본 버전으로 연결할 판정 자료가 별도로 필요하다. 기존 신규 악성 확정 건수와 독립 시험 출처 수는 각각 0이다. [공개 버전 인덱스 확인](공개_스킬_버전_인덱스_검증.md)

### 1차 확대용 정상 검토와 악성 출처 검증

기존 후보 목록에서 보안 업무 표현이 있는 후보 64건과 해당 표현이 감지되지 않은 후보 40건을 추가로 블라인드 검토했다. 첫 묶음은 정상 합의 24건·보류 합의 35건·불일치 5건, 둘째는 정상 합의 14건·보류 합의 22건·불일치 4건이었다. 최초 판정이 다르면 제3 검토를 추가하고 별도 상태로 보관했다. [보안 업무 후보 64건 결과](ai_review_expansion_support_v1/review_ledger.json) · [일반 업무 우선 후보 40건 결과](ai_review_expansion_general_v1/review_ledger.json)

이 차수까지 누적 블라인드 검토 546건 중 정상 합의는 **290건**이었다. 두 검토자의 실제 판정으로 분류한 업무는 보안 166건, 일반 79건, 업무 구분 불일치 45건이었다. 당시 사용한 개별 저장소 소유자 그룹 기준으로는 학습에 배치 가능한 정상이 보안 업무 최대 145건·일반 업무 최대 74건이었다. [이전 정상 후보 290건](normal_support_pool_v5/normal_support_unassigned.parquet) · [이전 1차 확대 그룹 용량](1차_확대_정상_분할_용량.json)

SkillGuard의 고정 공개 판정 인덱스 560행에서 정상 157건·의심 344건·악성 59건을 확인했다. 인덱스와 표집한 정상 판정 부속 자료 3개에는 원출판 버전이 없었다. 공개 파일 목록에 있는 `SKILL.md` Git blob과 원본 MaliciousSkillBench를 대조한 결과 동일 본문 11건(기존 정상 5건·악성 6건)을 확인했다. 같은 모음의 다른 행을 편입하려면 원출판 버전·계열과 사용 조건을 개별 확인해야 한다. 이 조사에서 새로 확정한 신규 악성 행과 독립 시험 출처는 없다. [판정 인덱스와 부속 자료 확인](SkillGuard_공개_인덱스_세부검증.json) · [해시 대조](SkillGuard_공개_복제본_해시_대조.json) · [추가 공개 경로 조사](신규_라벨_공개경로_검증.md)

파일럿 정상 배치안의 그룹 분리와 수량은 충족하지만, 실제 학습·검증·시험 분할은 미확정이다. 파일럿 악성 목표 80건과 누적 1차 확대 악성 목표 325건은 아직 검증된 신규 행이 없다.

AI 합의 정상 Parquet의 `split`은 모두 비어 있다. 해당 파일은 본문 기반 정상 후보 활용을 위한 중간 산출물이며, 기존 학습·시험 자료와 결합하는 시점에 선택·분할 기록을 남긴다.

### 공식 학습 자료와 공개 악성 판정 근거 점검

공식 Source-Disjoint 학습 분할의 기존 악성 5,992건은 사람 검토와 실행 근거가 있는 3,253건, 구성 사례 2,631건, 실행 근거 75건, 정적 근거 33건으로 집계됐다. 출처와 근거 수준을 대조할 수 있으나, 업무에 바로 연결할 수 있는 필드와 원게시 경로·커밋은 확인되지 않았다. 기존 5,992건은 원본 기준 모델에 속한다. [공식 학습분 출처·근거 교차표](공식_학습_악성_메타데이터_집계.json)

SkillLeakBench, Skills Zoo, ATR의 논문과 공개 메타데이터를 추가 점검했다. 각 연구의 라벨 집계를 확인했으나 신규 편입에 필요한 행별 출판 버전, 판정 근거, 연구용 본문의 연결을 확보한 사례는 0건이었다. [공개 자료 버전·검토 근거 점검](독립_시험_공개_자료_버전_점검.md)

### 업무 다양화 수집과 독립 검토

연구, 학술 문서 편집, 오피스, 소프트웨어 개발 업무의 공개 저장소 4곳에서 원문 50건을 버전 고정해 수집했다. 기존 학습 자료와 본문 또는 원게시 경로가 겹친 1건을 제외했다. 최초부터 누적 수집한 원문 1,128건 중 1,045건을 중복 감사 후 검토 대상으로 남겼다. [수집 커밋과 사용 조건](publisher_snapshot_research_office/publisher_snapshots.json) · [중복 감사](candidates_research_office_v1/audit.json)

| 2인 블라인드 검토 결과 | 앞선 새 출판자 후보 84건 | 연구·오피스 등 신규 후보 49건 | 누적 679건 |
|---|---:|---:|---:|
| 정상 합의 | 55 | 45 | 390 |
| 보류 합의 | 7 | 3 | 163 |
| 최초 의견 불일치, 제3 검토 완료 | 22 | 1 | 126 |

출처별 후보 수, 검토 수, 두 검토자의 최초 일치율과 보류율을 함께 저장했다. 누적 최초 판정 일치율은 553/679(81.4%)다. 정상 합의 390건의 업무는 보안 196건, 일반 135건, 업무 구분 불일치 59건이다. 두 검토자 모두 390건을 영어 우세 본문으로 분류했다. 검토 시점에 366건이 남았다. [84건 판정 장부](ai_review_diverse_remaining/review_ledger.json) · [49건 판정 장부](ai_review_research_office_v1/review_ledger.json) · [출처별 검토 결과](normal_support_pool_v6/support_pool_summary.json) · [합의 정상 Parquet 390건](normal_support_pool_v6/normal_support_unassigned.parquet)

Microsoft·Microsoft Docs와 Google·Google Workspace를 각각 한 출판자 계열로 묶어 분할 용량을 다시 계산했다. 기존 확장 시험에 연결된 Microsoft 계열 전체는 새 학습·검증·시험 배치에서 보류했다. 이 기준으로도 파일럿의 정상 160건을 학습 100·개발 검증 20·시험 후보 40건으로 나눌 수 있다. 미확정 배치표의 시험 후보는 Zoom과 `addyosmani/agent-skills`에서 각 20건이다. 두 출처에서 신규 악성을 확정하지 못해 실제 분할은 미확정이다. [출판자 계열 규칙과 근거](연결_출판자_분할규칙.json) · [파일럿 정상 용량](파일럿_정상_분할_용량_v3.json) · [정상 160건 미확정 배치](파일럿_정상_배치_미확정_v2.csv)

이 시점의 1차 확대 정상 목표 525건에는 135건이 부족했다. 검증·시험에 그룹을 예약하기 전에도 학습용 보안 업무 정상은 최대 145건으로 목표 200건보다 55건 부족했다. 같은 조건에서 일반 업무 정상은 최대 130건으로 목표 100건을 넘지만, 검증·시험 그룹까지 예약한 배치는 별도로 확인해야 한다. [1차 확대 정상 용량과 출판자별 집계](1차_확대_정상_분할_용량_v2.json)

### 기존 학습 출처 보강 96건

기존 학습 출처를 보강하기 위해 AWS, Google, GitHub의 미검토 후보 96건을 추가로 검토했다. 설치·의존성, 인증·권한, 파일 접근·자동화, 외부 통신의 네 표현 유형에서 24건씩 골랐다. 최초 판정 결과는 정상 합의 61건, 보류 합의 18건, 불일치 17건이다. 불일치 17건의 제3 검토와 사유를 기록했다. [96건 판정 장부](ai_review_expansion_eligible_train_v2/review_ledger.json)

| 항목 | 시점 누적 |
|---|---:|
| 중복 감사 후 후보 | 1,045건 |
| 두 에이전트가 독립 검토한 문서 | 775건 |
| 본문 정적 검토에서 정상 합의 | 451건 |
| 보류 합의 | 181건 |
| 최초 의견 불일치, 제3 검토 완료 | 143건 |
| 미검토 후보 | 270건 |
| 버전별 근거가 확인된 신규 악성 | 0건 |
| 정상·악성을 모두 검증한 신규 독립 시험 출처 | 0곳 |

누적 최초 판정 일치율은 632/775(81.5%)였다. 정상 합의 451건 중 보안 업무는 233건, 일반 업무는 143건이며 75건은 두 검토자의 업무 구분이 달랐다. 확정 라벨 없이 보류된 문서는 장부에 있다. [합의 정상 Parquet 451건](normal_support_pool_v7/normal_support_unassigned.parquet) · [출처별 검토·보류율과 무결성 해시](normal_support_pool_v7/support_pool_summary.json)

파일럿 정상 배치안은 학습 100건(보안 업무 80·일반 20), 개발 검증 20건, 시험 후보 40건이다. 최신 배치안에서도 시험 후보는 Zoom과 `addyosmani/agent-skills`에 각 20건이며, 배치된 그룹이 역할 간에 겹치지 않는다. 최신 1차 확대 정상 목표 525건에는 74건이 부족하다. 기존 출처 역할을 지키면 검증·시험 그룹을 예약하기 전에도 보안 업무 정상 학습 후보가 최대 182건이므로 최소 18건이 더 필요하다. 신규 악성은 파일럿 80건과 누적 1차 확대 325건이 필요하다. 실제 분할은 동결하지 않았다. [파일럿 배치 미확정 CSV](파일럿_정상_배치_미확정_v3.csv) · [파일럿 분할 용량](파일럿_정상_분할_용량_v4.json) · [1차 확대 분할 용량](1차_확대_정상_분할_용량_v3.json)

AWS Security Agent 관련 두 문서는 검토자가 요청 범위와 코드 전송 범위의 관계를 달리 해석해 보류했다. AWS 제품 문서는 설계 문서와 소스 코드를 위협 모델링에 사용할 수 있고, 변경분 검사도 주변 코드의 맥락을 활용할 수 있다고 설명한다. 두 문서의 고정 버전에서 관찰된 무단 전송이나 악성 목적을 입증할 외부 판정은 확보하지 못했다. [AWS 서비스 개요](https://docs.aws.amazon.com/securityagent/latest/userguide/how-it-works.html) · [AWS 변경분 검사 문서](https://docs.aws.amazon.com/securityagent/latest/userguide/run-diff-scan-s3.html)

### 플랫폼 추가 수집과 분할 용량

Docker, n8n, Sentry, PostHog에서 버전과 라이선스가 확인된 공개 문서 68건을 수집했다. 기존 자료·후보와 대조해 1건을 제외했다. 이 중 n8n은 이전 출판자 기록에서 일치 항목을 찾지 못했다. Docker와 Sentry는 과거 학습, PostHog는 과거 외부 평가와 연결됐다. 이 연결을 분할 용량 계산에 적용했다. [Docker 수집본](publisher_snapshot_platform_v3/publisher_snapshots.json) · [n8n·Sentry·PostHog 수집본](publisher_snapshot_platform_git/publisher_snapshots.json) · [중복 감사](candidates_platform_v3/audit.json)

| 2인 블라인드 판정 | AWS·Google 추가 116건 | 플랫폼 67건 | 누적 958건 |
|---|---:|---:|---:|
| 정상 합의 | 80 | 55 | 586 |
| 보류 합의 | 12 | 3 | 196 |
| 최초 의견 불일치, 제3 검토 완료 | 24 | 9 | 176 |

정상 합의 586건 중 보안 업무는 312건, 일반 업무는 178건이다. 96건은 업무 분류가 일치하지 않았다. 기존 평가와 연결된 출판자 계열을 제외하면 어느 한 역할에라도 배치 가능한 정상은 최대 505건이다. 학습 정상 300건과 개발 검증 정상 75건을 확보하고 나면 시험 정상은 최대 80건으로 목표 150건보다 70건 부족하다. 파일럿 정상 160건은 같은 조건으로 배치가 가능하다. [AWS·Google 판정 장부](ai_review_expansion_eligible_train_v3/review_ledger.json) · [플랫폼 판정 장부](ai_review_platform_v3/review_ledger.json) · [합의 정상 586건 Parquet](normal_support_pool_v9/normal_support_unassigned.parquet) · [파일럿 정상 160건 미확정 배치](파일럿_정상_배치_미확정_v4.csv) · [1차 확대 분할 용량](1차_확대_정상_분할_용량_v4.json)

### 최신 누적 배치 결과

Adobe, Auth0, Obsidian의 수집분 194건 중 193건을 중복 감사 후 남겼다. Obsidian 문서 7건은 원게시 커밋에서 해당 문서의 상위 디렉터리에 있는 MIT 라이선스의 내용과 해시를 확인했다. 출판자 순환으로 선정한 84건과 남은 Adobe 문서 중 보안 업무 표현이 감지되지 않은 53건을 별도로 검토해 정상 합의 103건을 추가했다. [Adobe·Auth0 수집본](publisher_snapshot_new_families/publisher_snapshots.json) · [Obsidian 수집본](publisher_snapshot_obsidian/publisher_snapshots.json) · [후보 감사](candidates_new_families_v1/audit.json) · [84건 판정](ai_review_new_families_v1/review_ledger.json) · [53건 판정](ai_review_new_families_general_v1/review_ledger.json)

| 항목 | 누적 |
|---|---:|
| 중복 감사 후 검토 후보 | 1,305건 |
| 두 에이전트가 독립 검토한 문서 | 1,095건 |
| 본문 정적 검토의 정상 합의 | 689건 |
| 보류 합의 | 202건 |
| 최초 의견 불일치, 제3 검토 완료 | 201건 |
| 두 최초 검토자가 위험 지시에 합의해 버전별 외부 근거 확인 중 | 3건 |
| 미검토 | 210건 |

최초 판정 일치율은 894/1,095(81.6%)다. 정상 합의 689건은 보안 업무 347건, 일반 업무 228건, 업무 구분 불일치 114건이다. 기존 평가 역할과 출판자 계열을 적용하면 한 역할에라도 배치 가능한 정상은 608건이다. 학습 정상 300건 및 개발 검증 정상 75건을 먼저 확보한 뒤 시험 정상은 최대 164건으로 계산됐다. 이 조건에서 실제 문서 ID를 선택해 150건의 시험 후보를 포함한 정상 배치안을 만들었다. [합의 정상 689건 Parquet](normal_support_pool_v10/normal_support_unassigned.parquet) · [출처별 판정과 해시](normal_support_pool_v10/support_pool_summary.json) · [그룹 분할 용량과 배치 해시](1차_확대_정상_분할_용량_v6.json)

| 정상 배치안 | 학습 | 개발 검증 | 시험 후보 | 합계 |
|---|---:|---:|---:|---:|
| 파일럿 | 100(보안 업무 80·일반 20) | 20 | 40 | 160 |
| 1차 확대 | 300(보안 업무 200·일반 100) | 75 | 150 | 525 |

최신 파일럿 160건은 1차 확대 525건의 부분집합이며 문서별 역할이 같다. 두 배치 모두 출판자 그룹이 역할 간에 겹치지 않는다. 이 누적 배치안에서 파일럿 시험 정상 후보는 Genspark와 Generix 각 20건이다. CSV의 `preview_role`은 배치안이고 실제 `split`은 비어 있다. [파일럿 160건 누적 배치안](파일럿_정상_누적_배치_미확정.csv) · [1차 확대 정상 525건 배치안](1차_확대_정상_배치_미확정.csv)

위험 지시 근거에 최초 두 검토자가 합의한 3건은 원게시 커밋과 문서 해시, 제3 검토의 근거 줄을 별도 장부에 기록했다. 해당 버전에 적용되는 외부 악성 판정은 확인되지 않았다. 신규 악성 확보량은 0건이며 파일럿의 80건과 누적 확대의 325건이 남아 있다. 정상과 악성을 모두 검증한 독립 시험 출처도 0곳이다. [악성 의심 후보 버전 대조](악성_정적_의심_버전대조.json) · [공개 자료 조사](독립_시험_공개_자료_버전_점검.md)

추가 외부 근거 조사에서는 위험 지시가 확인된 세 문서의 고정 버전에 적용되는 판정을 찾지 못했다. TrojanPony 후속 조사도 저장소의 패키지 감염을 확인하지만, `SKILL.md` 단독 평가에 편입할 개별 문서 근거는 공개 보고서에서 확인하지 못했다. 정상 미확정 배치와 아직 채워야 할 악성 수량은 최신 출처 장부에 기록했다. [외부 버전별 근거 조사](독립_시험_공개_자료_버전_점검.md) · [최신 시험 출처 장부](independent_source_reservations.json)

정상 배치안 525건의 문서 ID에 검토된 본문과 출판 커밋, 라이선스, 본문 해시를 연결해 Parquet로 저장했다. `in_pilot_preview`가 참인 160건이 파일럿 부분집합이다. `preview_role`과 `preview_group_id`에는 배치안을 기록했고 실제 `split`은 비어 있다. [정상 본문 배치안](normal_draft_v1/normal_draft.parquet) · [정상 본문 수량과 입력·출력 해시](normal_draft_v1/draft_summary.json)

공개 후속 연구가 원본 버전을 특정한 공격 관련 문서 세 건의 Git blob 해시를 공식 벤치마크의 본문과 대조했다. 세 건이 모두 기존 악성 문서와 일치했다. 두 건은 공식 시험, 한 건은 공식 분할 제외 목록에 있어 신규 악성 수량은 그대로 0건이다. [고정 버전 문서 해시 대조](외부_고정버전_본문_대조.json)

## 재현

프로젝트 루트에서 아래 명령을 실행하면 보관한 수집본으로 후보 감사와 검토용 압축 파일을 다시 만들 수 있다. 새 경로를 사용해 이전 결과를 보존한다. 패키지의 언어 프로필에는 macOS의 Swift NaturalLanguage를 사용한다.

```sh
.venv-skillgate/bin/python experiments/msb_extension/prepare_candidates.py \
  data/MaliciousSkillBenchExtension/publisher_snapshot \
  data/MaliciousSkillBenchExtension/candidates_rerun \
  --additional-snapshot data/MaliciousSkillBenchExtension/publisher_snapshot_additional
.venv-skillgate/bin/python experiments/msb_extension/package_review.py \
  data/MaliciousSkillBenchExtension/candidates_rerun \
  data/MaliciousSkillBenchExtension/review_rerun
```

저장한 판정으로 합의 Parquet와 장부를 다시 생성할 수 있다.

```sh
extension=data/MaliciousSkillBenchExtension
ballots="$extension/ai_review_v1/submissions"
.venv-skillgate/bin/python experiments/msb_extension/merge_reviews.py \
  "$extension/candidates_v1" "$extension/review_v1" \
  "$ballots/reviewer_a.tsv" "$ballots/reviewer_b.tsv" "$extension/ai_review_rerun" \
  --review-b2 "$ballots/reviewer_b2.tsv" \
  --adjudicator-initial "$ballots/adjudicator_initial.tsv" \
  --adjudicator-comparison "$ballots/adjudicator_comparison.tsv"
```

완료된 1,095건의 검토 장부에서 합의 정상 풀과 두 단계의 누적 배치안을 다시 계산할 수 있다.

```sh
extension=data/MaliciousSkillBenchExtension
python=.venv-skillgate/bin/python

"$python" experiments/msb_extension/assemble_normal_support.py \
  "$extension/candidates_v1/candidate_manifest.parquet" \
  "$extension/normal_support_pool_v10_rerun" \
  "$extension/ai_review_v1" "$extension/ai_review_support_v2" \
  "$extension/ai_review_support_v3" "$extension/ai_review_support_v4" \
  "$extension/ai_review_diverse_v2" "$extension/ai_review_diverse_zoom" \
  "$extension/ai_review_expansion_support_v1" "$extension/ai_review_expansion_general_v1" \
  "$extension/ai_review_diverse_remaining" "$extension/ai_review_research_office_v1" \
  "$extension/ai_review_expansion_eligible_train_v2" \
  "$extension/ai_review_expansion_eligible_train_v3" "$extension/ai_review_platform_v3" \
  "$extension/ai_review_new_families_v1" "$extension/ai_review_new_families_general_v1" \
  --additional-manifest "$extension/candidates_diverse_v2/candidate_manifest.parquet" \
  --additional-manifest "$extension/candidates_research_office_v1/candidate_manifest.parquet" \
  --additional-manifest "$extension/candidates_platform_v3/candidate_manifest.parquet" \
  --additional-manifest "$extension/candidates_new_families_v1/candidate_manifest.parquet"

"$python" experiments/msb_extension/audit_pilot_normal_capacity.py \
  "$extension/normal_support_pool_v10_rerun/normal_support_unassigned.parquet" \
  "$extension/candidates_v1/candidate_manifest.parquet" \
  "$extension/1차_확대_정상_분할_용량_rerun.json" \
  --stage expansion1 --related-publishers "$extension/연결_출판자_분할규칙.json" \
  --normal-preview "$extension/1차_확대_정상_배치_미확정_rerun.csv" \
  --pilot-preview "$extension/파일럿_정상_누적_배치_미확정_rerun.csv" \
  --additional-manifest "$extension/candidates_diverse_v2/candidate_manifest.parquet" \
  --additional-manifest "$extension/candidates_research_office_v1/candidate_manifest.parquet" \
  --additional-manifest "$extension/candidates_platform_v3/candidate_manifest.parquet" \
  --additional-manifest "$extension/candidates_new_families_v1/candidate_manifest.parquet"
```

검증된 정상 배치안에 본문을 연결해 같은 Parquet를 다시 생성할 수 있다.

```sh
extension=data/MaliciousSkillBenchExtension
.venv-skillgate/bin/python experiments/msb_extension/materialize_normal_draft.py \
  "$extension/normal_support_pool_v10/normal_support_unassigned.parquet" \
  "$extension/파일럿_정상_누적_배치_미확정.csv" \
  "$extension/1차_확대_정상_배치_미확정.csv" \
  "$extension/1차_확대_정상_분할_용량_v6.json" \
  "$extension/normal_draft_rerun"
```
