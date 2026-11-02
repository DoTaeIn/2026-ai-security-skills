# Overleaf 수정 내역 (2026-11-02)

- 수정 대상: https://www.overleaf.com/project/6ae7ddeae86458698345a179 (DataSense_Overleaf_rev2).
- 기준: 정지윤본의 복사본. 비교용 안진본은 ahnjin 브랜치 0b52574.
- 과제 공지: 참고문헌 제외 최대 5페이지, PDF와 모든 LaTeX 소스를 하나의 ZIP에 포함.
- 최종 검증: PDF 총 6페이지 = 본문 5페이지 + 참고문헌 1페이지. Errors 0, Warnings 0, Info 0.
- 6페이지에는 참고문헌만 있고 본문 내용은 5페이지에서 종료. 모든 페이지를 PNG로 렌더링해 잘림/배치 확인.
- 최종 제출 패키지: CIC_IIoT_2025_Team5_submission.zip (최신 PDF + 필요한 LaTeX 소스 + 그래프 재현 자료).
- 정지윤본의 템플릿/폰트/여백/연속 논문 구성 유지. 그림 1은 원래 [!t], 높이 0.32 textheight, 간격 3pt로 복원.
- 그림 1의 subfigure별 caption/label은 유지. 표/지표 데이터는 유지. 그림 4의 두 그래프는 아래 축 생략 방식으로 수정.
- 작성자 config.tex는 사용자가 직접 갱신한 Overleaf의 최신 내용을 동기화. 이름·이메일은 임의로 수정하지 않음.
- 기존 참고문헌 두 항목은 Google Scholar의 인용→BibTeX 경로에서 확인. 새 인용 생성 없음.
- 본문 현재시제, 첫 약어 정의, 짧은 문장, 지표 두 자리 표기 적용. 구별에 필요한 상관계수/임계값 세 자리는 유지.

## 이번 분량 조정

1. 그림 1 확대(.42) 및 float 페이지 허용([!htbp])을 정지윤본의 크기(.32)와 상단 배치([!t])로 되돌림.
2. 수집 개요에서 한 행의 의미와 web=edge1의 중복 설명을 제거. 같은 정보는 개요 첫 부분/분석/토의에 보존.
3. Historical47의 중복 소개를 분석 절 끝에서 제거하고 baseline의 상세 설명으로 일원화.
4. 토의에서 baseline에 이미 제시한 수치의 반복을 정성 요약으로 축약. 초기/최종 조건 차이, 일반화/효율성 한계 유지.
5. README를 실제 5페이지 제한과 단일 제출 ZIP 규정에 맞게 갱신.

## 최종 파일별 수정 위치

### sections/01_overview_collection.tex
- L16: `Sensor logs use MQTT (Message Queuing Telemetry Transport) and Filebeat.`
- L21: `TCP (Transmission Control Protocol) SYN (Synchronize) flag count reflects connection attempts.`

### sections/02_preprocessing.tex
- L10: `Table~\ref{tab:zero-policy} compares both training policies for a DT (Decision Tree) on the same complete test set of one-second windows.`
- L35: `\begin{figure}[!t]`
- L51: `\includegraphics[width=\linewidth,height=0.32\textheight,keepaspectratio]{figs/01c_device_attack_distribution.pdf}`
- L54: `\caption{\textbf{Data composition at one second.} Class counts, device coverage, and attack categories among the 15 devices with the most attack windows. Counts represent observation windows rather than independent attacks.}`

### sections/03_analysis.tex
- L9: `Figure~\ref{fig:feature-distributions} compares destination packet counts and counts of SYN flags across classes in the ten-second training data.`

### sections/04_baseline.tex
- L29: `The Historical47 results in Table~\ref{tab:baseline} use the current temporal evaluation protocol.`
- L30: `However, the feature list comes from earlier exploration at ten seconds rather than selection using only the current training data.`

### sections/05_discussion.tex
- L2: `Aggregation length affects classification performance, which is not monotonic across lengths.`
- L9: `The initial exploration uses data at ten seconds, excludes all-zero windows, and applies a stratified random 80/20 split.`
- L7: `Fewer features do not establish lower runtime, memory use, or deployment latency; these quantities require separate measurement.`
- L13: `The temporal split evaluates later windows from the same capture segments rather than unseen sessions or devices.`
- L14: `The file contains one benign capture segment, and web observations are concentrated on \texttt{edge1}.`
- L18: `Validation on independent sessions, uncertainty estimates, and latency measurements remain necessary.`

## 상세 전후 비교

