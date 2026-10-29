# DataSense Research Overview

본 문서는 **CIC IIoT 2025(DataSense) 데이터셋의 원본 논문과 공식 자료**를 바탕으로 연구 배경, 데이터 수집 환경, 데이터 구조, 전처리 과정 및 기존 실험 결과를 정리한 자료이다.

이를 토대로 데이터셋의 특성을 다양한 관점에서 살펴볼 수 있는 **추가 분석 방향과 구체적인 분석 방법**을 제안하였다. 정리된 내용은 향후 데이터 분석의 방향을 논의하고, 최종 발표 자료의 데이터셋 소개·선행연구·분석 및 논의 부분을 작성하는 데 참고할 수 있다.

## 1. 연구 배경 및 데이터셋 개요

### 1.1. 연구 배경

산업용 사물인터넷(Industrial Internet of Things, IIoT)은 센서, 연결 장비, 네트워크 및 데이터 처리 시스템이 함께 동작하는 환경이다. 장비의 종류와 통신 방식이 다양하고 실시간 운영이 중요하므로, 침입 탐지 시스템(Intrusion Detection System, IDS)은 공격 탐지 성능뿐 아니라 처리 지연과 자원 사용량도 고려해야 한다.

DataSense는 이러한 IIoT 환경을 대상으로 정상 동작과 사이버공격 상황의 **센서 로그와 네트워크 트래픽을 동기화하여 수집한 보안 데이터셋**이다. 데이터셋은 침입 여부 탐지와 공격 유형 분류에 활용할 수 있으며, 원본 논문은 Feature Selection을 통한 탐지 성능 및 자원 효율성도 평가한다.

- **개발 기관:** University of New Brunswick, Canadian Institute for Cybersecurity(CIC)
- **원본 연구:** Firouzi et al. (2025), *DataSense: A Real-Time Sensor-Based Benchmark Dataset for Attack Analysis in IIoT with Multi-Objective Feature Selection*
- **분석 과제:** Binary Classification, Multiclass Classification
- **데이터 유형:** IIoT 센서 로그 및 네트워크 트래픽에서 추출한 Feature
- **공격 범위:** Reconnaissance, DoS, DDoS, Web, Bruteforce, MitM, Malware(Mirai) 등 7개 카테고리

**참고:** 원본 논문 pp. 1–3(Introduction), p. 6(Research Gap), p. 29(Figure 11).

### 1.2. 기존 연구의 한계와 DataSense의 특징

원본 논문은 기존 IIoT 침입 탐지 데이터셋에서 다음 문제를 지적한다.

| 기존 데이터셋의 한계 | DataSense에서 강조한 특징 |
|---|---|
| 제한적인 장비 다양성 | 센서, 카메라, 스마트 플러그, 네트워크 장비 등으로 구성된 실험 환경 |
| 제한적인 공격 범위 | 7개 공격 카테고리와 다수의 세부 시나리오 |
| 센서 로그와 네트워크 트래픽의 결합 부족 | Timestamp를 이용한 데이터 동기화 |
| 자원 효율성에 대한 평가 부족 | 실행 시간, 메모리 사용량, 모델 크기 비교 |
| 모델 계열 간 일관된 비교 부족 | 다양한 머신러닝·딥러닝 모델의 공통 평가 |

원본 논문의 Table 9는 다른 공개 데이터셋과의 비교를 제시하지만, 해당 점수는 연구진이 선정한 평가 기준과 가중치에 근거한다.

**참고:** 원본 논문 pp. 4–6(Related Work), pp. 38–39(Table 9).

## 2. 데이터 생성 및 수집 환경

### 2.1. 실험 환경(Testbed)

원본 논문의 실험 환경은 다섯 영역으로 구성된다.

| 영역 | 주요 구성 및 역할 |
|---|---|
| IIoT and IoT Layer | Arduino 기반 산업용 센서, 카메라, 스마트 플러그 등 |
| Network Infrastructure | 라우터, 스위치, Wi-Fi Access Point 등 |
| Edge Layer | Raspberry Pi, MQTT Broker, 네트워크 수집 및 실시간 분석 |
| Cloud Layer | Elasticsearch, Kafka 기반 저장 및 처리 |
| Attacker Layer | 공격용 Raspberry Pi, C2 및 봇 구성 |

논문은 40개 장비가 포함된 실험 환경을 설명한다. 센서 로그는 MQTT Broker와 Filebeat를 통해 수집하고 Elasticsearch에 저장하며, 네트워크 패킷은 Port Mirroring과 TShark를 이용해 수집한다. 공통 시간 기준을 사용하여 두 종류의 데이터를 연계한다.

