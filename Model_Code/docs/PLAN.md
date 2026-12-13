# CIC IoT 2025 기반 정유 공장 이상 탐지 모델 및 계층형 판정 파이프라인 기획서

## 1. 프로젝트 개요 및 최종 목표

* **데이터셋**: DataSense (CIC IoT 2025) `1초` \~ 10초 구간별(`k = 1..10`) 정상 및 공격 트래픽 데이터

* **핵심 개발 목표**:

  1. 구간 길이별(`1s ~ 10s`) 이진 분류 모델(`binary_1s ~ binary_10s`, `label1`)과 **8클래스 다중 분류 모델(`multi_1s ~ multi_10s`, `label2`)** 각각에 대해 일반화 성능이 검증된 최고 성능 모델 구축

  2. 다중 분류에서 다수 클래스(`BENIGN`)로 인한 전체 정확도 뻥튀기(Accuracy 착시)를 배제하고, **7개 공격 클래스 각각의 Precision 및 Recall 보장**

  3. 고도화된 `binary_k`와 `multi_k` 모델을 결합한 **계층형(`binary_k` → `multi_k`) 검증·대응 아키텍처**를 통해 정유 공장(OT/ICS) 환경에 맞는 **미탐(FN) 최소화 및 `CAUTION` 기반 Fail-Safe 대응** 구현

## 2. 데이터, 기존 분석 자산 및 프로젝트 디렉터리 구조

### 2.1 로컬 데이터 및 기존 Colab 분석 자산 (`바탕 화면/datasense`)

```
바탕 화면/
└── datasense/
    ├── colab_datasense.ipynb        # [기존 자산] Google Colab에서 수행한 초기 EDA 및 모델링 노트북
    ├── attack_data/
    │   ├── checksums/
    │   ├── attack_samples_1sec.csv
    │   ├── attack_samples_2sec.csv
    │   ├── attack_samples_3sec.csv
    │   ├── attack_samples_4sec.csv
    │   ├── attack_samples_5sec.csv
    │   ├── attack_samples_6sec.csv
    │   ├── attack_samples_7sec.csv
    │   ├── attack_samples_8sec.csv
    │   ├── attack_samples_9sec.csv
    │   └── attack_samples_10sec.csv
    └── benign_data/
        ├── checksums/
        ├── benign_samples_1sec.csv
        ├── benign_samples_2sec.csv
        ├── benign_samples_3sec.csv
        ├── benign_samples_4sec.csv
        ├── benign_samples_5sec.csv
        ├── benign_samples_6sec.csv
        ├── benign_samples_7sec.csv
        ├── benign_samples_8sec.csv
        ├── benign_samples_9sec.csv
        └── benign_samples_10sec.csv

```

### 2.2 Google Drive 기존 모델 저장 위치

* **경로**: `Google Drive / Colab Notebooks / datasense_models`

* **보관 내용**: Colab 환경에서 기존에 학습·실험한 모델 아티팩트, 파라미터 및 관련 결과물

* **Claude Desktop 작업 시 활용 지침**:

  1. 로컬 작업 시작 전 `바탕 화면/datasense/colab_datasense.ipynb`를 먼저 검토하여 기존 전처리 방식, 사용된 피처, 모델 구성 및 발견된 문제점(`BENIGN` 쏠림, 과적합 징후 등)을 파악합니다.

  2. 필요 시 Google Drive의 `Colab Notebooks/datasense_models` 내 모델 구조·성능 기준선을 참고하여, 로컬에서 새로 구축하는 누수 차단 및 불균형 개선 모델의 비교 베이스라인(Benchmark)으로 활용합니다.

### 2.3 로컬 작업 산출물 구조 (예정)

