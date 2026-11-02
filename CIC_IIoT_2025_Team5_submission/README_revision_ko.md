# DataSense 현재 제출본 — 그림·설명 같은 쪽 배치

수정 대상: DataSense_Overleaf_rev2
https://www.overleaf.com/project/6ae7ddeae86458698345a179
메인 파일: iclr2027_conference.tex

## 최종 페이지 구성

| 페이지 | 내용 |
|---|---|
| 1 | 개요, Table 1과 설명, 수집 방법 |
| 2 | 전처리, Table 2와 설명, 시간 분할, 평가 설정 문단 |
| 3 | Figure 1·2와 각각의 본문 설명 |
| 4 | Figure 3·상관관계 설명, 3.2 Baseline Performance, Table 3과 성능 해설 |
| 5 | Figure 4(a)·(b)와 해설, 결론 원문 전체 |
| 6 | 참고문헌 |

## 주요 변경

- Figure 1: 왼쪽 38%에 (a)·(b)를 위아래로, 오른쪽 60%에 (c)를 배치. 같은 데이터·색상·순서로 세 패널을 다시 그리고 최종 크기에서 7pt 이상 글자를 유지.
- F1 정의, 특징 선택 규칙, DT·LR 설정을 2쪽 전처리 절의 평가 설정 문단으로 이동. 본문 문장 누락 없음.
- 상관관계 설명은 sections/03_relationships.tex로, 집계 시간·재현율 결과는 sections/04_aggregation.tex로 분리.
- 그림·표를 해당 본문 페이지에 배치하도록 [H]와 페이지 묶음을 사용. 기본 본문 글꼴·여백·작성자 정보·제목 간격 유지.
- 본문·절 제목은 변경 전 백업과 동일한 내용을 유지. 새 배치에서 추가했던 설명 한 문장과 소제목은 최종 점검에서 제거. 수치·실험 조건·표 데이터도 유지.
- sections/05_discussion.tex는 변경 전 백업과 바이트 단위로 동일. 결론을 줄이지 않음.

## 재현 자료

- figure_data/composition_plot_data.json 및 scripts/rebuild_composition_figures.py: Figure 1 재현.
- 클래스·장비 커버리지는 기존 result_snapshot.json과 대조. 장비별 105개 값은 백업된 벡터 PDF의 정확한 막대 폭·눈금을 이용해 정수로 복원하고 오차와 검증 결과를 JSON에 기록.
- figure_data/performance_plot_data.json 및 scripts/rebuild_performance_figures.py: Figure 4 축 생략 그래프 재현.

## 검증 및 제출

- 본문 5쪽 + 참고문헌 1쪽. Overleaf Errors 0 / Warnings 0 / Info 0.
- 전체 6쪽을 렌더링해 겹침·잘림과 가독성 확인. 모든 그림·표의 배치 페이지와 본문 해설 페이지가 일치.
- CIC_IIoT_2025_Team5_submission.zip에는 최신 PDF와 전체 현재 LaTeX 소스·재현 자료를 포함.
- 한국어 번역 PDF는 이 새 배치 수정의 대상에 포함하지 않음.

## 변경 전 백업

저장소의 이전버전/새배치전_2026-11-02/에 변경 전 PDF·전체 소스·제출 ZIP·Overleaf 소스 ZIP을 보관. 복원 기준 커밋 f1ab621.

## 제출 전 최종 점검

- 변경 전 백업 대비 기존 본문 문장 추가·삭제 0, 절 제목 추가·삭제 0, 결론 바이트 단위 동일. 표 3 캡션은 Historical47을 풀어 설명하는 현재 Overleaf 문구를 유지. 본문의 순서와 배치만 변경.
- Figure 1(c)의 x축 제목과 0·2000·4000·6000·8000 눈금도 원래 표기로 복원.
- 교수님 과제 공지·Overleaf Tutorial·전처리 강의자료와 대조해 중대한 요건 위반 없음.
- 표의 전체 수치와 실험 코드·저장된 결과를 대조. Figure 2·3은 보관된 10초 학습 자료 23,145행으로 재계산해 일치 확인. 모델 재학습이나 3.3GB CSV 전체 재실행은 하지 않음.
- 동일 캡처 내 시간 분할, Historical47의 탐색적 성격, 미검증 일반화·통계적 유의성·효율성의 한계는 본문에 그대로 명시.
- 데이터 접근성은 사용자가 충족됨을 확인. 추가 접근성 검증은 수행하지 않음.

- 표 3 캡션의 현재 문구는 Historical47 is a 47-feature set selected during our initial exploratory analysis. 의미·실험 수치의 변경이 없는 정확한 설명이므로 유지. 다른 캡션은 변경 전과 동일.