**참고:** 원본 논문 pp. 7–9(Figure 2, Tables 1–3), pp. 10–11(Data Collection), p. 38(Table 9).

### 2.2. 정상 및 공격 데이터

- **Benign:** 외부 공격 없이 장비가 정상적으로 동작하는 동안 발생한 센서 로그와 네트워크 트래픽. 논문은 정상 데이터를 총 12시간 수집하고, 평가를 위한 일부 구간을 별도로 선택했다고 설명한다.
- **Attack:** 정해진 공격 시나리오를 실험 환경에서 실행하며 수집한 데이터. DoS/DDoS Flood, Port Scan, SQL Injection, Command Injection, XSS, ARP/IP Spoofing, SSH/Telnet Brute Force, Mirai 기반 공격 등을 포함한다.

논문 초록에서는 공격 시나리오 50개를 언급하지만, 본문 3.5절 및 Table 9에서는 49개로 표시한다. 세부 공격 수를 최종적으로 인용할 때는 공격명 목록과 집계 기준을 확인할 필요가 있다.

**참고:** 원본 논문 pp. 13–19(Table 4, Benign/Attack Data Generation), p. 38(Table 9).

## 3. 데이터 구조와 분류 과제

### 3.1. 원시 데이터와 가공 데이터

원본 논문에서 제시하는 데이터 처리 과정은 다음과 같다.

1. 정상 및 공격 상황의 센서 로그·네트워크 패킷 수집
2. Timestamp를 이용한 데이터 정렬 및 연계
3. 시간 구간별 데이터 집계와 Feature Extraction
4. 분류 과제별 데이터셋 구성 및 전처리
5. Feature Selection과 모델 평가

공식 `processed_files` 설명에 따르면, 가공 CSV는 `attack_data`와 `benign_data`로 구분되며 **1~10초 Time Window**별로 제공된다. 정상 데이터와 공격 데이터를 결합할 때는 **동일한 Time Window 크기의 파일을 사용**하도록 안내한다.

Time Window는 공격 지속 시간이 아니라, 연속적인 데이터를 몇 초 단위로 집계하여 특징값을 생성하는지를 나타낸다. 예를 들어 `Packets All Count`는 해당 구간에서 관측된 패킷의 수를 의미한다.

**참고:** 원본 논문 p. 20(Figure 8), pp. 22–23(Table 5), p. 29(Figure 11); 공식 `processed_files` README.

### 3.2. Label과 Classification Task

| 과제 | 예측 대상 | 목적 |
|---|---|---|
| Binary Classification | Benign / Attack | 침입 여부 탐지 |
| 8-Class Classification | Benign + 7개 공격 카테고리 | 공격의 대분류 식별 |
| 50-Class Classification | Benign을 포함한 세부 시나리오 구분 | 공격 유형의 세밀한 식별 |

공식 가공 파일 설명에 따르면 공격 데이터의 주요 라벨은 `label2`(공격 카테고리), `label3`(공격명), `label4`(전체 공격 시나리오)이다. 이진 분류용 라벨과 정상 파일의 라벨 값은 사용 대상 CSV에서 확인해야 한다.

**참고:** 원본 논문 p. 29(Figure 11); 공식 `processed_files` README.

### 3.3. Feature 구성

논문 Table 5는 네트워크와 센서 로그에서 추출한 84개 Feature를 제시한다.

| 분류 | 예시 Feature | 의미 |
|---|---|---|
| 센서 로그 | `Messages Count`, `Data Range Mean` | 로그 메시지 개수 및 값의 통계 |
| 패킷 트래픽 | `Packets All Count`, `Packet Interval` | 패킷 수와 간격 |
| 포트·프로토콜 | `Ports All Count`, `Protocols All Count` | 통신 포트·프로토콜 관련 특성 |
| 주소 정보 | `IPs All Count`, `MACs Src Count` | IP/MAC 주소의 수량 및 구성 |
| 단편화 | `Fragmented Packets` | 단편화 패킷 수 |
| 헤더 플래그 | `TCP SYN Flag Count`, `IP Flags Maximum` | TCP/IP 헤더 속성 |
| 타이밍 | `Time Delta Mean`, `TTL Mean` | 패킷 간 시간 간격 및 TTL |
| 크기·길이 | `Packet Size Mean`, `Payload Length Mean` | 패킷·페이로드 크기 |

