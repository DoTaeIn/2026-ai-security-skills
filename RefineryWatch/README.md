# RefineryWatch

**Team 5 · refinery control-room alert triage**

Open the [English presentation](presentation/RefineryWatch.pdf) for the five-minute talk. To operate the [offline console](demo/index.html), save the HTML file to your computer and open it in a browser. The PDF also carries the same console in its Attachments panel as `RefineryWatch-demo.zip`. Save and extract the ZIP, then open `index.html`. This works for audience members without access to the team repository.

## 발표에서 보여줄 장면

1. **어느 설비에서 온 신호인가?** 원유 저장·이송 → 예열·탈염 → 가열로 → 상압증류 → 유분 저장·이송 순서로 공정을 따라간다. 시나리오의 공정 위치는 팀의 정유공장 구조를 적용한 예시다. 신호와 정답은 DataSense 시험 기록에서 가져왔다.
2. **왜 관제원을 부르는가?** 보류 사례에서는 같은 시간창의 이진 점수와 다중 분류 결과를 보고 모의 보류를 해제하거나 공격으로 상향한다. 정상 통과, 1차 공격, 재검증 후 공격, 정상의 긴급 오경보, 공격을 정상으로 통과시킨 사례도 비교할 수 있다.
3. **무엇을 줄였는가?** 기존 임계값과 선택한 임계값을 같은 시험창에서 비교한다. 긴급 오경보는 줄었고 검토함으로 가는 창은 늘었다. 사람의 확인 시간과 교대당 업무량은 현장 검증 과제로 남는다.

## 실험 결과

중간과제에서 쓰던 사전 집계 CSV 685,671행 중 경계와 겹친 5,016행을 제외했다. 시간창별 이진 결정트리 10개와 정상 포함 8분류 결정트리 10개를 학습했다. 공격 수집 구간은 유형 안에서 시간순으로 분리했고, 하나의 정상 녹화는 모든 장비에 같은 시간 경계를 적용했다. 학습 436,659행, 검증 123,444행, 시험 120,552행이다. 여러 길이의 창이 겹치므로 행 수와 독립 사건 수를 구분해야 한다.

검증에서 임계값 **7,821쌍**을 비교했다. 예시보다 공격창 미탐, 공격 구간 전체 미탐, 긴급 판정이 한 번도 없는 공격 구간 수가 늘지 않는 2,614쌍이 남았다. 이 중 공격창 정상 통과·공격창 보류·정상창 긴급·정상창 보류에 각각 **20·2·5·1**의 비용을 둔 실험에서 **재검증 시작 0.115, 1차 공격 0.93**의 비용이 가장 낮았다. 이 가중치는 팀의 정책 가정이며 실측 인건비가 아니다. 나머지 점수 기준은 메모의 값으로 고정했다. [검증셋의 전체 조합별 결과](experiment/results/validation_grid.csv) · [비용 민감도 및 선택 근거](experiment/results/locked_policy.json)

| 분리해 둔 시험 데이터의 지표 | 예시 0.15 / 0.38 | 선택 0.115 / 0.93 |
| --- | ---: | ---: |
| 정상창 긴급 오경보 / 정상 78,888창 | 1,723 | 441 |
| 보류 검토 / 전체 120,552창 | 23,664 (19.63%) | 25,281 (20.97%) |
| 정상으로 통과한 공격 / 공격 41,664창 | 1,232 | 1,200 |
| 공격으로 즉시 또는 재검증 후 확정한 공격창 | 38,518 | 38,191 |
| 다중 분류 호출 / 전체 120,552창 | 66,002 | 70,774 |
| 장비별로 겹치거나 이어지는 정상 긴급 알림을 합친 건수 | 633 | 248 |
| 같은 방식으로 정상의 긴급·보류를 합친 건수 | 2,506 | 2,506 |

선택한 정책은 공격창 40,464개(97.12%)를 긴급 또는 보류로 보냈다. 그중 2,273개는 관제원 검토가 필요한 보류였다. 공격 라벨이면서 모델이 구체적인 유형을 표시한 36,808창 중 유형까지 맞은 것은 21,335창(58.0%)이었다. 정상 보류 23,008창 중 22,355창은 1초 또는 2초 집계였다. 실제 관제원 대상 인계 평가에서는 이 짧은 창의 재검토 부담을 별도로 측정할 필요가 있다. [결과 원표](experiment/results/summary.json) · [시간창별 시험 결과](experiment/results/test_by_k.csv)

## Data and reproduction

The team CSV is `combined_dataset.csv`, 3,302,457,978 bytes. SHA-256 is `4db33c7b73a6e715d1b4484f4d4c77747a5e9355abf70c394c043cd27579a9f9`. [Aggregated dataset](https://www.kaggle.com/datasets/muhammadirfangull/cic-iiot-2025) · [UNB DataSense collection description](https://www.unb.ca/cic/datasets/iiot-dataset-2025.html)

From this directory, use Python 3.12 and a new output directory for training. Set `CSV` to your copy of the dataset.

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r experiment/requirements.txt
CSV='/path/to/combined_dataset.csv'
OUT='./reproduced'
python experiment/train.py --source "$CSV" --output "$OUT"
python experiment/evaluate.py --output "$OUT"
python experiment/export_replay.py --source "$CSV" --output "$OUT"
python experiment/export_browser.py --source "$CSV" --output "$OUT"
node demo/verify_runtime.cjs "$OUT"
```

Each trace stays on one device, capture and observation width. A separate comparison follows ten windows sharing the exact same start. The browser reads the original numeric inputs, traverses the trained binary tree for that width, and calls its eight-class tree when the policy requires it. Node checks the browser outputs against the Python replay. The simulator keeps its plant actions and operator decisions in the browser. Its saved test labels can be revealed to audit individual outcomes.
