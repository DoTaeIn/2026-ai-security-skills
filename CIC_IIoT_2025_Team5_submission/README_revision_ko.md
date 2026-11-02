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
- 기존 실험 수치·표 데이터·PDF 그래프 원본 유지. 실험 재계산 없음.
- 본문 현재시제, 약어 최초 정의, 문장 분리, 표·그림 참조 및 caption/label 점검.
- 지표는 소수점 두 자리 유지. 0.995, 0.999, 0.319는 구별에 필요한 세 자리 유지.
- 작성자 정보는 사용자 요청에 따라 수정하지 않음. Student1·Student2는 제출 전에 사용자가 확정해야 함.
- 과제 공지에 따라 참고문헌 제외 본문 최대 5페이지. 최종 PDF는 본문 5페이지와 참고문헌 1페이지.

## 제출 파일

과제 제출 ZIP 하나에 생성된 PDF와 전체 LaTeX 소스를 함께 포함해야 함. Overleaf에서 Recompile 후 PDF와 source (.zip)를 각각 내려받아 같은 ZIP으로 묶을 수 있음.
이 저장소의 submission 폴더에는 소스와 PDF를 보관함. CIC_IIoT_2025_Team5_submission.zip은 PDF와 전체 LaTeX 소스를 함께 담은 과제 제출용 패키지. source.zip은 Overleaf 소스 백업용.
