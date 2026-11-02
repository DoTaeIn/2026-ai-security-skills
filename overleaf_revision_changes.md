# 새 배치 수정 내역 — 2026-11-02

## 변경 전 저장

- 기준: Sungmin의 066bf6c, 기존 본문5쪽+참고문헌1쪽 제출본.
- 이전버전/새배치전_2026-11-02/에 전체 프로젝트 폴더·PDF·제출 ZIP·기존 수정 내역과 patch·Overleaf 소스 ZIP을 보관.
- snapshot_manifest.json에 원본 파일 SHA-256과 기준 커밋 기록. 백업 커밋 f1ab621.
- 기존 수정 이력은 위 백업의 overleaf_revision_changes.md에서 확인 가능.

## 파일별 변경

| 파일 | 변경 |
|---|---|
| iclr2027_conference.tex | float 패키지 추가. 5개의 페이지 묶음과 참고문헌 페이지 구성. 새 본문 파일 두 개 입력 |
| sections/02_preprocessing.tex | Figure 1을 분석 절로 이동. F1 정의·특징 선택 규칙·DT/LR 설정을 2쪽 전처리 절의 평가 설정 문단으로 모음 |
| sections/03_analysis.tex | 클래스·장비 분포와 Figure 1, 패킷·SYN 분포와 Figure 2를3쪽에 배치. Figure 1은 .38/.60폭의 좌우 구성 |
| sections/03_relationships.tex | 기존 상관관계 본문과 Figure 3을 분리해4쪽에 배치 |
| sections/04_baseline.tex | 모델 설정은2쪽으로 이동. Table 3과 세 특징 세트의 성능 해설을4쪽에 배치 |
| sections/04_aggregation.tex | Figure 4와 집계 길이·클래스별 재현율 해설을 분리해5쪽에 배치 |
| tables/01_overview.tex,02_zero_policy.tex,03_baseline.tex | 표 위치를[H]로 변경. 데이터 유지. 표3은 최종 점검 시 현재 Overleaf의 구체화된 캡션 문구를 동기화 |
| figs/01a_class_distribution.pdf,01b_device_coverage.pdf,01c_device_attack_distribution.pdf | Figure 1을 최종 물리 크기에 맞게 다시 그림. 수치·색상·클래스/장비 순서 유지 |
| figure_data/composition_plot_data.json | 클래스·커버리지 및 장비별105개 값과 출처·검증 수치 보관 |
| scripts/rebuild_composition_figures.py | 새 Figure 1 재현 스크립트 |
| sections/05_discussion.tex | 변경 없음. 백업과 바이트 단위로 동일 |
| config.tex,title_spacing.tex,iclr2027_conference.sty | 변경 없음. 작성자·제목·본문 글꼴·여백 유지 |

## 검증 결과

- 기존 본문 문장의 추가·삭제 없음. 새 배치 때 추가했던 Figure 1(c) 설명 한 문장과 Evaluation Setup 소제목은 최종 점검에서 제거하여 원문의 본문 내용과 절 제목을 보존.
- Table1/2/3의 모든 수치 유지. Table1/2 캡션 유지; Table3 캡션 표현 차이는 아래 기록. Figure2/3/4의 그래프 PDF는 변경 전과 동일.
- Figure1(a,b)는 result_snapshot.json과 일치. (c)는 원본 벡터 막대105개를 다섯 x축 눈금으로 보정해 정수로 복원. 최대 반올림 오차0.0000148행, web합계2796과edge1 단일장비 조건을 확인. 상세 출처는 JSON에 기록.
- 최신 PDF 총6쪽: 본문5쪽, 참고문헌1쪽. Overleaf Errors0/Warnings0/Info0.
- 모든 페이지 렌더링 점검. 그림·표와 설명은 각각1쪽 Table1,2쪽 Table2,3쪽 Figure1·2,4쪽 Figure3·Table3,5쪽 Figure4에 함께 배치.
- 결론 마지막 문장까지5쪽에 포함.
- 최신 PDF와 제출 ZIP 갱신. 한국어 번역 PDF는 이번 수정 범위에 포함하지 않음.

## 제출 전 텍스트·요건·분석 점검

- 원문 비교 기준: 이전버전/새배치전_2026-11-02/CIC_IIoT_2025_Team5_submission.
- 본문 문장·절 제목의 추가/삭제 0. 문단의 위치·순서만 변경. 결론·작성자·본문 스타일은 백업과 바이트 단위로 동일.
- 그림 1(c)의 축 제목 Number of observed 1-second attack windows와 눈금 0/2000/4000/6000/8000을 기존 표기로 복원. 데이터·장비 순서·색상은 동일.
- 새 해석이나 실험 수치 변경 없음. 교수님 요구사항과 저장된 실험 결과·학습 코드 대조에서 제출을 막을 오류를 찾지 못함.
- Figure 2·3은 저장된 10초 학습 데이터 23,145행에서 재계산해 중앙값·상관계수·중복 비율 일치. 전체 CSV 재분석/모델 재학습은 하지 않음.
- 데이터 접근성은 사용자가 충족됨을 확인하여 추가 검증하지 않음.

### 현재 Overleaf의 표 3 캡션 동기화
- 백업 문구: Historical47 is an earlier exploratory set.
- 현재 문구: Historical47 is a 47-feature set selected during our initial exploratory analysis.
- 현재 문구는 47개 특징의 출처를 명시적으로 설명하며 실험 내용·수치·한계의 변화가 없어 유지. 그 외 캡션 내용은 변경 전과 동일.
