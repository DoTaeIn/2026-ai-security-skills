# legacy — 실험 기록 보존용 (재현 가능)

현재 파이프라인은 `src/preprocess.py`, `src/modeling.py`, `src/train_binary.py`, `src/train_multi.py`,
`src/cv_all_windows.py`, `src/inference.py`를 사용한다. 아래 스크립트는 REPORT.md §5~§8의 수치를 만든
당시 코드로, 결과 재현용으로만 남겨 둔다.

| 스크립트 | 당시 용도 | 대체 |
|---|---|---|
| train_baseline_1s.py | 1s 베이스라인 (§5.4, §6) | train_binary.py / train_multi.py |
| exp_1s_features.py | TTL·window × 파생 피처 실험 (§6.1) | tune_multi.py |
| train_all_windows.py | k=1..10 단일 분할 학습 (§8) | train_binary.py / train_multi.py |

실행: `python src/legacy/train_all_windows.py --k 1 --force`
