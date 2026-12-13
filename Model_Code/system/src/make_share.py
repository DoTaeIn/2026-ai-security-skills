"""팀 공유용 zip을 만든다.

    python src/make_share.py
산출물: share/datasense_dashboard.zip (기록 재생 화면만)
        share/datasense_demo.zip (시연 모드 2가지: 기록 재생 + 실시간)
        share/datasense_team.zip (문서 + models/ + system/)
"""
from __future__ import annotations

import io
import posixpath
import re
import sys
import zipfile
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from preprocess import ROOT  # noqa: E402

OUT = ROOT / "share"
DASH = ["index.html", "plant3d.js", "data.js", "attack_rows.js"]
START = ["1_replay.bat", "2_live.bat", "start_live.py", "requirements.txt"]
# 실시간 시연에 필요한 코드만
LIVE_CODE = ["live_server", "live_engine", "alerting", "export_dashboard", "factory_scenario", "scenario_cv", "scenario_data", "modeling", "preprocess"]
# 프로젝트의 문서 → zip 안의 위치
DOCS = {"docs/zip/team.md": "README.md", "docs/MODELS.md": "models/README.md", "docs/SYSTEM.md": "system/README.md",
        **{f: f for f in ("docs/TEAM_GUIDE.md", "docs/SCENARIO.md", "docs/REPORT.md", "docs/PLAN.md")}}


def files() -> dict[str, str]:
    """프로젝트 기준 경로 → zip 안의 경로. 모델은 models/, 나머지 코드와 결과는 system/에 둔다."""
    art = ROOT / "artifacts"
    out = [ROOT / f for f in START] + [ROOT / "dashboard" / f for f in DASH]
    out += [p for p in sorted((ROOT / "src").rglob("*")) if p.suffix in (".py", ".md")]
    out += [p for p in sorted((art / "reports").rglob("*")) if p.is_file()]
    out += sorted((art / "scenario" / "cv").iterdir()) + sorted((art / "scenario" / "factory").iterdir())
    out += sorted((art / "scenario").glob("policy*.json")) + sorted((art / "live").iterdir())
    # 큰 중간 결과는 빼고 요약 표만
    out += [p for d in ("mass", "install") for p in sorted((art / "scenario" / d).glob("*.csv"))]
    m = dict(DOCS)
    m.update({(r := p.relative_to(ROOT).as_posix()): f"system/{r}" for p in out})
    m.update({p.relative_to(ROOT).as_posix(): f"models/{k}s/{p.name}"
              for k in range(1, 11) for p in sorted((art / "models" / f"{k}s").iterdir())})
    return m


def relink(text: str, src: str, m: dict[str, str]) -> str:
    """문서의 상대 링크를 zip 안의 위치에 맞게 바꾼다. 묶음에 없는 파일로 가는 링크가 있으면 멈춘다."""
    def sub(x: re.Match) -> str:
        link, _, tail = x[1].partition("#")
        if not link or "://" in link:
            return x[0]
        target = m[posixpath.normpath(posixpath.join(posixpath.dirname(src), link))]
        return f"]({posixpath.relpath(target, posixpath.dirname(m[src]) or '.')}{'#' + tail if tail else ''})"
    return re.sub(r"\]\(([^)\s]+)\)", sub, text)


def sample(kind: str, k: int, n: int = 300) -> str:
    """원본 CSV에서 고르게 뽑은 예시 (inference.py 확인용)."""
    df = pd.read_csv(ROOT / f"{kind}_data" / f"{kind}_samples_{k}sec.csv", low_memory=False)
    buf = io.StringIO()
    df.iloc[:: max(len(df) // n, 1)].head(n).to_csv(buf, index=False)
    return buf.getvalue()


def main() -> None:
    OUT.mkdir(exist_ok=True)
    with zipfile.ZipFile(OUT / "datasense_dashboard.zip", "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for f in DASH:
            z.write(ROOT / "dashboard" / f, f"datasense_dashboard/{f}")
    demo = [ROOT / f for f in START] + [ROOT / "dashboard" / f for f in DASH] + [ROOT / "src" / f"{c}.py" for c in LIVE_CODE]
    demo += [ROOT / "artifacts" / "scenario" / "policy_staged.json"] + sorted((ROOT / "artifacts" / "live").iterdir())
    with zipfile.ZipFile(OUT / "datasense_demo.zip", "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        dm = {p.relative_to(ROOT).as_posix(): p.relative_to(ROOT).as_posix() for p in demo} | {"docs/zip/demo.md": "README.md"}
        for src, dst in dm.items():
            if src.endswith(".md"):
                z.writestr(f"datasense_demo/{dst}", relink((ROOT / src).read_text(encoding="utf-8"), src, dm))
            else:
                z.write(ROOT / src, f"datasense_demo/{dst}")
    m = files()
    with zipfile.ZipFile(OUT / "datasense_team.zip", "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for src, dst in m.items():
            if src.endswith(".md"):
                z.writestr(f"datasense/{dst}", relink((ROOT / src).read_text(encoding="utf-8"), src, m))
            else:
                z.write(ROOT / src, f"datasense/{dst}")
        for kind in ("attack", "benign"):
            z.writestr(f"datasense/system/sample/{kind}_1sec.csv", sample(kind, 1))
    for f in sorted(OUT.glob("*.zip")):
        print(f.name, f"{f.stat().st_size / 1e6:.1f}MB", len(zipfile.ZipFile(f).namelist()), "파일")


if __name__ == "__main__":
    main()