```
project/
├── PLAN.md                  # 프로젝트 기준 기획 및 아키텍처 문서
├── src/
│   ├── eda.py               # 데이터 무결성, 누수 의심 컬럼 및 클래스 분포 탐색
│   ├── preprocess.py        # 누수 제거, Stratified 분할, 피처 엔지니어링 파이프라인
│   ├── train_binary.py      # label1 이진 분류 모델 학습 및 비교 (1s~10s)
│   ├── train_multi.py       # label2 8클래스 다중 분류 모델 학습 및 비교 (1s~10s)
│   └── evaluate_pipeline.py # binary_k -> multi_k 계층형 판정 및 임계값 튜닝
└── artifacts/
    ├── models/              # 구간별(1s~10s) 최적 이진·다중 분류 모델 파일
    └── reports/             # EDA 리포트, 혼동행렬, 공격 7종 Precision/Recall, CAUTION 통계

```

## 3. 단계별 개발 로드맵

모델의 예측 확률 품질이 계층형 알고리즘 임계값의 신뢰도를 결정하므로, **기존 Colab 분석 검토 → 개별 모델 고도화 → 알고리즘 결합 및 시스템 튜닝** 순서로 진행합니다.

### Phase 0: 기존 Colab 분석 및 모델 자산 리뷰

* `바탕 화면/datasense/colab_datasense.ipynb`의 코드와 출력 로그를 분석하여 기존 피처 처리, 분할 방식, 모델 구조 및 한계점을 정리합니다.

* `Google Drive/Colab Notebooks/datasense_models`에 저장된 기존 모델 아티팩트(필요 시 로컬 복사 또는 메타데이터 확인)를 기준으로 삼아 개선 폭을 정량 비교할 수 있도록 준비합니다.

### Phase 1: 단일 기준 구간(`1s` 또는 `5s`) 프로토타입 파이프라인 구축

* 전체 20개 파일을 한 번에 실행하기 전, 기준 윈도우 1개를 선정해 **EDA → 누수 제거 → 분할 → 학습 → 평가** 전 과정을 검증합니다.

### Phase 2: EDA 및 데이터 누수(Data Leakage) 차단

* **병합 정합성 검증**: `attack_samples_{k}sec.csv`와 `benign_samples_{k}sec.csv` 병합 시 `label1`(이진)과 `label2`(`BENIGN` + 7개 공격 유형) 매핑 일관성 및 결측치·무한대(`inf`) 점검

* **누수 유발 피처 제거**:

  * 타임스탬프(`timestamp`), 출발지/목적지 IP·포트, 세션/플로우 ID 등 **수집 환경이나 시간대를 암기하게 만드는 메타 피처** 식별 및 제거

  * 타깃 정보가 직접 혹은 간접적으로 반영된 컬럼 점검

* **엄격한 Train/Val/Test 분할**:

  * `label2`(8개 클래스 전체) 기준 **Stratified Split**을 적용해 7개 공격 클래스가 모든 분할 셋에 동일한 비율로 포함되도록 보장

  * 중복 행 제거 및 인접 시간/세션 유출 여부 확인

  * 결측치 대체, 스케일링, 인코딩, 리샘플링, 피처 선택은 **반드시 Train 셋 내부에서만 `fit`** 후 Validation/Test에 `transform` 적용

### Phase 3: 피처 엔지니어링, 클래스 불균형 대응 및 오버피팅 방지

* **도메인 기반 파생 피처(Feature Engineering)**:

  * **밀도/비율 피처**: 패킷당 평균 바이트, 초당 패킷/바이트 비율, 송수신 패킷·바이트 비율

  * **변동성/분포 피처**: 패킷 크기 및 도착 간격(IAT)의 표준편차·최대/최소 비율, TCP 플래그 비율 등 볼륨형 공격(DDoS/DoS)과 저율·정교한 공격을 구분하는 통계 피처

* **다중 클래스 불균형 대응 전략**:

  * 1순위: 클래스 가중치(`class_weight='balanced'` 또는 샘플 가중치) 및 손실 함수 조정을 적용한 GBDT 계열(LightGBM, XGBoost, CatBoost) 우선 실험

  * 2순위: 검증셋 성능을 기준으로 언더샘플링/오버샘플링(SMOTE 등) 적용 여부를 대조 검증 (소수 클래스 과적합 및 인위적 노이즈 방지)

