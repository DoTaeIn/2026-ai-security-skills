"""Rebuild Figure 1 panels at their intended printed size.

Run with Python, numpy and matplotlib. Reads the retained exact plot-data extract;
does not read the raw CSV or fit models. LaTeX supplies the subcaptions/caption.
"""
from pathlib import Path
import argparse
import json
import os

os.environ.setdefault("MPLCONFIGDIR", "/tmp/datasense-composition-mpl")
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
DATA = json.loads((ROOT / "figure_data/composition_plot_data.json").read_text())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preview-dir", type=Path)
    args = parser.parse_args()
    figs = ROOT / "figs"
    figs.mkdir(exist_ok=True)
    if args.preview_dir:
        args.preview_dir.mkdir(parents=True, exist_ok=True)
    plt.rcParams.update({
        "font.family": "DejaVu Sans", "font.size": 7.2,
        "axes.labelsize": 7.2, "xtick.labelsize": 7.1,
        "ytick.labelsize": 7.2, "legend.fontsize": 7.2,
        "pdf.fonttype": 42, "axes.spines.top": False,
        "axes.spines.right": False, "axes.linewidth": 0.6,
    })

    def save(fig, name):
        fig.canvas.draw()
        renderer = fig.canvas.get_renderer()
        # Every axis/legend text must remain inside the fixed physical canvas.
        for text in fig.findobj(matplotlib.text.Text):
            if not text.get_visible() or not text.get_text():
                continue
            box = text.get_window_extent(renderer)
            assert box.x0 >= -0.5 and box.y0 >= -0.5, (name, text.get_text(), box)
            assert box.x1 <= fig.bbox.width + 0.5 and box.y1 <= fig.bbox.height + 0.5, (name, text.get_text(), box)
        fig.savefig(figs / (name + ".pdf"))
        if args.preview_dir:
            fig.savefig(args.preview_dir / (name + ".png"), dpi=300)
        plt.close(fig)

    labels = DATA["class_labels"]
    y = np.arange(len(labels))
    assert len(labels) == len(DATA["class_counts_1s"]) == len(DATA["class_devices"]) == 8
    for name, values, color, xlabel, xlim, ticks, ticklabels in [
        ("01a_class_distribution", DATA["class_counts_1s"], DATA["class_count_color"],
         "Rows (1-second windows)", (0, 173000), [0, 70000, 140000], ["0", "70k", "140k"]),
        ("01b_device_coverage", DATA["class_devices"], DATA["coverage_color"],
         "Observed devices", (0, 44), [0, 20, 40], ["0", "20", "40"]),
    ]:
        fig, ax = plt.subplots(figsize=(2.09, 1.25))
        fig.subplots_adjust(left=0.30, right=0.97, bottom=0.29, top=0.985)
        ax.barh(y, values, height=0.65, color=color)
        ax.set_yticks(y, labels)
        ax.set_ylim(-0.55, 7.55)
        ax.invert_yaxis()
        ax.set_xlim(xlim)
        ax.set_xticks(ticks, ticklabels)
        ax.set_xlabel(xlabel, labelpad=2)
        ax.tick_params(axis="both", pad=2, length=2.5, width=0.6)
        for i, n in enumerate(values):
            label = f"{n / 1000:.1f}k" if name == "01a_class_distribution" else str(n)
            offset = 1600 if name == "01a_class_distribution" else 0.6
            ax.text(n + offset, i, label, va="center", fontsize=7.0)
        save(fig, name)

    counts = np.asarray(DATA["device_counts"], dtype=int)
    assert counts.shape == (15, 7) and np.all(counts >= 0)
    assert np.array_equal(counts.sum(axis=1), DATA["device_total_counts"])
    assert counts[:, 5].sum() == DATA["class_counts_1s"][6] == 2796
    assert np.flatnonzero(counts[:, 5]).tolist() == [1]
    fig, ax = plt.subplots(figsize=(3.3, 2.70))
    fig.subplots_adjust(left=0.36, right=0.98, bottom=0.32, top=0.985)
    y = np.arange(15)
    left = np.zeros(15, dtype=int)
    for i, category in enumerate(DATA["device_classes"]):
        ax.barh(y, counts[:, i], left=left, height=0.70,
                color=DATA["device_colors"][category], label=category)
        left += counts[:, i]
    ax.set_yticks(y, DATA["device_names"])
    ax.set_ylim(-0.55, 14.55)
    ax.invert_yaxis()
    ax.set_xlim(0, 9500)
    ax.set_xticks([0, 2000, 4000, 6000, 8000], ["0", "2000", "4000", "6000", "8000"])
    ax.set_xlabel("Number of observed 1-second attack windows", labelpad=2, fontsize=7.0)
    ax.xaxis.set_label_coords(1.0, -0.14)
    ax.xaxis.label.set_horizontalalignment("right")
    ax.tick_params(axis="both", pad=2, length=2.5, width=0.6)
    ax.grid(axis="x", color="#d7dde2", linewidth=0.4, zorder=0)
    ax.set_axisbelow(True)
    fig.legend(*ax.get_legend_handles_labels(), loc="lower center",
               bbox_to_anchor=(0.54, 0.005), ncol=4, title="Attack category",
               frameon=False, fontsize=7.0, title_fontsize=7.2,
               handlelength=0.95, handletextpad=0.3, columnspacing=0.75,
               borderaxespad=0.0, labelspacing=0.25)
    save(fig, "01c_device_attack_distribution")
    print("Wrote Figure 1 panels: 2.09x1.25in, 2.09x1.25in, 3.3x2.70in.")
    print("Preserved 8 class counts, 8 coverage counts, and all 105 device/category counts.")


if __name__ == "__main__":
    main()
