# 실행 코드와 재현

포스터와 웹 문서는 한 폴더에서 오프라인으로 작동합니다. 시연 코드는 상위 폴더의 dashboard.html, assets/engine.js, assets/console.js, assets/refinery.js입니다. WebGL 기하 모형에는 소프트웨어 3D 대체 렌더러도 들어 있습니다. 트리 구조 파일 assets/trees.js는 2회차의 B1~B10과 M1~M10에서 내보낸 값입니다.

## 코드만으로 실험 재현하기

1. [집계 CSV](https://www.kaggle.com/datasets/muhammadirfangull/cic-iiot-2025)와 [공식 데이터 설명](https://www.unb.ca/cic/datasets/iiot-dataset-2025.html)을 확인합니다. 팀 파일은 combined_dataset.csv이며 SHA-256은 상위 evidence/input_audit.json에 있습니다.
2. Python 3.12에서 아래 명령을 순서대로 실행합니다. 현재 위치는 이 README가 있는 source 폴더입니다. 기존 작업 결과를 보존하기 위해 출력이 없는 rebuild 폴더를 사용합니다.
3. run.py는 원본의 특징·수집 경계를 검산하고 기존 방식과 팀원 원안의 모델을 훈련합니다. 마지막에 전체 시험 행을 다시 추론해 원장과 대조합니다. 3.3GB 원본을 여러 번 읽으므로 브라우저 시연만 볼 때는 이 과정이 필요하지 않습니다.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r rebuild/requirements.txt
.venv/bin/python rebuild/run.py /path/to/combined_dataset.csv
.venv/bin/python rebuild/experiment/gate.py rebuild/experiment/results/example.csv --method original
```

재현이 끝나면 다음 명령으로 실제 시험 행의 로컬 시연을 만들 수 있습니다. assets/cases.js, assets/trees.js와 evidence 디렉터리의 시연 검산 자료를 생성합니다. source/synthetic_cases.js는 별도로 작성한 합성 시연 생성기입니다. 합성 입력은 고정 난수 시드와 임의 범위에서 만들며 시험 데이터 식별자나 원본 시각이 없습니다. 판정 예시를 보여주기 위해 출력에 따라 사례를 골랐으므로 성능 평가는 제공된 전체 시험 표를 사용하세요.

```sh
.venv/bin/python export_demo.py rebuild/experiment /path/to/combined_dataset.csv
```

팀 로컬 패키지에는 원래 디렉터리 구조의 실험 코드와 기존 분할 메타데이터를 담은 experiment.zip도 포함했습니다. 공개 브랜치에서는 rebuild/run.py로 분할과 비교 원장을 로컬에서 다시 생성합니다.