* **성능 최적화 시 오버피팅(과적합) 엄격 주의**:

  * **Train vs Validation 성능 격차 상시 모니터링**: 최적화 과정에서 학습 데이터 점수만 비정상적으로 높고 검증 데이터 점수가 정체·하락하는 과적합 징후를 반드시 확인합니다.

  * **모델 복잡도 및 규제(Regularization) 제어**: 트리 깊이(`max_depth`), 리프 수(`num_leaves`), 최소 샘플 수(`min_child_samples`), L1/L2 정규화(`reg_alpha`, `reg_lambda`), 서브샘플링(`subsample`, `colsample_bytree`) 및 Early Stopping을 적극 활용해 과적합을 억제합니다.

  * **교차 검증(Stratified K-Fold) 기반 튜닝**: 단일 검증셋에만 맞춰 하이퍼파라미터나 피처 조합을 과도하게 튜닝하지 않도록 교차 검증 평균과 표준편차를 함께 확인합니다.

  * **최종 Test Set 격리 원칙**: Test Set은 모델 선택·하이퍼파라미터·임계값 튜닝에 절대 사용하지 않고, 최종 일반화 성능 확인용으로 단 한 번만 평가합니다.

* **평가 지표 기준 (`BENIGN` 성능 뻥튀기 방지)**:

  * 단순 전체 Accuracy 대신 **Macro F1-score**, **Attack-only Macro F1**, 그리고 **7개 공격 클래스별 개별 Precision & Recall**을 핵심 선정 기준으로 사용

  * 모델 확률(`predict_proba`)의 신뢰도(Calibration)를 함께 점검하여 이후 2단계 임계값 로직에 적합하도록 보정

### Phase 4: `1s ~ 10s` 전체 윈도우 확장 학습

* 검증된 파이프라인을 `k = 1..10` 전 구간에 반복 적용하여 `binary_1s ~ binary_10s` 및 `multi_1s ~ multi_10s` 모델 확보

* 윈도우 길이(`1s` vs `10s`)에 따른 탐지 속도와 공격 유형별 Precision/Recall 변화 추이 비교 리포트 생성

### Phase 5: 계층형(`binary_k` → `multi_k`) 검증·대응 알고리즘 결합 및 튜닝

* 완성된 `binary_k`와 `multi_k`를 아래 운영 아키텍처에 연결하고, 검증셋에서 **미탐(FN) 감소율**과 **`CAUTION` 발생률(관리자 검토 부하)** 사이의 최적 임계값(`θ_low`, `θ_atk`, `BENIGN_SAFE_PROB`, `STRONG_ATTACK_PROB`) 도출

* 임계값 튜닝 시에도 특정 검증 폴드에 과적합되어 실운영에서 `CAUTION`이 폭증하거나 미탐이 늘지 않도록 교차 검증으로 임계값의 안정성을 검증합니다.

## 4. 목표 운영 아키텍처 (`binary_k` → `multi_k` 계층형 판정)

### 4.1 설계 원칙

* **`binary_k` (1차 관문)**: 정상 오경보율(FP)이 낮고 안정적이므로 빠른 1차 판별 수행

* **`multi_k` (2차 정밀 검증 및 유형 분류)**: 상대적으로 정상 오탐률이 높은 점을 고려해 전체 트래픽에 직접 쓰지 않고, ① `binary_k`가 공격으로 판정한 경우의 공격 유형 분류, ② 임계값 부근의 애매한 정상 구간 재검증에만 제한적으로 호출

* **Fail-Safe 보안 정책**: 재검증 후에도 확실한 정상이나 고신뢰 공격으로 판가름 나지 않는 경계선 데이터는 `CAUTION`으로 격리하여 **선(先) 임시 차단 및 설비·세션 정지 후 관리자 패널에서 최종 확인**

### 4.2 판정 흐름도

