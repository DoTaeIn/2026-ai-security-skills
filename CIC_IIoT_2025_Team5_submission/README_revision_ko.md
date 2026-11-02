# DataSense 제출용 수정 내역

수정 기준: 정지윤본의 복사 프로젝트 DataSense_Overleaf_rev2.
수정일: 2026-11-02 (Asia/Seoul).
메인 파일: iclr2027_conference.tex.

## 본문 변경

- sections/01_overview_collection.tex: MQTT/Filebeat와 TShark를 이용한 수집 방법, TCP·SYN 최초 약어 정의를 보완하고 긴 문장을 나눔.
- sections/02_preprocessing.tex: DT·macro-F1·FPR을 첫 사용에서 설명. 그림 1의 세 패널을 subfigure로 통일하고 각 caption/label을 지정. 장비별 공격 분포 패널은 정지윤본의 크기와 상단 배치로 복원.
- sections/03_analysis.tex: SYN 중복 풀이를 정리. Historical47 설명을 현재 평가 조건 설명으로 연결.
- sections/04_baseline.tex: Historical47의 과거 특징 선정과 현재 시간 분할 평가를 구분. 현재 학습 데이터만으로 특징 목록을 선정한 것이 아니라는 한계를 명시.
- sections/05_discussion.tex: 초기·최종 실험 조건 차이, 점수 차이의 인과 해석 한계, 일반화 한계, 별도 효율성 측정 필요성을 보완. 현재시제와 짧은 문장으로 정리.

## 유의사항 점검

- 지정 템플릿·과목명·기본 본문 폰트 및 참고문헌 출력 명령 유지.
- 기존 실험 수치와 표 데이터를 유지. 성능 그래프 두 개는 축 생략 표시를 추가해 다시 그림. 실험 재계산 없음.
- 본문 현재시제, 약어 최초 정의, 문장 분리, 표·그림 참조 및 caption/label 점검.
- 지표는 소수점 두 자리 유지. 0.995, 0.999, 0.319는 구별에 필요한 세 자리 유지.
- 사용자가 Overleaf에 입력한 최신 작성자 정보를 그대로 반영. 이름·이메일은 임의로 수정하지 않음.
- 과제 공지에 따라 참고문헌 제외 본문 최대 5페이지. 최종 PDF는 본문 5페이지와 참고문헌 1페이지.

## 제출 파일

과제 제출 ZIP 하나에 생성된 PDF와 전체 LaTeX 소스를 함께 포함해야 함. Overleaf에서 Recompile 후 PDF와 source (.zip)를 각각 내려받아 같은 ZIP으로 묶을 수 있음.
이 저장소의 submission 폴더에는 소스와 PDF를 보관함. CIC_IIoT_2025_Team5_submission.zip은 PDF와 전체 LaTeX 소스를 함께 담은 과제 제출용 패키지. source.zip은 Overleaf 소스 백업용.

## 2026-11-02 성능 그래프와 첫 페이지 간격 수정

- 그림 4(a): y축 0–5%를 남기고 5–75%를 물결표로 생략. 주 구간은 75–100%.
- 그림 4(b): x축 0–5%를 남기고 5–90%를 물결표로 생략. 주 구간은 90–100%.
- 두 그래프의 수치·색상·글자 크기·외곽 크기는 유지. 생략 구간을 그림 4 캡션에 명시.
- title_spacing.tex: 작성자 행 사이의 strut을 24pt에서 10pt로, 제목 블록 하단 간격을 0.3in에서 0.05in으로 축소.
- iclr2027_conference.tex: 제목 앞의 세로 공백을 0.15in 줄임. 기본 글꼴과 본문 여백은 유지.
- 결론 sections/05_discussion.tex는 이 수정 작업 전 원문과 완전히 동일하게 유지.
- 최종 검증: 본문 5페이지 + 참고문헌 1페이지, Overleaf Errors 0 / Warnings 0 / Info 0.
- figure_data/performance_plot_data.json과 scripts/rebuild_performance_figures.py는 성능 그래프 재현용 자료.

## 작성자 칸 정렬

- config.tex의 작성자 블록을 동일한 폭의 2열·2행 표로 정렬.
- 이름·소속·이메일의 내용과 글자 크기를 유지하고, 이름만 기존처럼 굵게 표시.
- 각 열에서 위아래 작성자 정보의 시작 위치를 통일.

## 그림 2·3과 3.2절의 순서 수정

- 그림 2·3이 3.2 Baseline Performance보다 먼저 나오도록 placeins의 FloatBarrier를 추가.
- 최종 PDF 4페이지에서 그림 2 → 그림 3 → 3.2절 순서로 배치.
- 본문 5페이지를 유지하도록 문단 간격을 6pt에서 2pt로, 그림 2의 각 패널 폭을 0.48에서 0.40 linewidth로 조정하고 두 패널을 가운데 배치.
- 그림 3의 크기와 본문 글꼴·여백, 본문·결론의 문장과 수치는 유지.
- 사용자가 갱신한 최신 작성자 이름·이메일을 그대로 동기화.
- 이전에 미완료였던 작성자 정렬 PDF 저장을 이번 PDF·제출 ZIP 갱신으로 완료.
- 최종 PDF: 본문 5페이지 + 참고문헌 1페이지. Errors / Warnings / Info 모두 0.
