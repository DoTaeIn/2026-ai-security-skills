"""현재 모델과 시스템을 saved/<이름>/ 에 복사해 보관한다. 원본은 바꾸지 않고, 이미 있는 이름은 덮어쓰지 않는다.

    python src/save_version.py v1
산출물: saved/v1/{models, system, README.md}
"""
from __future__ import annotations

import argparse
import shutil
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from preprocess import ROOT  # noqa: E402

# 최종 시스템과 inference.py를 실행하는 데 필요한 코드만
CODE = ["preprocess", "modeling", "hierarchy", "inference", "scenario_cv", "scenario_data", "simulate_factory", "compare_configs",
        "cumulative", "staged", "alerting", "factory_scenario", "run_factory", "run_factory_staged", "export_dashboard",
        "live_engine", "live_server", "live_check"]

README = """# 저장본 {name} ({day})

이 시점의 모델과 시스템을 그대로 복사한 것입니다. **이 폴더는 고치지 말고**, 개발은 원래 폴더에서 계속하세요.

| 폴더 | 내용 |
|---|---|
| `models/` | 학습된 모델 20개. `{{k}}s/binary_{{k}}s.joblib`(공격 여부), `{{k}}s/multi_{{k}}s.joblib`(정상과 공격 7종), k = 1~10 |
| `system/` | 최종 시스템(단계별 계층형, 알림 묶기), 관리자 화면, 정유 공장 시나리오. 이 폴더만으로 실행됨 |

## 실행

관리자 화면은 `system/dashboard/index.html`을 브라우저로 엽니다.

나머지는 `system` 폴더에서 터미널을 열고 실행합니다. 처음 한 번은 패키지를 설치합니다.

```powershell
pip install -r requirements.txt
```

최종 시스템(약 4분)을 실행합니다. `artifacts/scenario/factory/`의 결과를 다시 만듭니다.

```powershell
python src/run_factory_staged.py
```

실시간 시연을 시작합니다. 모델이 1초마다 직접 판정합니다.

```powershell
python src/live_server.py
```

모델이 예시 데이터를 직접 판정하게 합니다.

```powershell
python src/inference.py --k 1 --csv sample/attack_1sec.csv
```

## 알아둘 점

- 최종 시스템의 판정 기준은 `system/artifacts/scenario/policy_staged.json`의 `approx_10`입니다. `thresholds.json`은 길이 하나만 쓰는 이전 방식(`inference.py`)의 기준입니다.
- `run_factory_staged.py`는 `models/`의 모델을 바로 부르지 않고, 교차 검증용 모델이 미리 계산한 확률(`system/artifacts/scenario/cv/`)을 씁니다. 시험할 데이터를 학습한 모델로 채점하지 않기 위해서입니다.
- `system/artifacts/models/`는 `models/`와 같은 파일입니다. `inference.py`가 이 위치에서 모델을 찾습니다.
- 다시 학습하려면 원본 CSV와 원래 폴더의 학습 코드가 필요합니다.
"""


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("name", help="저장본 이름 (예: v1)")
    name = ap.parse_args().name
    dst, art = ROOT / "saved" / name, ROOT / "artifacts"
    if dst.exists():
        sys.exit(f"{dst} 가 이미 있습니다. 다른 이름을 쓰세요.")
    from make_share import DASH, sample

    sysd = dst / "system"
    pairs = [(p, f"src/{p.name}") for p in (ROOT / "src" / f"{c}.py" for c in CODE)]
    pairs += [(ROOT / "dashboard" / f, f"dashboard/{f}") for f in DASH] + [(ROOT / "requirements.txt", "requirements.txt")]
    pairs += [(art / "scenario" / "policy_staged.json", "artifacts/scenario/policy_staged.json")]
    for d in ("cv", "factory"):
        pairs += [(p, f"artifacts/scenario/{d}/{p.name}") for p in (art / "scenario" / d).iterdir() if p.is_file()]
    pairs += [(p, f"artifacts/live/{p.name}") for p in (art / "live").iterdir()]
    models = [(p, f"{k}s/{p.name}") for k in range(1, 11) for p in (art / "models" / f"{k}s").iterdir()]
    todo = [(s, sysd / r) for s, r in pairs] + [(s, dst / "models" / r) for s, r in models]
    todo += [(s, sysd / "artifacts" / "models" / r) for s, r in models]
    for s, t in todo:
        t.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(s, t)
        if s.read_bytes() != t.read_bytes():
            sys.exit(f"복사 실패: {s}")
    (sysd / "sample").mkdir()
    for kind in ("attack", "benign"):
        (sysd / "sample" / f"{kind}_1sec.csv").write_text(sample(kind, 1), encoding="utf-8", newline="")
    (dst / "README.md").write_text(README.format(name=name, day=date.today().isoformat()), encoding="utf-8")
    for d in ("models", "system"):
        fs = [p for p in (dst / d).rglob("*") if p.is_file()]
        print(f"{d}: {len(fs)}개 파일, {sum(p.stat().st_size for p in fs) / 1e6:.0f}MB")


if __name__ == "__main__":
    main()
