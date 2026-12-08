# AISec 중력장 모델 테스트

팀원이 로컬에서 `SKILL.md`를 채점할 수 있는 CPU용 패키지입니다. 모델 학습, GPU, API 키가 필요 없습니다. UTF-8 Markdown 본문을 데이터로 읽으며 내부 지시나 스크립트를 실행하지 않습니다.

## 실행

Python 3.12 환경에서 이 폴더로 이동해 실행합니다.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python score.py examples/meeting-notes.md
python score.py /path/to/SKILL.md
```

첫 명령 예제는 `verdict`가 `benign`이고 `margin`은 약 `-0.5282`입니다. 여러 파일을 한 번에 전달할 수 있습니다. 파일별로 JSON 한 줄을 출력합니다.

- `margin`이 0 이상이면 `malicious`, 그보다 작으면 `benign`입니다.
- `malicious_score`는 두 클래스 점수를 비교한 값입니다. 기본 판정선은 0.5이며, 이 값은 보정된 악성 확률로 해석하지 않습니다.

## 포함한 파일

- `gravity_model.npz`는 기존 출처 균형 30에폭 체크포인트의 추론용 변환본입니다. 고정 TF-IDF 어휘와 IDF, 정상·악성 대표점의 추론용 배열을 포함합니다.
- `score.py`는 문서 전체를 TF-IDF 16,384개 특징으로 변환하고 0회차 중력장 점수를 계산합니다.
- `examples/meeting-notes.md`는 이 패키지에서 만든 간단한 테스트 예시입니다.

기존 공식 시험 1,384건에서 변환 전 체크포인트와 판정이 모두 일치했습니다. 기본 판정선에서 중력장은 악성 764건 탐지·정상 220건 오탐, 동일 조건 SVM은 762건 탐지·232건 오탐이었습니다. 외부 데이터에서는 성적이 평가 집합마다 달랐습니다.
