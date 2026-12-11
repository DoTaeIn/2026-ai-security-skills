#!/usr/bin/env python3
"""Embed the held-out rows and model trees in one offline HTML file."""

import argparse
import json
from pathlib import Path

DEMO = Path(__file__).resolve().parent
EXPERIMENT_RESULTS = DEMO.parent / "experiment" / "results"
OUTPUT = DEMO / "index.html"


def inline_json(data):
    return json.dumps(
        data, ensure_ascii=True, allow_nan=False, separators=(",", ":")
    ).replace("<", r"\u003c")


def build():
    replay = json.loads((EXPERIMENT_RESULTS / "replay.json").read_text(encoding="utf-8"))
    models = json.loads((EXPERIMENT_RESULTS / "browser_bundle.json").read_text(encoding="utf-8"))
    if replay["policies"]["selected"] != models["policy"]:
        raise ValueError("Replay and browser model bundle use different policies.")

    traces = replay["traces"] + replay.get("width_comparisons", [])
    rows = {
        str(row["csv_record"]): row["k"]
        for trace in traces
        for row in trace["frames"]
    }
    for record, width in rows.items():
        if not models["rows"].get(record) or models["widths"].get(record) != width:
            raise ValueError(f"Missing browser feature vector for CSV record {record} at width {width}.")

    source = DEMO / "src"
    template = (source / "console.html").read_text(encoding="utf-8")
    replacements = {
        "/* EMBED_TEST_TRACES */": f"window.REFINERY_TRACES = {inline_json(replay)};",
        "/* EMBED_BROWSER_BUNDLE */": inline_json(models),
        "/* EMBED_MODEL_RUNTIME */": (DEMO / "model_runtime.js").read_text(encoding="utf-8"),
        "/* EMBED_CONSOLE_STYLE */": (source / "console.css").read_text(encoding="utf-8"),
        "/* EMBED_CHART_STYLE */": (source / "charts.css").read_text(encoding="utf-8"),
        "/* EMBED_CONSOLE_LOCALE */": (source / "i18n.js").read_text(encoding="utf-8"),
        "/* EMBED_PLANT */": (source / "plant3d.js").read_text(encoding="utf-8"),
        "/* EMBED_CHARTS */": (source / "charts.js").read_text(encoding="utf-8"),
        "/* EMBED_CONSOLE_CODE */": (source / "console.js").read_text(encoding="utf-8"),
    }
    for marker, replacement in replacements.items():
        if template.count(marker) != 1:
            raise ValueError(f"Expected one occurrence of template marker {marker}")
        template = template.replace(marker, replacement)
    return template


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Verify the existing output.")
    options = parser.parse_args()
    html = build()
    if options.check:
        if not OUTPUT.exists() or OUTPUT.read_text(encoding="utf-8") != html:
            parser.exit(1, f"{OUTPUT.name} is missing or stale. Run {Path(__file__).name}.\n")
        print(f"Verified {OUTPUT.name}.")
        return
    OUTPUT.write_text(html, encoding="utf-8")
    print(f"Built {OUTPUT.name} ({OUTPUT.stat().st_size:,} bytes).")


if __name__ == "__main__":
    main()