논문의 Feature 수는 **공개 CSV의 전체 열 수와 동일한 개념이 아니다.** 실제 파일에는 라벨 또는 식별 정보를 위한 별도 컬럼이 존재할 수 있다.

**참고:** 원본 논문 pp. 21–23(Table 5).

## 4. 전처리 및 기존 연구의 실험

### 4.1. 데이터 전처리

논문 Figure 11에서는 다음 절차를 설명한다.

- 네트워크·센서 데이터의 시간 정렬 및 Feature Extraction
- 이진·8개 클래스·세부 클래스 데이터셋 구성
- 클래스 비율을 고려한 계층화 분할(Stratified Split), 학습 80% / 평가 20%
- 리스트형 Feature의 벡터화(Vectorization), 수치형 Feature의 정규화(Normalization)
- Feature Selection 및 머신러닝·딥러닝 모델 평가

**참고:** 원본 논문 pp. 19–20(Figure 8), p. 29(Figure 11).

### 4.2. Feature Selection

원본 논문은 입력 Feature 수를 줄이면서 분류 성능과 자원 효율성을 확보하기 위해 다음 단계를 제안한다.

| 단계 | 방법 | 역할 |
|---|---|---|
| 1 | Context Grouping | 의미가 유사한 Feature를 그룹화 |
| 2 | Sparse Group Lasso | 그룹 및 개별 Feature 수준의 선택 |
| 3 | RRS (Relevance–Redundancy–Synergy) | 라벨과의 연관성, 중복성, 결합 효과 평가 |
| 4 | NSGA-II | 성능·정보량·Feature 수의 균형을 고려한 조합 탐색 |

논문에서 선택한 Feature는 이진 분류용 12개(Table 6), 다중 분류용 17개(Table 7)이며, 후속 비교 실험에는 17개 확장 집합을 사용한다.

**참고:** 원본 논문 pp. 20–28(Feature Selection), pp. 27–28(Tables 6–7).

### 4.3. 모델 및 평가 결과

논문은 여러 머신러닝·딥러닝 모델을 대상으로 2개, 8개, 50개 클래스 분류를 평가하고 Accuracy, Precision, Recall, F1-score를 제시한다. 전체 Feature, PCA, 제안된 Feature Selection 적용 결과도 비교한다.

| 실험 관점 | 주요 결과 |
|---|---|
| Binary Classification | 여러 모델에서 높은 탐지 성능 보고 |
| 8-Class Classification | Random Forest 등 일부 모델에서 높은 분류 성능 보고 |
| 50-Class Classification | 세부 유형이 늘어나면서 전반적인 분류 성능 저하 |
| Feature Selection | 모델·과제에 따라 성능 변화가 다르지만 자원 사용량 절감 효과 보고 |
| 공격 유형별 혼동 | Bruteforce, MitM의 정분류 비율이 상대적으로 낮고 DoS와 DDoS의 혼동 발생 |

논문 p. 37의 여러 모델을 종합한 8-Class Confusion Matrix 분석에서는 Web 0.94, Malware 0.93, Recon 0.93, Benign 0.93, MitM 0.75, Bruteforce 0.58의 평균 정분류 비율을 제시한다. 이는 **원본 논문의 모델별 분석 결과를 종합한 값**이며, 새로운 데이터에 대한 실험 결과는 아니다.

**참고:** 원본 논문 pp. 29–31(Figure 11–12), pp. 33–34(Table 8), pp. 37–38(Figure 22).

### 4.4. 연구의 한계

논문은 통제된 실험 환경을 사용했으므로 대규모 실제 산업 현장의 복잡한 운영 패턴을 모두 대표하기 어렵고, 향후 새롭게 등장하는 공격 유형을 충분히 반영하지 못할 수 있다는 한계를 언급한다.

**참고:** 원본 논문 p. 41(Limitations and Future Directions).

---

## 5. 추가 분석 아이디어

### 5.1. Time Window에 따른 데이터 특성 및 탐지 결과 비교

**핵심 질문:** Time Window 크기가 데이터 분포와 침입 탐지에 어떤 차이를 만드는가?

DataSense는 동일한 종류의 데이터를 서로 다른 집계 구간으로 제공하므로, 시간 구간에 따라 정보가 어떻게 표현되는지를 비교할 수 있다.

**분석 방법**

- 1초·5초·10초 등 동일한 창 크기의 정상·공격 파일을 각각 결합
- Window별 샘플 수, 클래스 구성, 결측치 및 Feature 수 비교
- 패킷 수, 메시지 수, 평균 패킷 크기, TCP Flag 통계 등 주요 Feature 분포 비교
- 가능하다면 같은 모델·평가 지표를 적용해 Window별 성능 비교

