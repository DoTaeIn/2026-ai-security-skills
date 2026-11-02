# Overleaf 수정 내역 (2026-11-02)

- 수정 대상: https://www.overleaf.com/project/6ae7ddeae86458698345a179 (DataSense_Overleaf_rev2).
- 기준: 정지윤본의 복사본. 비교용 안진본은 ahnjin 브랜치 0b52574.
- 과제 공지: 참고문헌 제외 최대 5페이지, PDF와 모든 LaTeX 소스를 하나의 ZIP에 포함.
- 최종 검증: PDF 총 6페이지 = 본문 5페이지 + 참고문헌 1페이지. Errors 0, Warnings 0, Info 0.
- 6페이지에는 참고문헌만 있고 본문 내용은 5페이지에서 종료. 모든 페이지를 PNG로 렌더링해 잘림/배치 확인.
- 최종 제출 패키지: CIC_IIoT_2025_Team5_submission.zip (PDF + 소스 33개). source.zip은 소스만 담은 백업.
- 정지윤본의 템플릿/폰트/여백/연속 논문 구성 유지. 그림 1은 원래 [!t], 높이 0.32 textheight, 간격 3pt로 복원.
- 그림 1의 subfigure별 caption/label은 유지. 표/지표/그래프 파일 및 데이터는 변경하지 않음.
- 작성자 config.tex는 원본과 바이트 단위로 동일. Student1/Student2는 사용자가 추후 확정.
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

overleaf_revision.patch는 정지윤 원본 대비 최종 수정본의 문장/코드 차이를 보존. 메인 파일의 차이는 끝부분 빈 줄 1개뿐.
