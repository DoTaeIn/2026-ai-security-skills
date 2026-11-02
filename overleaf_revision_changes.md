# Overleaf 수정 내역 (2026-11-02)

- 수정 대상: https://www.overleaf.com/project/6ae7ddeae86458698345a179
- 기준: 정지윤본을 복사한 수정 전 ZIP. 안진본은 ahnjin 브랜치 0b52574.
- 저장 위치: CIC_IIoT_2025_Team5_submission/ (기존 초안과 분석 노트북 보존).
- 작성자 config.tex는 바이트 단위로 동일. 작성자 확정은 사용자가 진행.
- Overleaf 최종 검증: Errors 0, Warnings 0, Info 0. PDF 7페이지(본문 6 + 참고문헌 1).
- PDF 모든 페이지 렌더링 확인. 그림 1(c)는 가독성을 위해 높이 제한을 0.32에서 0.42 textheight로 확대.
- 기존 표 수치, 그래프 데이터 및 파일, 참고문헌 항목은 유지. 새 실험 수행 없음.
- Google Scholar에서 기존 두 논문의 인용→BibTeX 메타데이터 대조 완료.
- 서식 준수: 현재시제, 약어 첫 정의, 문장 분리, subfigure별 caption/label, 기본 템플릿/폰트/과목명 유지.
- 지표 두 자리 유지. 상관계수·선정 임계값의 구별에 필요한 0.995/0.999/0.319는 세 자리 유지.
- 튜토리얼/전사문에서 페이지 제한은 확인되지 않음. 별도 과제 공지의 분량 제한은 추가 확인 필요.

## 파일별 수정 위치

### sections/01_overview_collection.tex
- L16: `Sensor logs use MQTT (Message Queuing Telemetry Transport) and Filebeat.`
- L21: `TCP (Transmission Control Protocol) SYN (Synchronize) flag count reflects connection attempts.`
- L6: `The 685,671 rows represent observation windows rather than independent attacks.`

### sections/02_preprocessing.tex
- L10: `Table~\ref{tab:zero-policy} compares both training policies for a DT (Decision Tree) on the same complete test set of one-second windows.`
- L19: `We identify 937 time-contiguous capture segments from records with the same detailed capture label (\texttt{label\_full}).`
- L35: `\begin{figure}[!htbp]`
- L51: `\includegraphics[width=\linewidth,height=0.42\textheight,keepaspectratio]{figs/01c_device_attack_distribution.pdf}`
- L54: `\caption{\textbf{Data composition at one second.} Panels (a) and (b) show class counts and device coverage. Panel (c) shows the attack categories among the 15 devices with the most attack windows. Counts represent observation windows rather than independent attacks.}`

### sections/03_analysis.tex
- L9: `Figure~\ref{fig:feature-distributions} compares destination packet counts and counts of SYN flags across classes in the ten-second training data.`
- L67: `Historical47 is a fixed set of 47 features from earlier exploration at ten seconds.`

### sections/04_baseline.tex
- L1: `\subsection{Baseline Performance}\label{sec:baseline}`
- L29: `The Historical47 results in Table~\ref{tab:baseline} use the current temporal evaluation protocol.`
- L30: `However, the feature list comes from earlier exploration at ten seconds rather than selection using only the current training data.`
- L34: `Longer windows do not improve performance monotonically.`

### sections/05_discussion.tex
- L12: `The initial exploration uses data at ten seconds, excludes all-zero windows, and applies a stratified random 80/20 split.`
- L21: `Fewer features do not by themselves establish lower runtime, memory use, or deployment latency.`
- L24: `Our temporal split evaluates later windows from the same capture segments rather than entirely unseen sessions or devices.`
- L25: `The supplied file contains only one benign capture segment, and web observations are concentrated on \texttt{edge1}.`
- L28: `Validation on independent sessions and uncertainty estimates remain necessary.`

## 수정 취지

1. 수집 도구와 데이터 특징의 의미를 명시하고 긴 문장을 분리.
2. DT·macro-F1·FPR·TCP·SYN·MQTT를 첫 사용에서 설명.
3. 그림 1의 수동 minipage 표기를 세 subfigure로 변경하고 각 caption/label 지정.
4. Historical47의 과거 선정 경위와 현재 시간 분할 평가를 구분. 학습 데이터만으로 선정한 집합으로 오해하지 않도록 설명.
5. 초기/최종 분석의 데이터·0구간 처리·분할 조건이 다르므로 점수 차이를 특징 감소의 효과로 단정할 수 없음을 추가.
6. 하나의 benign 수집 구간과 edge1의 web 집중, 숫자 특징에 남는 장비 패턴, 독립 세션/새 환경에 대한 일반화 한계를 명시.
7. 특징 수 감소와 실행 시간·메모리·지연 개선을 구분하고 별도 측정 필요성을 명시.
8. README_revision_ko.md를 이번 수정과 남은 작성자 확정 사항에 맞게 갱신.

## 파일 차이

정확한 문장 전후 차이는 overleaf_revision.patch에서 확인. 메인 파일의 변경은 끝부분 빈 줄 1개뿐이며 렌더링 내용은 동일.