overleaf_revision.patch는 정지윤 원본 대비 최종 수정본의 문장/코드 차이를 보존. 메인 파일에는 제목·작성자 간격 조정용 파일 입력과 제목 앞 세로 간격 조정이 포함됨.

## 추가 수정: 축 생략 및 제목·작성자 공백 (2026-11-02)

| 파일 | 변경 |
|---|---|
| figs/03a_window_comparison.pdf | y축 5–75%를 물결표로 생략. 0–5%와 75–100% 표시. |
| figs/03b_class_recall.pdf | x축 5–90%를 물결표로 생략. 0–5%와 90–100% 표시. |
| sections/04_baseline.tex | 그림 4 캡션에 두 생략 구간 명시. |
| title_spacing.tex | 제목·작성자 블록의 행 사이 strut 24pt→10pt, 블록 하단 간격 0.3in→0.05in. |
| iclr2027_conference.tex | title_spacing.tex 입력, 제목 위 공간 0.15in 축소. |
| sections/05_discussion.tex | 추가 축약 없음. 이번 수정 직전 원문과 바이트 단위로 동일. |
| figure_data/performance_plot_data.json | 원본 result_snapshot.json의 정확한 성능 수치 보관. |
| scripts/rebuild_performance_figures.py | 동일한 수치·색상·글자 크기·외곽 크기로 두 축 생략 그래프 재현. |
| config.tex | 사용자가 직접 수정한 최신 작성자 정보 동기화. |

- 모든 성능 수치와 클래스 순서를 원본과 대조해 일치 확인. 학습·평가 재실행 없음.
- 최종 Overleaf PDF는 본문 5페이지, 참고문헌 1페이지. Errors / Warnings / Info 모두 0.
- 첫 페이지의 머리말·제목·이름 겹침 없음, 모든 페이지 렌더링 점검.
- 축 생략 전 PDF·그래프·제출 ZIP은 이전버전/축생략전_성능그래프/에 보관.
- 사용 방법 참고: https://matplotlib.org/stable/gallery/subplots_axes_and_figures/broken_axis.html

## 추가 수정: 작성자 칸 정렬

- config.tex의 자동 줄바꿈 방식(\And)을 고정폭 2열 표로 변경.
- 왼쪽 열은 Ahn/Jin과 Shim/Sungmin, 오른쪽 열은 Park/Yeonghyun과 Jeong/Jiyun이 같은 x좌표에서 시작.
- 소속과 이메일도 각 열의 시작점에 맞추고, 각 행의 세로 위치를 통일.
- 이름·소속·이메일 내용과 글자 크기를 그대로 유지. 이름만 굵게 표시.
- 결론과 본문 텍스트는 변경하지 않음.

### 작성자 정렬 작업의 저장 상태
- 작성자 정렬은 Overleaf와 config.tex에 반영됨.
- 정렬한 첫 PDF에서 2열 정렬과 본문 5페이지를 확인함. 이후 표 너비를 소폭 조정한 최종 PDF는 브라우저 다운로드 오류로 다시 받지 못함.
- 위 다운로드 미완료 상태는 아래 그림 배치 수정 작업에서 최종 PDF와 ZIP을 갱신하여 해결함.

## 추가 수정: 그림 2·3을 3.2절 앞에 배치

- iclr2027_conference.tex: placeins 패키지를 추가. 본문 문단 간격을 기존 6pt에서 2pt로 조정해 본문 5페이지 유지. 글꼴·글자 크기·본문 여백은 유지.
- sections/04_baseline.tex: 3.2 Baseline Performance 직전에 FloatBarrier를 넣어 앞 절의 그림 2·3이 넘어오지 않게 함.
- sections/03_analysis.tex: 그림 2의 두 패널 폭을 각 0.48에서 0.40 linewidth로 조정하고 전체를 가운데 배치. 그림 3과 다른 그림의 크기는 유지.
- 최종 PDF 4페이지: 그림 2 → 그림 3 → 3.2 Baseline Performance 순서.
- 본문·결론 문장, 실험 수치, 그림 데이터는 그대로 유지. 결론 소스는 직전 커밋과 바이트 단위로 동일.
- config.tex: 사용자가 Overleaf에서 갱신한 이름 Park, Younghyeon 및 최신 이메일을 그대로 반영.
- 본문 5페이지와 참고문헌 1페이지, Overleaf Errors 0 / Warnings 0 / Info 0. 전체 페이지 렌더링 점검 완료.
- 최종 PDF와 제출 ZIP을 갱신하여 이전 작성자 정렬 PDF 다운로드 미완료 상태도 해결. 한국어 번역 PDF는 이 배치 수정의 대상에 포함하지 않음.