```
[입력: k초 구간 데이터 (k = 1 ~ 10)]
                 │
                 ▼
  ┌──────────────────────────────┐
  │ 1단계: binary_k 모델 실행      │
  │ 출력: p_attack (0.0 ~ 1.0)   │
  └──────────────┬───────────────┘
       ┌─────────┴─────────┬─────────────────┐
p_attack < θ_low    θ_low <= p < θ_atk   p_attack >= θ_atk
  (확실한 정상)        (애매한 정상 구간)       (1차 공격 확정)
       │                   │                 │
       ▼                   ▼                 ▼
┌─────────────┐ ┌────────────────────┐ ┌────────────────────┐
│   NORMAL    │ │ 2단계: 8-Class     │ │ 2단계: 8-Class     │
│ (VERIFIED)  │ │ multi_k 재검증     │ │ multi_k 유형 분류  │
│             │ │ (BENIGN + 7공격)   │ │ (공격 유형 결정)   │
└──────┬──────┘ └─────────┬──────────┘ └─────────┬──────────┘
       │          ┌───────┼───────┐              │
       │    BENIGN 우세  애매함  고신뢰 공격      │
       │          │       │       │              │
       │          ▼       │       ▼              ▼
       │    ┌──────────┐  │ ┌─────────────────────────┐
       │    │  NORMAL  │  │ │         ATTACK          │
       │    │(REVERIF.)│  │ │ (PRIMARY / REVERIFIED)  │
       │    └─────┬────┘  │ └────────────┬────────────┘
       │          │       ▼              │
       │          │ ┌───────────┐        │
       │          │ │  CAUTION  │        │
       │          │ │ (REVIEW)  │        │
       │          │ └─────┬─────┘        │
       ▼          ▼       ▼              ▼
   [정상 통과]   [임시 차단·정지]   [즉시 차단·경보]
    (ALLOW)      (HOLD & PANEL)    (BLOCK & ALERT)

```

### 4.3 등급별 제어 및 관리자 패널 연동 정책

| 최종 판정 (`verdict`) | 자동 제어 액션 | 관리자 패널 표시 및 운영 조치 |
| :--- | :--- | :--- |
| **`NORMAL`** | 정상 통과 (`ALLOW`) | 일반 모니터링 로그 기록 (별도 개입 없음) |
| **`CAUTION`** | **임시 차단 및 설비·세션 정지 (`TEMP_BLOCK_AND_HOLD`)** | **관리자 검토 큐(Pending Review) 상단 노출**<br>• `binary` 공격 확률, `BENIGN` 확률, 상위 후보 공격 유형(`candidate_attack_type`) 제공<br>• 관리자 확인 후 **[정상 복구(해제)]** 또는 **[공격 확정(영구 차단)]** 처리 |
| **`ATTACK`** | **즉시 차단 및 긴급 경보 (`BLOCK_AND_ALERT`)** | **긴급 보안 경보 발령 및 확정 공격 유형 표시**<br>• 공격 유형 신뢰도(`VERIFIED_ATTACK` / `AMBIGUOUS_ATTACK_TYPE`) 병기 |

### 4.4 계층형 판정 의사코드 (Pseudo-code)