**해석할 지점**

- 데이터 집계 범위의 변화가 Feature 값에 미치는 영향
- Window에 따라 특정 공격 카테고리가 상대적으로 더 잘 구분되는지 여부
- 샘플 수 및 클래스 구성 차이를 고려한 공정한 비교 방법
- 탐지의 시간 단위와 데이터 집계 단위 사이의 관계

**권장 결과물:** Window별 데이터 구조 표, 주요 Feature 분포 그래프, 분류 성능 비교표.

### 5.2. 클래스 불균형과 공격 유형별 탐지 난이도

**핵심 질문:** 공격 카테고리의 데이터 분포와 분류 오류는 어떤 관계가 있는가?

원본 논문은 세부 공격 분류의 난이도와 유형별 혼동을 보고한다. 이를 바탕으로 단순한 전체 Accuracy보다 클래스별 탐지 결과를 분석하는 방향을 고려할 수 있다.

**분석 방법**

- Binary 및 Multiclass 기준의 클래스 분포 비교
- 클래스별 Precision·Recall·F1-score 확인
- Confusion Matrix를 통해 반복적으로 혼동되는 공격 유형 확인
- 소수 클래스의 성능을 Macro F1과 Weighted F1 등으로 함께 평가

**해석할 지점**

- 샘플 수가 적은 공격에서 실제로 탐지율이 낮은지
- DoS와 DDoS처럼 행동 패턴이 유사한 공격의 혼동 여부
- 클래스 수가 늘어날 때 성능 감소가 어떤 유형에서 두드러지는지

**권장 결과물:** 클래스 분포 그래프, 클래스별 성능표, Confusion Matrix.

### 5.3. 보안 관점에서 Feature의 구분력 분석

**핵심 질문:** 어떤 네트워크·센서 특징이 정상 트래픽과 특정 공격을 구별하는 데 유용한가?

84개 Feature를 모두 개별적으로 살펴보기보다, 원본 논문의 Feature 그룹을 기준으로 공격 행동과 연결해 분석할 수 있다.

**분석 방법**

- `TCP SYN Flag Count`와 Flood 공격, 포트·주소 관련 Feature와 Recon 공격 등 관련성이 예상되는 조합 선택
- 정상 데이터와 각 공격 카테고리의 Feature 분포 비교
- Feature 간 상관관계 또는 중복 여부 확인
- 간단한 Feature Importance 분석 및 원본 논문 Table 6–7과 비교

**해석할 지점**

- 보안적으로 설명 가능한 Feature가 모델에서도 중요한지
- 하나의 Feature가 모든 공격 유형에 동일하게 유효한지
- 특정 공격에서만 나타나는 희소한 특징의 의미

**권장 결과물:** 공격별 Feature 분포 그래프, Feature 중요도 표, 보안적 의미 해석.

### 5.4. 전처리 방식에 따른 분석 결과 변화

**핵심 질문:** 데이터 전처리 선택이 모델 성능과 평가의 재현성에 영향을 주는가?

실제 CSV의 자료형·값의 범위를 확인한 뒤, 모델 특성에 맞는 전처리를 비교하는 방향이다.

**분석 방법**

- 숫자형·문자형·리스트형 컬럼 및 라벨·식별자 구분
- 결측치, 무한대, 중복 행, 상수에 가까운 Feature 확인
- 범주형 및 리스트형 값의 인코딩 필요성 검토
- 정규화 여부에 따라 Logistic Regression, SVM 등 간단한 모델 성능 비교
- 전처리 규칙과 적용 순서를 재현 가능하게 기록

**해석할 지점**

- 전처리의 필요성이 Feature 종류 또는 모델에 따라 달라지는지
- 정보량이 적어 보이는 Feature를 제거하는 것이 항상 유리한지
- 학습 데이터에 기반해 전처리 기준을 정할 때의 중요성

**권장 결과물:** 전처리 결정표, 처리 전후 데이터 구조 비교, Baseline 성능표.

### 5.5. 네트워크 Feature와 센서 Feature의 기여 비교

**핵심 질문:** 센서 로그와 네트워크 정보의 결합이 공격 탐지에 추가적인 가치를 제공하는가?

DataSense의 대표적인 특징은 동기화된 센서·네트워크 정보를 함께 다룬다는 점이다. 따라서 각각의 Feature 그룹이 갖는 정보를 비교하는 분석은 데이터셋의 목적과 직접 연결된다.

**분석 방법**

