"""1s multi 피처 실험: TTL/window-size 제거 여부 x 비율/밀도 파생 피처 추가 여부 (Val 기준, Test 미사용).

    python src/exp_1s_features.py
산출물: artifacts/reports/exp_1s_features/{summary.csv, per_class.csv, confusion_<variant>.csv}
"""
from __future__ import annotations

import sys
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.metrics import confusion_matrix

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(1, str(Path(__file__).resolve().parents[1]))
from train_baseline_1s import ROOT, build_dataset, lgbm, multi_metrics  # noqa: E402
from sklearn.metrics import precision_recall_fscore_support  # noqa: E402

EPS = 1e-6


def add_ratio_features(X: pd.DataFrame) -> pd.DataFrame:
    """행 단위 비율/밀도 피처 (fit 없음 → 분할 간 누수 없음)."""
    X = X.copy()
    pk = X["network_packets_all_count"]
    X["fe_bytes_total"] = pk * X["network_packet-size_avg"]
    X["fe_src_dst_pkt_ratio"] = X["network_packets_src_count"] / (X["network_packets_dst_count"] + 1)
    X["fe_payload_ratio"] = X["network_payload-length_avg"] / (X["network_packet-size_avg"] + 1)
    for f in ("syn", "ack", "rst", "fin", "psh"):
        X[f"fe_{f}_ratio"] = X[f"network_tcp-flags-{f}_count"] / (pk + 1)
    X["fe_ports_per_ip"] = X["network_ports_all_count"] / (X["network_ips_all_count"] + 1)
    X["fe_pkts_per_port"] = pk / (X["network_ports_all_count"] + 1)
    X["fe_iat_cv"] = X["network_time-delta_std_deviation"] / (X["network_time-delta_avg"] + EPS)
    X["fe_size_cv"] = X["network_packet-size_std_deviation"] / (X["network_packet-size_avg"] + 1)
    X["fe_size_range_ratio"] = X["network_packet-size_max"] / (X["network_packet-size_min"] + 1)
    return X.astype("float32")


def main() -> None:
    out = ROOT / "artifacts" / "reports" / "exp_1s_features"
    out.mkdir(parents=True, exist_ok=True)
    df, feats, _ = build_dataset(ROOT, 30.0, 42)
    tr, va = df[df.split == "train"], df[df.split == "val"]
    classes = sorted(df["label2"].unique())
    cidx = {c: i for i, c in enumerate(classes)}
    ytr, yva = tr["label2"].map(cidx).values, va["label2"].map(cidx).values
    fp = [c for c in feats if "ttl" in c or "window-size" in c]
    assert len(fp) == 8, fp

    variants = {
        "base": (feats, False),
        "no_ttl_win": ([c for c in feats if c not in fp], False),
        "base+fe": (feats, True),
        "no_ttl_win+fe": ([c for c in feats if c not in fp], True),
    }
    rows, per = [], {}
    for name, (cols, fe) in variants.items():
        Xtr, Xva = tr[cols], va[cols]
        if fe:
            Xtr, Xva = add_ratio_features(Xtr), add_ratio_features(Xva)
        m = lgbm("multiclass", 42)
        m.fit(Xtr, ytr, eval_set=[(Xva, yva)], callbacks=[lgb.early_stopping(100, verbose=False)])
        yhat_tr = np.array(classes)[m.predict(Xtr)]
        yhat = np.array(classes)[m.predict(Xva)]
        o_tr, _ = multi_metrics(tr["label2"].values, yhat_tr, classes)
        o, p = multi_metrics(va["label2"].values, yhat, classes)
        rows.append({"variant": name, "n_feat": Xtr.shape[1], "best_iter": m.best_iteration_,
                     "train_macro_f1": o_tr["macro_f1"], "val_macro_f1": o["macro_f1"],
                     "val_attack_macro_f1": o["attack_macro_f1"],
                     "gap": o_tr["macro_f1"] - o["macro_f1"]})
        per[name] = p[["precision", "recall"]]
        cm = pd.DataFrame(confusion_matrix(va["label2"].values, yhat, labels=classes), index=classes, columns=classes)
        cm.to_csv(out / f"confusion_{name}.csv")
        print(f"done {name}", flush=True)

    summ = pd.DataFrame(rows).set_index("variant")
    summ.to_csv(out / "summary.csv")
    per_all = pd.concat(per, axis=1)
    per_all.to_csv(out / "per_class.csv")

    pd.set_option("display.width", 200)
    print("\n[summary]")
    print(summ.round(4).to_string())
    print("\n[per-class val P/R]")
    print(per_all.drop(index="benign").round(3).to_string())
    for name in ("base", "base+fe"):
        cm = pd.read_csv(out / f"confusion_{name}.csv", index_col=0)
        print(f"\n[{name}] confusion focus (val counts)")
        for c in ("malware", "recon"):
            fn = cm.loc[c].drop(c)
            fpos = cm[c].drop(c)
            print(f"  true {c} -> pred : {fn[fn > 0].sort_values(ascending=False).head(3).to_dict()}"
                  f" | pred {c} <- true : {fpos[fpos > 0].sort_values(ascending=False).head(3).to_dict()}")


if __name__ == "__main__":
    main()
