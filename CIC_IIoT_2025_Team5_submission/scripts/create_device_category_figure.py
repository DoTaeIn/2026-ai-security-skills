"""Usage: python scripts/create_device_category_figure.py /path/to/combined_dataset.csv
Requires pandas, matplotlib. Generates figs/01c_device_category_counts.pdf.
"""
import sys
from pathlib import Path
import pandas as pd
import matplotlib.pyplot as plt

if len(sys.argv) != 2:
    raise SystemExit("Usage: python scripts/create_device_category_figure.py combined_dataset.csv")
csv = Path(sys.argv[1])
if not csv.is_file():
    raise SystemExit(f"CSV not found: {csv}")
df = pd.read_csv(csv, usecols=["device_name", "label2"])
ct = pd.crosstab(df["device_name"], df["label2"])
fig, ax = plt.subplots(figsize=(9, max(6, len(ct) * 0.22)))
im = ax.imshow(ct.values, aspect="auto", interpolation="nearest")
ax.set_xticks(range(len(ct.columns)), ct.columns, rotation=45, ha="right")
ax.set_yticks(range(len(ct.index)), ct.index, fontsize=6)
ax.set_xlabel("Class"); ax.set_ylabel("Device")
fig.colorbar(im, ax=ax, label="Window-level observation count")
fig.tight_layout()
out = Path(__file__).resolve().parents[1] / "figs/01c_device_category_counts.pdf"
fig.savefig(out, bbox_inches="tight")
print(f"Saved {out}")