- Feature를 네트워크 기반, 센서 로그 기반, 통합 Feature 그룹으로 구분
- 동일한 학습·평가 분할과 동일한 간단한 분류 모델 사용
- Network Only / Sensor Only / Combined 조건의 분류 결과 비교
- 공격 카테고리별로 결합 효과가 다르게 나타나는지 확인

**해석할 지점**

- 네트워크 트래픽만으로 충분히 구분되는 공격과 추가 센서 정보가 도움이 되는 공격
- 센서 정보를 추가하는 데 따른 성능 차이와 입력 Feature 증가의 절충
- 실제 배포 환경에서 필요한 데이터 수집 범위

**권장 결과물:** Feature 그룹별 비교표, 클래스별 Recall/F1 비교 그래프.

### 5.6. 평가 방식과 일반화 가능성

**핵심 질문:** 동일한 실험 환경에서의 성능이 새로운 시간대·장비·공격 조건에서도 유지되는가?

원본 논문은 80:20 계층화 분할을 사용했다. 추가로 시간 또는 공격 세션을 고려한 분할이 가능한지 검토하면 모델 평가의 의미를 구체화할 수 있다.

**분석 방법**

- Timestamp, 장비 및 공격 세션 식별 정보의 제공 여부 확인
- 가능하다면 무작위 분할과 시간순/세션별 분할 결과 비교
- 동일하거나 유사한 관측치가 학습·평가 세트에 동시에 등장하는지 점검
- 다른 환경으로 확장할 때 필요한 추가 데이터 조건 정리

**해석할 지점**

- 무작위 분할 성능과 새로운 상황에 대한 일반화 성능의 차이
- 실험 환경에 특화된 식별자·통신 패턴에 대한 모델 의존 가능성
- 데이터셋의 강점과 적용 범위를 함께 설명하는 방법

**권장 결과물:** 평가 분할 방식 비교표, 성능 비교표, 적용 범위 정리.

### 5.7. 분석 방향 비교

| 분석 아이디어 | 주요 강점 | 필요한 작업 | 관련 원본 자료 |
|---|---|---|---|
| Time Window 비교 | 공개 데이터 구조의 특징을 직접 활용 | 시간 창별 CSV 비교 | `processed_files` README, Table 5 |
| 클래스 불균형·탐지 난이도 | 공격 유형별 성능 해석에 적합 | 클래스 분포, 모델 평가 | Figure 22, Table 8 |
| Feature 구분력 | 사이버보안 지식과 연결하기 용이 | Feature 분포 및 중요도 분석 | Tables 5–7 |
| 전처리 영향 | 과제의 Preprocessing 요구와 직접 연결 | 파이프라인 및 Baseline 비교 | Figures 8, 11 |
| Network/Sensor 비교 | DataSense의 핵심 차별점 활용 | Feature 그룹별 모델 비교 | Figure 2, Table 5 |
| 평가·일반화 | 비판적 분석에 적합 | 데이터 분할 및 메타데이터 확인 | Figure 11, Limitations |

## 6. 참고문헌 및 원문 위치

### 참고문헌

1. Firouzi, A., Dadkhah, S., Maret, S. A., & Ghorbani, A. A. (2025). *DataSense: A Real-Time Sensor-Based Benchmark Dataset for Attack Analysis in IIoT with Multi-Objective Feature Selection*. **Electronics, 14**(20), 4095. https://doi.org/10.3390/electronics14204095
2. University of New Brunswick, Canadian Institute for Cybersecurity. *CIC IIoT Dataset 2025*. https://www.unb.ca/cic/datasets/iiot-dataset-2025.html
3. DataSense 공식 배포 자료, `processed_files` README.

### 원본 논문 주요 페이지

| 자료 | 위치 |
|---|---|
| 연구 배경 및 Research Gap | pp. 1–6 |
| Testbed 및 장비 구성 | pp. 7–10, Figure 2, Tables 1–3 |
| 데이터 수집 및 공격 구성 | pp. 10–19, Table 4 |
| 데이터 생성·Feature Selection 파이프라인 | p. 20, Figure 8 |
| 전체 Feature 정의 | pp. 22–23, Table 5 |
| 선택된 Feature | pp. 27–28, Tables 6–7 |
| 분류 과제 및 평가 파이프라인 | p. 29, Figure 11 |
| 분류 실험 결과 | pp. 31–34, Figure 12, Table 8 |
| 공격 유형별 혼동 | pp. 37–38, Figure 22 |
| 데이터셋 비교 | pp. 38–39, Table 9 |
| 연구의 한계 | p. 41 |

