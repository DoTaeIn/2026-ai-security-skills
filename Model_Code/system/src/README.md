# src — 코드 파일 안내

`src` 안의 파이썬 파일이 각각 무엇을 하는지 정리한 문서입니다. 모든 명령은 **프로젝트 폴더(`datasense`)에서** 실행합니다.

파일은 쓰임에 따라 다섯 가지로 나뉩니다.

| 구분 | 파일 수 | 설명 |
|---|---:|---|
| [1. 공통](#1-공통) | 2 | 모든 코드가 쓰는 전처리와 모델 설정 |
| [2. 모델 20개](#2-모델-20개-b1b10-m1m10) | 4 | b1~b10, m1~m10 학습과 평가 |
| [3. 경보 시스템](#3-경보-시스템) | 15 | 최종 시스템(단계별 계층형)과 그 평가 |
| [4. 시연 2가지](#4-시연-2가지) | 5 | 기록 재생 화면, 실시간 시연 |
| [5. 최종 시스템에 쓰지 않는 파일](#5-최종-시스템에-쓰지-않는-파일) | 11 | 분석, 이전 시스템, 문서 도구, `legacy/` |

**용어**
- **b 모델 (binary_k):** k초 트래픽을 보고 공격인지 정상인지 판단하는 모델. k는 1~10초.
- **m 모델 (multi_k):** k초 트래픽을 보고 정상 + 공격 7종 중 무엇인지 판단하는 모델.
- **교차 검증 (CV):** 데이터를 5묶음으로 나눠, 한 묶음씩 돌아가며 평가에 쓰고 나머지로 학습하는 방법.
- **교차 예측:** 교차 검증으로 얻은 "그 행을 학습하지 않은 모델의 확률". 시스템 평가는 모두 이 확률로 했습니다.
- **무트래픽 행:** 모든 값이 0인 행(장비가 아무것도 주고받지 않은 구간). 학습·평가에서 빼고 판정하지 않습니다.

---

## 1. 공통

| 파일 | 하는 일 |
|---|---|
| `preprocess.py` | 원본 CSV 읽기, 무트래픽·중복·라벨 충돌 제거, 식별 정보 17열 제외, 30초 묶음으로 학습/검증/시험 분할, 경계 행 제거, 파생 피처 13개 만들기 |
| `modeling.py` | LightGBM 설정(`BASE_PARAMS`), 모델 만들기(`lgbm`), 조기 종료 학습(`fit_es`), 평가 지표(`bin_metrics`, `multi_metrics`) |

- 원본 데이터 위치: `attack_data/attack_samples_{k}sec.csv`, `benign_data/benign_samples_{k}sec.csv`
- 직접 실행하는 파일이 아니라, 다른 파일이 불러 씁니다.

## 2. 모델 20개 (b1~b10, m1~m10)

| 파일 | 하는 일 | 실행 | 산출물 |
|---|---|---|---|
| `train_binary.py` | b1~b10 학습·저장 | `python src/train_binary.py` | `artifacts/models/{k}s/binary_{k}s.joblib` |
| `train_multi.py` | m1~m10 학습·저장 | `python src/train_multi.py` | `artifacts/models/{k}s/multi_{k}s.joblib` |
| `cv_all_windows.py` | 1~10초 모델의 5-fold 교차 검증. `--group scenario`는 처음 보는 공격 기록으로 평가 | `python src/cv_all_windows.py`<br>`python src/cv_all_windows.py --group scenario` | `artifacts/reports/cv/`, `cv_scenario/` |
| `final_test.py` | 시험 세트로 최종 1회 평가 | **다시 실행하지 않음** | `artifacts/reports/test/` |

- `--k 1 9 10`처럼 길이를 골라 실행할 수 있습니다. 생략하면 1~10초 모두.
- `final_test.py`는 이미 한 번 실행해 잠가 두었습니다(`LOCK` 파일). 시험 세트를 다시 쓰면 점수를 믿을 수 없게 되므로 다시 돌리지 않습니다. 이 파일은 5장의 이전 시스템 파일(`hierarchy.py`, `inference.py`, `evaluate_pipeline.py`)을 불러옵니다.

## 3. 경보 시스템

최종 시스템은 **단계별 계층형**입니다. 1초 판정이 애매하면 1초씩 더 모아 2초, 3초 … 10초 모델로 다시 봅니다.

### 3-1. 최종 시스템과 평가

| 파일 | 하는 일 | 실행 | 산출물 |
|---|---|---|---|
| `scenario_data.py` | 시스템 평가용 데이터 분리 규칙 (정상 1시간을 12분씩 등) | 직접 실행하지 않음 | — |
| `scenario_cv.py` | 모델 20개를 5회차 다시 학습해 모든 행의 교차 예측 만들기. `--group variant`는 처음 보는 공격 변형, `--group device`는 처음 보는 장비 | `python src/scenario_cv.py --ks 1 2 3 4 5 6 7 8 9 10` | `artifacts/scenario/cv/{k}s.pkl`, `cv_variant/`, `cv_device/` |
| `staged.py` | **최종 판정 규칙(단계별 계층형).** 기준값을 교차 검증으로 골라 저장 | `python src/staged.py` | `artifacts/scenario/policy_staged.json`, `cv/staged_compare.csv` |
| `alerting.py` | 1초 판정을 사건으로 묶기, 위험도 점수, 소리 알림 기준(0.998), 소리 묶기(같은 구역·종류 10분) | 직접 실행하지 않음 | — |
| `factory_scenario.py` | 정유 공장 1시간 시나리오 만들기 (장비 38대, 공격 일정) | `python src/factory_scenario.py` | `artifacts/scenario/factory/{devices, schedule, timeline}` |
| `run_factory_staged.py` | 공장 시나리오에 최종 시스템 실행 | `python src/run_factory_staged.py` | `artifacts/scenario/factory/staged_*` |
| `mass_eval.py` | 시나리오 300개로 평가 (학습하지 않은 공격, 처음 보는 변형, 처음 보는 장비) | `python src/mass_eval.py --n 300` | `artifacts/scenario/mass/` |
| `install_learning.py` | 새 장비의 정상 트래픽을 N분 학습하면 오경보가 얼마나 줄어드는지 | `python src/install_learning.py --train`<br>`python src/install_learning.py --eval --n 100` | `artifacts/scenario/install/` |
| `ring_sweep.py` | 소리 알림 기준 0.998을 정한 근거 | `python src/ring_sweep.py` | `artifacts/scenario/cv/ring_sweep.csv` |
| `alert_grouping.py` | 소리 알림을 묶는 방법을 정한 근거 (468번 → 86번) | `python src/alert_grouping.py` | `artifacts/scenario/factory/grouping.csv` |

### 3-2. 함께 있어야 하는 파일

아래 파일은 최종 시스템을 고르기 전 **비교 실험**에 쓴 것입니다. 하지만 최종 코드가 그 안의 함수를 불러오므로 지우면 안 됩니다.

| 파일 | 원래 하던 일 | 최종 코드가 가져다 쓰는 것 |
|---|---|---|
| `compare_configs.py` | 경보 구성 5가지 비교 (1초만, 1초 계층형, 확률 합치기 등) | 탐지·사건 세기 `hits`, `n_incidents` (`staged.py`, `mass_eval.py`), 평가 틀 `Fold` (`ring_sweep.py`) |
| `cumulative.py` | 누적 계층 (1초 → 10초로 쌓기) | 평가 틀 `Fold`, 데이터 묶음 `Source`, 무트래픽 표시 `mask_silent` (`staged.py`, `mass_eval.py`, `run_factory_staged.py`, `install_learning.py`) |
| `simulate_factory.py` | 초기 공장 재생 시뮬레이션 | 공격 사이 최소 간격 `MIN_GAP` (`compare_configs.py`, `cumulative.py`) |
| `run_factory.py` | 이전 구성(1초 규칙 + 누적)으로 공장 시나리오 실행 | k초 행 찾기 `cumulative_windows`, 공격과 경보 맞추기 `match` (`run_factory_staged.py`) |
| `alert_load.py` | 관리자 부담 측정 (어떤 경보를 소리로 알릴지) | 오경보 0건일 때 시간당 상한 계산 `poisson_upper` (`ring_sweep.py`, `mass_eval.py`, `install_learning.py`) |

## 4. 시연 2가지

| 파일 | 시연 | 하는 일 | 실행 | 산출물 |
|---|---|---|---|---|
| `export_dashboard.py` | 기록 재생 | `run_factory_staged.py`의 결과를 화면용 데이터로 변환 | `python src/export_dashboard.py` | `dashboard/data.js` |
| `export_attack_rows.py` | 기록 재생 | 화면에서 공격 행의 원본 값 71개와 정상 범위 보여 주기 | `python src/export_attack_rows.py` | `dashboard/attack_rows.js` |
| `live_prepare.py` | 실시간 | 시연 구간 12분을 뺀 데이터로 모델 20개 학습, 흘려 보낼 트래픽 준비 | `python src/live_prepare.py` | `artifacts/live/` |
| `live_engine.py` | 실시간 | 1초마다 그 초까지의 트래픽만 보고 판정 (규칙은 `staged.py`, `alerting.py`와 같음) | 직접 실행하지 않음 | — |
| `live_server.py` | 실시간 | 판정 결과를 관리자 화면에 보내는 서버 (이 컴퓨터에서만 접속) | `python src/live_server.py` 또는 `2_live.bat` | http://127.0.0.1:8770 |

- 기록 재생은 `1_replay.bat`으로 엽니다(`dashboard/index.html`).
- 실시간 시연은 저장된 DataSense 트래픽을 1초씩 흘려 보내는 것이며, 실제 네트워크 패킷을 수집하지 않습니다.

## 5. 최종 시스템에 쓰지 않는 파일

### 분석·점검

| 파일 | 하는 일 |
|---|---|
| `eda.py` | 데이터 점검: 결측, 라벨 분포, 누수 의심 열, 중복 → `artifacts/reports/eda_{k}s/` |
| `check_windows.py` | 1~10초 파일이 같은 트래픽을 길이만 바꿔 묶은 것인지 확인 → `artifacts/reports/window_check.csv` |
| `live_check.py` | 실시간 엔진이 기록 재생과 같은 판정을 내리는지 확인 |

### 이전 시스템과 시행착오

| 파일 | 하던 일 | 쓰지 않는 이유 |
|---|---|---|
| `hierarchy.py` | 1초 계층형 판정 (b → m 재확인) | 단계별 계층형으로 바뀜 |
| `inference.py` | 1초 계층형의 실행 진입점 | 위와 같음 |
| `evaluate_pipeline.py` | 1초 계층형의 기준값 찾기 → `thresholds.json` | 위와 같음 |
| `oof_predict.py` | 1초 계층형용 교차 예측 | `scenario_cv.py`로 바뀜 |
| `tune_multi.py` | m 모델 정규화 강화, TTL·윈도우 크기 제외 시도 | 처음 보는 공격에서 나아지지 않아 기본 설정 유지 |
| `legacy/` | 초기 1초 모델, 피처 실험, 단일 분할 학습 | `legacy/README.md` 참고 |

### 문서·배포 도구

| 파일 | 하는 일 |
|---|---|
| `make_overview.py` | 프로젝트 설명 PDF 만들기 → `docs/프로젝트_설명.pdf` |
| `make_share.py` | 팀 공유용 zip 만들기 → `share/` |
| `save_version.py` | 현재 모델과 시스템을 `saved/<이름>/`에 복사해 보관 |

---

## 처음부터 다시 만들 때의 순서

결과 파일은 모두 `artifacts`에 저장되어 있어서, 보통은 다시 실행할 필요가 없습니다. 처음부터 다시 만든다면 이 순서입니다.

| 순서 | 명령 | 결과 |
|---:|---|---|
| 1 | `python src/train_binary.py`, `python src/train_multi.py` | 모델 20개 |
| 2 | `python src/cv_all_windows.py` (+ `--group scenario`) | 모델 성능 |
| 3 | `python src/scenario_cv.py --ks 1 2 3 4 5 6 7 8 9 10` (+ `--group variant`, `--group device`) | 시스템 평가용 교차 예측 |
| 4 | `python src/staged.py` | 최종 시스템 기준값 |
| 5 | `python src/factory_scenario.py`, `python src/run_factory_staged.py` | 공장 시나리오 결과 |
| 6 | `python src/mass_eval.py --n 300`, `python src/install_learning.py --train`, `--eval` | 시나리오 300개, 설치 학습 |
| 7 | `python src/ring_sweep.py`, `python src/alert_grouping.py` | 소리 알림 근거 |
| 8 | `python src/export_dashboard.py`, `python src/export_attack_rows.py` | 기록 재생 화면 |
| 9 | `python src/live_prepare.py`, `python src/live_server.py` | 실시간 시연 |

- 3단계는 모델을 수백 개 학습하므로 오래 걸립니다.
- 시험 세트(`final_test.py`)는 다시 실행하지 않습니다.
