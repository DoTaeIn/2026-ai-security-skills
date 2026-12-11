# RefineryWatch 실험 재현

DataSense 팀 집계에서 1~10초용 이진 모델 B 10개와 BENIGN 포함 8클래스 모델 M 10개를 학습한다. 캡처 단위의 검증에서 관문을 선택하고 별도 시험 분할에서 원안·선택안·단독 모델을 비교한다. [실험보고서](실험보고서.md)

## 입력과 실행

이 실험에는 팀이 사용한 `combined_dataset.csv`가 필요하다. 파일 크기는 3,302,457,978바이트이고 SHA-256은 `4db33c7b73a6e715d1b4484f4d4c77747a5e9355abf70c394c043cd27579a9f9`이다. 아래 공식 배포 페이지는 원 데이터셋의 출처이며, 팀 집계본과의 파일 일치 여부는 해시로 확인한다. [UNB DataSense 데이터셋](https://www.unb.ca/cic/datasets/iiot-dataset-2025.html) · [Firouzi 외, 2025](https://doi.org/10.3390/electronics14204095)

이 폴더에서 Python 3.12 환경을 만든다. 기본 출력 폴더는 `rebuilt`이며, 별도의 새 폴더를 둘째 인자로 줄 수 있다. 원본은 읽기 전용으로 사용한다.

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
REFINERYWATCH_PYTHON=.venv/bin/python ./reproduce.sh /path/to/combined_dataset.csv
```

실험 환경은 Python 3.12.13, NumPy 2.5.4, pandas 3.1.0, scikit-learn 1.9.1이었다. Mac의 4개 학습 작업에서 CSV 해시, 파싱, 그룹 이용 분할, 20개 모델 학습 및 확률 저장까지 약 13초를 기록했다. 전체 정책 집계와 재생 파일 생성은 이어서 실행된다. 모델과 원장을 재생성하고 스칼라 관문 계산으로 검증·시험의 판정 건수 및 재생의 행·시각·점수를 검산한다.

## 결과

검증에서 7,821쌍 중 보호 조건을 충족하는 2,614쌍을 비교해 0.115·0.93을 골랐다. 검토 비용을 두 배로 놓으면 0.145·0.93, 정상 긴급과 주의의 비용을 동일하게 두면 0.145·0.46이 선택된다. 시험 120,552행에서 원안 대비 공격 미탐은 1,232→1,200행, 정상 긴급은 1,723→441행, CAUTION은 23,664→25,281행이었다. 정상의 긴급·주의를 함께 병합한 통지 구간은 두 방식 모두 2,506개였다. 정상 시험 자료는 동일 녹화 하나에서 잡은 12분 블록이다. 현장별 정상 운영 부하는 별도 검증이 필요하다.

| 파일 | 내용 |
| --- | --- |
| [summary.json](results/summary.json) | 검증·시험의 창, 캡처, 장비 기록, 병합 구간 |
| [locked_policy.json](results/locked_policy.json) · [validation_grid.csv](results/validation_grid.csv) | 검증에서 고정한 정책과 7,821쌍의 비교 |
| [test_by_k.csv](results/test_by_k.csv) · [test_by_class.csv](results/test_by_class.csv) · [test_by_k_and_class.csv](results/test_by_k_and_class.csv) | 시험 길이, 종류, 길이×종류 집계 |
| [test_routes.csv](results/test_routes.csv) · [score_confidence.csv](results/score_confidence.csv) | 판정 분기별 건수, 확률 분위수, Brier 및 ECE |
| [model_manifest.json](results/model_manifest.json) · [model_metrics_by_k.csv](results/model_metrics_by_k.csv) | 모델 후보와 선택, 저장 모델 해시, 길이별 진단 |
| [feature_importance.csv](results/feature_importance.csv) · [test_multi_confusion.csv](results/test_multi_confusion.csv) | 특징별 불순도 감소와 8클래스 예측 혼동표 |
| [source_audit.json](results/source_audit.json) · [coverage.csv](results/coverage.csv) | 원본 해시·행·제외 사유와 분할별 범위 |
| [replay.json](results/replay.json) | 한 장비·한 길이의 실제 시험 창과 동일 시작 시각의 1–10초 예제 |

로컬 재현에서는 훈련 모델, 전체 8클래스 점수 원장, 캡처 경계, 장비·캡처 단위 원장도 생성한다. 전체 행 원장의 장비는 별칭이고 캡처의 원본 라벨과 장비 주소 열은 저장하지 않는다. 버전 관리에서는 해당 원장과 모델 바이너리를 제외한다.
