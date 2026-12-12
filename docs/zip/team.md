# DataSense: IoT 공격 탐지·경보 시스템

IoT 장비의 트래픽을 1초마다 분석해 공격과 그 종류를 찾고, 확실한 공격만 소리로 알리는 시스템입니다. 차단은 사람이 결정합니다.

| 공격 탐지율 | 일반 장비 / 스마트 플러그 | 종류 정확도 | 소리 오경보 |
|---|---|---|---|
| 81.5% | 95.7% / 54.0% | 97.1% | 0건 (정상 1시간) |

정유 공장 가상 시나리오 300개(공격 약 17만 회)의 결과입니다. 정상 데이터가 1시간뿐이라 하루 오경보는 아직 검증하지 못했습니다.

## 폴더 구성

```text
datasense/
├─ README.md        지금 보는 문서
├─ docs/            TEAM_GUIDE(전체 설명, 먼저 읽기), SCENARIO(공장 시나리오),
│                   REPORT(상세 수치), PLAN(최초 기획)
├─ models/          학습된 모델 20개와 설명
└─ system/          최종 시스템, 관리자 화면, 코드, 실행 결과와 설명
```

`models`와 `system`은 **나란히 두어야** 합니다. 코드가 옆의 `models` 폴더에서 모델을 찾습니다.

## 1. 화면부터 보기 (설치 필요 없음, 2분)

**압축을 먼저 푼 뒤** [system/dashboard/index.html](../../dashboard/index.html)을 Chrome이나 Edge로 엽니다. 압축 파일 안에서 바로 열면 작동하지 않습니다.

1. **처음부터**를 누르고 속도를 20배로 바꿔 **재생**합니다. 처음 6분은 평상시입니다.
2. **다음 소리 알림**을 누르면 공격이 탐지된 순간으로 갑니다.
3. 3D 공장은 드래그로 돌리고, 장비나 장소를 눌러 볼 수 있습니다.
4. **공격 데이터** 탭에서 실제로 들어간 DataSense 값을 봅니다.

이 화면은 저장된 실행 결과를 재생합니다. 모델이 바로 판정하는 시연은 3번을 보세요.

## 2. 궁금한 것에 따라 읽기

| 궁금한 것 | 문서 |
|---|---|
| 전체 내용, 한계, 발표할 때 주의할 표현 | [TEAM_GUIDE.md](../TEAM_GUIDE.md) |
| 모델의 역할, 입력, 성능, 사용 방법 | [models/README.md](../MODELS.md) |
| 시스템의 판정 기준, 실행 방법 | [system/README.md](../SYSTEM.md) |

## 3. 코드 실행하기 (선택)

Python 3.13을 권장합니다. **`system` 폴더에서** 터미널을 열고 실행합니다.

```powershell
pip install -r requirements.txt
```

**실시간 시연:** 저장된 트래픽을 1초마다 흘려 보내고 모델이 그 자리에서 판정합니다. 화면에서 공격 버튼을 누를 수 있습니다. 윈도우에서는 `system` 폴더의 `2_live.bat`을 더블클릭해도 됩니다. 자세한 설명은 [system/README.md](../SYSTEM.md)에 있습니다.

```powershell
python src/live_server.py
```

모델이 예시 데이터를 판정합니다(몇 초).

```powershell
python src/inference.py --k 1 --csv sample/attack_1sec.csv
```

최종 시스템을 정유 공장 시나리오에 실행합니다(1~4분).

```powershell
python src/run_factory_staged.py
```

## 4. 이 묶음에 없는 것

원본 CSV(약 3GB)와 큰 중간 결과는 뺐습니다. 모델을 다시 학습할 때만 필요합니다. `.joblib`과 `.pkl`은 열 때 코드가 실행될 수 있는 형식이므로 팀에서 직접 받은 파일만 여세요. 데이터 출처는 DataSense(CIC IoT 2025)입니다.
