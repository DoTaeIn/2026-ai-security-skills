"""Render Figure 4 with explicit wavy axis breaks; model results stay unchanged.

Run: python scripts/rebuild_performance_figures.py
Requires numpy and matplotlib. Coordinates and series retain the source values.
Method: https://matplotlib.org/stable/gallery/subplots_axes_and_figures/broken_axis.html
"""
from pathlib import Path
import json
import os

os.environ.setdefault("MPLCONFIGDIR", "/tmp/datasense-axis-mpl")
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D

ROOT = Path(__file__).resolve().parents[1]
DATA = json.loads((ROOT / "figure_data/performance_plot_data.json").read_text())
PREVIEW = Path(os.environ.get("DATASENSE_PREVIEW_DIR", "/tmp/datasense-axis-preview"))
PREVIEW.mkdir(parents=True, exist_ok=True)
plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 8.5,
    "axes.labelsize": 8.5, "xtick.labelsize": 8, "ytick.labelsize": 8.5,
    "legend.fontsize": 7.5, "pdf.fonttype": 42,
    "axes.spines.top": False, "axes.spines.right": False,
    "axes.linewidth": .6, "lines.linewidth": 1.3,
})
BLUE, ORANGE = "#18689a", "#d56d22"


def wave(fig, center, span=.032, amplitude=.006):
    """A visible wavy cut mark in figure coordinates; no metric transformation."""
    u = np.linspace(0, 1, 100)
    x = center[0] + span * (u - .5)
    y = center[1] + amplitude * np.sin(4 * np.pi * u)
    line = Line2D(x, y, transform=fig.transFigure, color="#222222",
                  linewidth=.9, clip_on=False, zorder=20)
    fig.add_artist(line)


def save(fig, name):
    # Match the original 2.64 x 2.35 inch PDF canvas to preserve LaTeX layout.
    fig.savefig(ROOT / "figs" / f"{name}.pdf")
    fig.savefig(PREVIEW / f"{name}.png", dpi=240)
    plt.close(fig)


# (a): 0--5% is retained as a small baseline segment; 5--75% is omitted.
sec = np.arange(1, 11)
full = np.array([r["macro_f1"] for r in DATA["window_macro_f1"]]) * 100
matched = np.array([r["common_macro_f1"] for r in DATA["matched_window_results"]]) * 100
assert len(full) == len(matched) == 10
assert np.all((full >= 75) & (full <= 100))
assert np.all((matched >= 75) & (matched <= 100))
fig = plt.figure(figsize=(2.64, 2.35))
top = fig.add_axes([.21, .32, .77, .65])
zero = fig.add_axes([.21, .21, .77, .045], sharex=top)
for ax in (top, zero):
    ax.plot(sec, full, "o-", markersize=3, color=BLUE, label="All eligible captures")
    ax.plot(sec, matched, "s--", markersize=3, color=ORANGE, label="Common 664 captures")
    ax.set_xlim(.5, 10.5)
top.set(ylim=(75, 100), yticks=[75, 80, 85, 90, 95, 100])
top.spines["bottom"].set_visible(False)
top.tick_params(axis="x", bottom=False, labelbottom=False)
zero.set(ylim=(0, 5), yticks=[0], xticks=sec, xlabel="Window length (seconds)")
zero.tick_params(axis="x", labelsize=7.5)
fig.text(.02, .63, "Macro-F1 (%)", rotation=90, va="center", fontsize=8.5)
top.legend(loc="lower right", frameon=False, fontsize=7)
wave(fig, (.21, .285))
save(fig, "03a_window_comparison")

# (b): the bars still have a visible zero origin; 5--90% is omitted.
labels = ["Benign", "Recon", "DoS", "DDoS", "MITM", "Malware", "Web", "Bruteforce"]
y = np.arange(8)
rec_full = np.array(DATA["recalls"]["full71"]) * 100
rec_selected = np.array(DATA["recalls"]["selected"]) * 100
assert np.all((rec_full >= 90) & (rec_full <= 100))
assert np.all((rec_selected >= 90) & (rec_selected <= 100))
fig = plt.figure(figsize=(2.64, 2.35))
zero = fig.add_axes([.31, .23, .035, .62])
high = fig.add_axes([.40, .23, .54, .62], sharey=zero)
for ax in (zero, high):
    ax.barh(y - .17, rec_full, .34, color=BLUE, label="Full71")
    ax.barh(y + .17, rec_selected, .34, color=ORANGE, label="Selected63")
    ax.set_ylim(7.6, -.6)
zero.set(xlim=(0, 5), xticks=[0], yticks=y, yticklabels=labels)
high.set(xlim=(90, 100), xticks=[90, 95, 100])
high.spines["left"].set_visible(False)
high.tick_params(axis="y", left=False, labelleft=False)
fig.text(.625, .055, "Class recall (%)", ha="center", fontsize=8.5)
handles, legend_labels = high.get_legend_handles_labels()
fig.legend(handles, legend_labels, loc="upper center", bbox_to_anchor=(.625, .98),
           ncol=2, handlelength=1, columnspacing=.6, frameon=False, fontsize=7.5)
wave(fig, (.3725, .23), span=.035)
save(fig, "03b_class_recall")
print("Rendered unchanged values with explicit wavy axis breaks.")
