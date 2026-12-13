# 모델 설명

LightGBM 모델 20개입니다. 1초부터 10초까지 길이마다 2개씩 있습니다.

| 파일 | 하는 일 | 출력 |
|---|---|---|
| `{k}s/binary_{k}s.joblib` | k초 트래픽이 공격인지 판정 | 공격 확률 |
| `{k}s/multi_{k}s.joblib` | 정상과 공격 7종을 구분 | 8가지 각각의 확률 |
| `{k}s/thresholds.json` | `inference.py`의 판정 기준 | 최종 시스템은 쓰지 않음 |

공격 7종: recon(정찰), bruteforce(비밀번호 대입), web(웹 공격), mitm(중간자 공격), malware(악성코드), dos, ddos

## 입력

한 줄은 장비 1대의 k초 트래픽을 요약한 숫자입니다. DataSense의 71개 값에 계산으로 만든 13개를 더해 **84개**를 씁니다. 13개는 코드가 자동으로 만듭니다.

- IP, MAC, 장비 이름, 시간, 라벨은 입력에 넣지 않습니다.
- 트래픽이 전혀 없는 줄(모든 값이 0)은 모델에 넣지 않고 `NO_TRAFFIC`으로 처리합니다.
- **k초 모델에는 k초로 요약한 데이터를 넣어야 합니다.** 1초 데이터를 3초 모델에 넣으면 안 됩니다.

## 성능

| k | binary F2 (교차 검증) | multi Macro-F1 (교차 검증) | multi Macro-F1 (Test) |
|---:|---:|---:|---:|
| **1** | 0.973 | **0.956** | 0.954 |
| 2 | 0.968 | 0.952 | 0.953 |
| 3 | 0.965 | 0.951 | 0.962 |
| 4 | 0.966 | 0.947 | 0.959 |
| 5 | 0.967 | 0.947 | 0.947 |
| 6 | 0.963 | 0.948 | 0.942 |
| 7 | 0.967 | 0.945 | 0.938 |
| 8 | 0.973 | 0.951 | 0.930 |
| 9 | 0.983 | 0.955 | 0.928 |
| 10 | **0.984** | 0.946 | 0.935 |

- F2는 공격을 놓치지 않는 것을 더 중요하게 본 점수이고, Macro-F1은 모든 종류를 같은 비중으로 평균한 점수입니다. 둘 다 1에 가까울수록 좋습니다.
- 8~10초는 표본이 적어 결과가 불안정합니다.
- Test는 이미 모두 사용했습니다. **모델을 고르거나 기준을 바꾸는 데 다시 쓰면 안 됩니다.**

## 사용 방법

공유 zip에서는 `system` 폴더에서 실행합니다.

```powershell
python src/inference.py --k 1 --csv sample/attack_1sec.csv
```

코드에서 직접 부를 때는 이렇게 씁니다.

```python
import sys
import pandas as pd

sys.path.insert(0, "src")
from inference import load_models, predict

binary, multi = load_models(1)                  # 1초 모델 2개
raw = pd.read_csv("sample/attack_1sec.csv")     # DataSense 형식의 1초 데이터
result = predict(raw, 1, binary, multi)
print(result[["binary_prob", "verdict", "attack_type"]].head())
```

`binary_prob`는 공격 확률, `verdict`는 판정(`NORMAL`, `CAUTION`, `ATTACK`, `NO_TRAFFIC`), `attack_type`은 공격 종류입니다. 예시 데이터에는 모델이 학습한 행이 섞여 있으므로 **이 결과를 성능으로 쓰지 마세요.**

## 주의할 점

- [requirements.txt](../system/requirements.txt)와 같은 패키지 버전에서 여세요. 버전이 다르면 열리지 않거나 경고가 날 수 있습니다.
- `.joblib`은 열 때 코드가 실행될 수 있는 형식입니다. 팀에서 직접 받은 파일만 여세요.
- 시나리오 성능(탐지율 81.5%)은 이 20개로 잰 것이 아닙니다. 이유는 [시스템 설명](../system/README.md)에 있습니다.
- 실시간 시연은 이 20개가 아니라, 시연 데이터를 학습에서 뺀 별도의 모델 20개를 씁니다.
- 정상 데이터가 하루 중 1시간뿐입니다. 새 장비에서는 오경보가 크게 늘 수 있습니다([TEAM_GUIDE.md](../docs/TEAM_GUIDE.md) §8).
