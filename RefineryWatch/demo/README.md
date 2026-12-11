# RefineryWatch 시뮬레이터

[index.html](index.html)을 브라우저에서 열면 오프라인으로 실행됩니다. 오른쪽 위에서 **한국어** 또는 **English**를 선택합니다. [화면 미리보기](console.png)

## 발표 시연

1. 처음 열리는 **검토가 필요한 경계 구간**은 원유 가열로의 25번째 관측창입니다. 간트 차트에서 선택한 4초 동안 패킷 1개가 관측됐습니다. 이진 모델의 공격 확률은 **42.04%**입니다. 다중 분류에서는 정상이 **40.00%**, 정찰이 **57.60%**여서 모델이 관제자에게 검토를 요청합니다.
2. 3D 공정도에서 가열로 위의 경보 표식과 오른쪽 판정을 함께 확인합니다. 드래그로 지도를 회전하거나 확대 버튼으로 설비를 자세히 볼 수 있습니다. 다른 설비를 선택하면 그 설비의 모의 압력·온도·유량 추이가 표시됩니다. 경보 표식은 판정이 발생한 설비에 남습니다.
3. **확인 → 보류 해제**를 선택한 뒤 **정답 라벨 보기**를 누르면 이 시험 구간의 데이터셋 정답인 ‘정상’을 확인할 수 있습니다. **보안팀 이관**도 시연할 수 있으며, 선택한 조치는 **조치 기록**에서 확인합니다.
4. 간트 막대를 클릭하거나 슬라이더의 화살표 키로 관측창을 바꿉니다. **재생**을 누르면 공정도, 모델 판정, 계측 그래프의 재생 시각이 함께 이동합니다. 실제 시험 자료를 사용하는 일곱 사례는 각각 같은 장비에서 같은 길이로 연속 관측한 50개 창을 담고 있습니다.
5. **같은 시작 시각 · 1~10초 비교**에서는 같은 시점에 시작하는 열 가지 길이의 관측창을 비교합니다. **계측 데이터 수집 불가**에서는 수집기 장애 표시와 비어 있는 계측 화면을 확인합니다.

시험 근거는 DataSense 네트워크 기록과 브라우저에서 실행되는 학습 모델의 판정입니다. 설비 배정은 팀의 정유공장 도면에 따른 시연 설정입니다. 원본 CSV에는 정유 압력·온도·유량 채널이 없어 세 추세를 모의 값으로 생성합니다. 단위는 각각 bar(g), °C, m³/h입니다.

## English quick start

Open [index.html](index.html) in a browser. Select **English** in the upper right. The initial case opens at window **25 of 50**. Locate the review marker on the fired heater and open **View scores**. Choose **Acknowledge → Release hold**, then **Reveal label** to compare the verdict with the dataset. Click a Gantt bar to move to another window or press **Play**. Select equipment on the 3D map to inspect its simulated instrument trends at the same time.

## 빌드와 검증

프로젝트의 RefineryWatch 폴더에서 실행합니다. 재생 기록 또는 모델을 변경했다면 먼저 experiment/results의 replay.json과 browser_bundle.json을 다시 생성합니다.

```sh
python3 demo/build_demo.py
python3 demo/build_demo.py --check
node demo/verify_runtime.cjs
```

검증기는 7 × 50개 연속창과 동일 시각 비교창 10개에 대해 브라우저의 모델 호출, 확률, 분기, 판정을 Python 실험 결과와 대조합니다.

화면 배치는 Playwright와 Chromium이 설치된 환경에서 `node demo/verify_layout.cjs`로 검증합니다. 시스템 Chrome을 사용하려면 `CHROME_BIN`에 실행 파일 경로를 지정합니다. 이 검사는 6개 화면 크기와 두 언어에서 각 구간을 이동하며 공정도, 판정 카드, 타임라인의 좌표와 크기를 비교하고 자동 재생도 확인합니다.