```python
# ==========================================
# 하이퍼파라미터 설정 (검증셋 기반 튜닝 대상)
# ==========================================
ATK_THRESH = 0.38           # 1차 binary 공격 임계값 (FN 축소를 위해 0.50보다 낮게 설정)
RECHECK_LOW = 0.15          # 이 미만이면 즉시 정상 확정, 이상~ATK_THRESH 미만이면 재검증 진입
BENIGN_SAFE_PROB = 0.60     # 8클래스 재검증 시 BENIGN 확정 기준 확률
STRONG_ATTACK_PROB = 0.65   # 8클래스 재검증 시 multi 오탐 방지를 위한 고신뢰 공격 승격 기준
MIN_TYPE_GAP = 0.15         # 공격 유형 1위와 2위 확률 차이 최소 기준

# ==========================================
# k초 구간 데이터(x_data, k = 1..10) 판정 및 대응 함수
# ==========================================
def evaluate_segment(x_data, k: int, binary_models: dict, multi_models: dict) -> dict:
    bin_model = binary_models[k]
    mul_model = multi_models[k]

    # 1단계: binary_k 공격 확률 산출
    p_attack = float(bin_model.predict_proba(x_data))

    # [분기 1] 확실한 정상 -> 즉시 통과
    if p_attack < RECHECK_LOW:
        return {
            "duration_sec": k,
            "verdict": "NORMAL",
            "action": "ALLOW",
            "attack_type": None,
            "candidate_attack_type": None,
            "binary_prob": round(p_attack, 4),
            "benign_prob": None,
            "multi_top_prob": None,
            "verification": "VERIFIED_NORMAL",
        }

    # 8클래스 multi_k 예측 (재검증 또는 1차 공격 유형 분류에 사용)
    probs_8cls = mul_model.predict_proba_dict(x_data)  # {"BENIGN": ..., "DoS": ..., ...}
    p_benign = float(probs_8cls.get("BENIGN", 0.0))

    attack_only = {cls: float(prob) for cls, prob in probs_8cls.items() if cls != "BENIGN"}
    ranked_attacks = sorted(attack_only.items(), key=lambda item: item[1], reverse=True)
    best_type, best_prob = ranked_attacks[0]
    second_prob = ranked_attacks[1][1] if len(ranked_attacks) > 1 else 0.0
    type_gap = best_prob - second_prob

    # [분기 2] 애매한 정상 구간 -> 8클래스 multi_k 재검증 수행
    if p_attack < ATK_THRESH:
        # 2-A. 8클래스 기준 BENIGN이 충분히 우세하면 정상 안착
        if p_benign >= BENIGN_SAFE_PROB and best_prob < STRONG_ATTACK_PROB:
            return {
                "duration_sec": k,
                "verdict": "NORMAL",
                "action": "ALLOW",
                "attack_type": None,
                "candidate_attack_type": None,
                "binary_prob": round(p_attack, 4),
                "benign_prob": round(p_benign, 4),
                "multi_top_prob": round(best_prob, 4),
                "verification": "REVERIFIED_NORMAL",
            }

        # 2-B. 공격 확률이 압도적으로 높으면 미탐(FN) 방지를 위해 공격으로 승격
        if best_prob >= STRONG_ATTACK_PROB and p_benign < 0.30:
            return {
                "duration_sec": k,
                "verdict": "ATTACK",
                "action": "BLOCK_AND_ALERT",
                "attack_type": best_type,
                "candidate_attack_type": best_type,
                "binary_prob": round(p_attack, 4),
                "benign_prob": round(p_benign, 4),
                "multi_top_prob": round(best_prob, 4),
                "verification": "REVERIFIED_ATTACK",
            }

        # 2-C. 재검증 후에도 애매한 경우 -> CAUTION (임시 차단 및 정지 + 관리자 패널 검토)
        return {
            "duration_sec": k,
            "verdict": "CAUTION",
            "action": "TEMP_BLOCK_AND_HOLD",
            "attack_type": None,
            "candidate_attack_type": best_type,
            "binary_prob": round(p_attack, 4),
            "benign_prob": round(p_benign, 4),
            "multi_top_prob": round(best_prob, 4),
            "verification": "CAUTION_PENDING_ADMIN_REVIEW",
        }

    # [분기 3] 1차 binary_k 공격 확정 -> 공격 유형 확정 및 신뢰도 태그 부여
    type_status = "AMBIGUOUS_ATTACK_TYPE" if (type_gap < MIN_TYPE_GAP or best_prob < 0.45) else "VERIFIED_ATTACK"

    return {
        "duration_sec": k,
        "verdict": "ATTACK",
        "action": "BLOCK_AND_ALERT",
        "attack_type": best_type,
        "candidate_attack_type": best_type,
        "binary_prob": round(p_attack, 4),
        "benign_prob": round(p_benign, 4),
        "multi_top_prob": round(best_prob, 4),
        "verification": type_status,
    }
```