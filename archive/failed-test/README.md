# failed-test 실험 보관

현재 Mac에서 진행한 스킬 보안 탐지 실험의 코드·노트북·결과와 주요 선택 체크포인트를 보관한다. main에 합치기 위한 완성 모델이 아니라 실패·탐색 결과까지 남긴 기록이다.

## 먼저 볼 파일

- `MAC_STUDIO_HANDOFF.md`: 실험 이력, 수치, 환경·캐시 복구 방법
- `MAC_STUDIO_START_PROMPT.txt`: 새 채팅 시작 프롬프트
- `notebooks/23_attention_gravity_field.ipynb`: 마지막 attention + 중력장 실험
- `manifest.json`: 보관 파일 SHA-256과 Git 제외 항목

## 마지막 결과

같은 검증 목표 TPR 95.6%에서 선택한 임계값의 official test 결과: Linear TPR84.03% / FPR62.20% / Macro F1 .6072, 중력장 TPR87.60% / FPR68.26% / Macro F1 .5882. 중력장이 악성을 30개 더 잡았지만 정상도 33개 더 차단했다. 오탐 개선을 입증하지 못했다. 그래프 추출 주석은 LLM 1차 검수이며 사람 gold가 아니다.

## 전체 백업과의 차이

이 브랜치만 clone하면 원본·추가 데이터, 임베딩 자산, 모든 중간 체크포인트 및 캐시가 복구되는 것은 아니다. 대용량 파일은 기존 Mac Studio 전송 ZIP에 보관했고, 포함 여부는 해당 ZIP의 MIGRATION_INFO.json과 여기 manifest를 확인해야 한다. 캐시·Python 환경은 재생성 대상이다. 로컬 삭제 전에는 Mac Studio ZIP 압축 해제와 중요한 데이터/모델 파일의 존재·해시를 확인해야 한다. 수신 화면의 Sent 확인만 했고 수신 파일 전체를 원격 검증한 것은 아니다.
