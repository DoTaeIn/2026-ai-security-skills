"""DataSense (CIC IoT 2025) EDA: 데이터 무결성, 라벨 정합성, 누수 의심 컬럼, 중복 점검.

사용 예:
    python src/eda.py --k 1
    python src/eda.py --k 5 --sample 150000

산출물: artifacts/reports/eda_{k}s/
    summary.json              핵심 수치 요약
    label_distribution.csv    label1 x label2 분포 (+ label3/label4 세부 개수)
    missing_inf.csv           컬럼별 결측/inf 개수 및 label2별 결측률
    leakage_candidates.csv    컬럼별 누수 위험 점수(규칙 + 단일 피처 판별력)
    capture_segments.csv      label_full별 연속 캡처 구간(시간 인접 유출 점검)
    duplicates.csv            중복 유형별 개수
    report.md                 사람이 읽는 요약 리포트

메모리 절약: 청크로 읽고, 수치형은 float32, 리스트형 문자열(IP/MAC/포트/프로토콜)은
uint64 해시로만 보관한다. 원본 문자열은 보관하지 않는다.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import f1_score
from sklearn.model_selection import StratifiedKFold, cross_val_predict
from sklearn.tree import DecisionTreeClassifier

import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from preprocess import ID_COLS, LABEL_COLS, ROOT, TIME_COLS, is_list_col, load_source  # noqa: E402,F401


# ---------------------------------------------------------------- 지표
def cond_entropy_ratio(x: pd.Series, y: pd.Series) -> float:
    """H(y|x)/H(y). 0에 가까울수록 x 값만으로 y가 결정됨(식별자/누수 신호)."""
    py = y.value_counts(normalize=True)
    hy = -(py * np.log2(py)).sum()
    if hy == 0:
        return float("nan")
    ct = pd.crosstab(x, y)
    n = ct.values.sum()
    p_xy = ct.values / n
    p_x = p_xy.sum(1, keepdims=True)
    with np.errstate(divide="ignore", invalid="ignore"):
        h = -np.nansum(p_xy * np.log2(np.where(p_xy > 0, p_xy / p_x, 1)))
    return float(h / hy)


def pure_value_share(x: pd.Series, y: pd.Series) -> float:
    """단 하나의 label2에만 등장하는 값을 가진 행의 비율."""
    nun = pd.DataFrame({"x": x, "y": y}).groupby("x", observed=True)["y"].nunique()
    pure_vals = nun.index[nun == 1]
    return float(x.isin(pure_vals).mean())


def single_feature_f1(x: np.ndarray, y: np.ndarray, seed: int) -> float:
    """깊이 3 결정트리 한 개 피처로 label2 macro-F1 (3-fold). 높으면 지름길 피처 의심."""
    x = np.nan_to_num(x.astype("float64"), nan=-1e12, posinf=1e15, neginf=-1e15).reshape(-1, 1)
    clf = DecisionTreeClassifier(max_depth=3, class_weight="balanced", random_state=seed)
    cv = StratifiedKFold(3, shuffle=True, random_state=seed)
    pred = cross_val_predict(clf, x, y, cv=cv)
    return float(f1_score(y, pred, average="macro"))


# ---------------------------------------------------------------- 메인
def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--k", type=int, default=1)
    ap.add_argument("--data-dir", type=Path, default=ROOT)
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--sample", type=int, default=120000, help="단일 피처 판별력 계산용 층화 샘플 수")
    ap.add_argument("--gap-sec", type=float, default=None, help="연속 구간 판정 gap(기본 2*k초)")
    ap.add_argument("--block-sec", type=float, default=30.0, help="분할 그룹용 시간 블록 길이(초). 1s 기준 30s가 클래스별 그룹 수/비율 균형이 가장 좋았음")
    ap.add_argument("--seed", type=int, default=42)
    a = ap.parse_args()
    k = a.k
    out = a.out or ROOT / "artifacts" / "reports" / f"eda_{k}s"
    out.mkdir(parents=True, exist_ok=True)
    S: dict = {"k": k}

    att = load_source(a.data_dir / "attack_data" / f"attack_samples_{k}sec.csv", "attack")
    ben = load_source(a.data_dir / "benign_data" / f"benign_samples_{k}sec.csv", "benign")
    S["shape"] = {"attack": list(att.shape), "benign": list(ben.shape)}
    S["same_columns"] = list(att.columns) == list(ben.columns)
    df = pd.concat([att, ben], ignore_index=True)
    del att, ben
    for c in LABEL_COLS + ID_COLS + ["source", "log_data-types"]:
        df[c] = df[c].astype(str).astype("category")
    S["shape"]["merged"] = list(df.shape)

    num_cols = [c for c in df.columns if df[c].dtype == "float32"]
    hash_cols = [c for c in df.columns if is_list_col(c)]
    S["n_numeric_features"] = len(num_cols)

    # ---- 1. 라벨 정합성/분포
    y2 = df["label2"]
    S["label1_values"] = df["label1"].value_counts().to_dict()
    S["label1_vs_source_mismatch"] = int(
        ((df["source"] == "attack") != (df["label1"] != "benign")).sum()
    )
    S["label2_multi_label1"] = (
        df.groupby("label2", observed=True)["label1"].nunique().gt(1).sum().item()
    )
    dist = df.groupby(["label1", "label2"], observed=True).agg(
        rows=("source", "size"),
        n_label3=("label3", "nunique"),
        n_label4=("label4", "nunique"),
        n_label_full=("label_full", "nunique"),
        n_device=("device_name", "nunique"),
    ).reset_index()
    dist["pct"] = (dist["rows"] / len(df) * 100).round(2)
    dist["attack_pct"] = np.where(
        dist["label1"] != "benign", (dist["rows"] / (df["label1"] != "benign").sum() * 100).round(2), np.nan
    )
    dist = dist.sort_values("rows", ascending=False)
    dist.to_csv(out / "label_distribution.csv", index=False)
    S["label2_counts"] = dict(zip(dist["label2"], dist["rows"].astype(int)))
    S["imbalance_ratio_max_min"] = round(dist["rows"].max() / dist["rows"].min(), 1)

    # ---- 2. 결측/inf
    X = df[num_cols]
    nan_cnt = X.isna().sum()
    inf_cnt = pd.Series({c: int(np.isinf(X[c].values).sum()) for c in num_cols})
    mi = pd.DataFrame({"nan": nan_cnt, "inf": inf_cnt})
    mi = mi[(mi["nan"] > 0) | (mi["inf"] > 0)].copy()
    if len(mi):
        rates = X[mi.index].isna().groupby(y2, observed=True).mean().T.round(3)
        rates.columns = [f"nan_rate_{c}" for c in rates.columns]
        mi = mi.join(rates)
    mi.sort_values("nan", ascending=False).to_csv(out / "missing_inf.csv")
    S["missing"] = {
        "cols_with_nan": int((nan_cnt > 0).sum()),
        "cols_with_inf": int((inf_cnt > 0).sum()),
        "rows_with_any_nan": int(X.isna().any(axis=1).sum()),
        "total_inf": int(inf_cnt.sum()),
    }
    const_all = [c for c in num_cols if X[c].nunique(dropna=False) <= 1]
    S["constant_numeric_cols"] = const_all

    # ---- 3. 누수 후보
    rng = np.random.RandomState(a.seed)
    frac = min(1.0, a.sample / len(df))
    samp_idx = []
    for _, idx in df.groupby("label2", observed=True).groups.items():
        n = min(len(idx), max(50, int(round(len(idx) * frac))))
        samp_idx.extend(rng.choice(idx, n, replace=False))
    samp_idx = pd.Index(sorted(samp_idx))
    ys = y2.loc[samp_idx].astype(str).values
    rows = []
    cand_cols = TIME_COLS[1:] + ID_COLS + hash_cols + ["log_data-types"] + num_cols
    for c in cand_cols:
        s = df[c]
        r = {"column": c, "nunique": int(s.nunique()), "unique_ratio": round(s.nunique() / len(s), 4)}
        if c in TIME_COLS:
            r["rule"] = "timestamp"
        elif c in ID_COLS:
            r["rule"] = "device identifier"
        elif c in hash_cols:
            r["rule"] = "IP/MAC/port/protocol list"
        elif c == "log_data-types":
            r["rule"] = "log type list (device-specific)"
        else:
            r["rule"] = ""
        xs = s.loc[samp_idx]
        r["H(label2|x)/H(label2)"] = round(cond_entropy_ratio(xs, pd.Series(ys, index=xs.index)), 4)
        r["pure_value_share"] = round(pure_value_share(xs, pd.Series(ys, index=xs.index)), 4)
        if c in num_cols:
            r["single_feat_macroF1"] = round(single_feature_f1(xs.values, ys, a.seed), 4)
            g = s.groupby(y2, observed=True)
            nz = g.apply(lambda v: float((v.fillna(0) != 0).mean()))
            r["benign_nonzero_rate"] = round(nz.get("benign", np.nan), 3)
            r["attack_nonzero_rate_min"] = round(nz.drop("benign", errors="ignore").min(), 3)
            r["attack_nonzero_rate_max"] = round(nz.drop("benign", errors="ignore").max(), 3)
        rows.append(r)
    lk = pd.DataFrame(rows)

    def verdict(r) -> str:
        if r["rule"] in ("timestamp", "device identifier", "IP/MAC/port/protocol list"):
            return "DROP (meta/identifier)"
        if r["rule"].startswith("log type"):
            return "DROP (collection artifact)"
        if r["column"].startswith("log_") and r.get("benign_nonzero_rate", 1) == 0:
            return "REVIEW (benign always 0: capture artifact)"
        if r.get("single_feat_macroF1", 0) >= 0.6:
            return "REVIEW (strong single-feature shortcut)"
        if r["column"].startswith("network_ttl") or r["column"].startswith("network_window-size"):
            return "REVIEW (host/OS fingerprint)"
        return "KEEP"

    lk["verdict"] = lk.apply(verdict, axis=1)
    lk = lk.sort_values(["verdict", "single_feat_macroF1"], ascending=[True, False])
    lk.to_csv(out / "leakage_candidates.csv", index=False)
    S["leakage_verdict_counts"] = lk["verdict"].value_counts().to_dict()

    dev = pd.crosstab(df["device_name"], y2)
    dev.to_csv(out / "device_x_label2.csv")
    S["benign_devices"] = sorted(dev.index[dev.get("benign", pd.Series(0, index=dev.index)) > 0].tolist())
    S["devices_per_label2"] = (dev > 0).sum().to_dict()

    # ---- 4. 시간 구조: label2별 시간 범위, 윈도우 간격, 연속 구간
    ts, te = df["timestamp_start"], df["timestamp_end"]
    S["window_len_sec_median"] = float(((te - ts) / 1e9).median())
    trange = df.groupby("label2", observed=True)["timestamp_start"].agg(["min", "max"])
    trange = trange.apply(lambda c: pd.to_datetime(c, utc=True).dt.strftime("%Y-%m-%d %H:%M"))
    S["label2_time_range"] = trange.to_dict("index")
    gap_ns = int((a.gap_sec or 2 * k) * 1e9)
    # 연속 구간 = (label_full, device_name) 단위로 시간순 정렬 후 gap > 2k초 에서 끊음
    seg_rows = []
    df["_seg"] = -1
    seg_id = 0
    for (lf, dv), idx in df.groupby(["label_full", "device_name"], observed=True).groups.items():
        sub = df.loc[idx, ["timestamp_start"]].sort_values("timestamp_start")
        st = sub["timestamp_start"].values
        brk = np.r_[True, np.diff(st) > gap_ns]
        seg = np.cumsum(brk) - 1 + seg_id
        df.loc[sub.index, "_seg"] = seg
        step = np.diff(st) / 1e9
        seg_rows.append({
            "label_full": lf,
            "device_name": dv,
            "label2": df.at[idx[0], "label2"],
            "rows": len(idx),
            "segments": int(brk.sum()),
            "median_step_sec": float(np.median(step)) if len(step) else np.nan,
            "dup_start_ts": int(pd.Series(st).duplicated().sum()),
            "span_min": round((st.max() - st.min()) / 6e10, 1),
        })
        seg_id = int(seg.max()) + 1
    segdf = pd.DataFrame(seg_rows).sort_values(["label2", "rows"], ascending=[True, False])
    segdf.to_csv(out / "capture_segments.csv", index=False)
    per2 = segdf.groupby("label2").agg(
        label_full=("label_full", "nunique"), devices=("device_name", "nunique"),
        segments=("segments", "sum"), rows=("rows", "sum"),
        median_seg_rows=("rows", "median"), median_span_min=("span_min", "median"),
    )
    # 0행(무트래픽) 비율: 피처가 모두 0인 윈도우
    zero_row = (df[num_cols].fillna(0) == 0).all(axis=1)
    per2["zero_row_rate"] = zero_row.groupby(y2, observed=True).mean().round(3)
    # 로그 피처가 존재하는(비0) 비율
    if "log_messages_count" in df:
        per2["log_nonzero_rate"] = (df["log_messages_count"] > 0).groupby(y2, observed=True).mean().round(3)
    S["segments_per_label2"] = per2.to_dict("index")
    S["median_window_step_sec"] = float(segdf["median_step_sec"].median())

    # 인접 윈도우 유사도: 같은 구간 내 연속 행의 수치 피처가 완전히 같은 비율
    feat_hash = pd.util.hash_pandas_object(df[num_cols], index=False).values
    order = df.sort_values(["_seg", "timestamp_start"]).index.values
    fh, sg = feat_hash[order], df["_seg"].values[order]
    same_seg = sg[1:] == sg[:-1]
    S["adjacent_identical_feature_rate"] = round(float((fh[1:] == fh[:-1])[same_seg].mean()), 4)

    # ---- 5. 중복
    full_cols = [c for c in df.columns if c not in ("_seg", "timestamp_start", "timestamp_end")]
    full_hash = pd.util.hash_pandas_object(df[full_cols], index=False).values
    fh_s = pd.Series(feat_hash)
    lab = df["label2"].astype(str).values
    g = pd.DataFrame({"h": feat_hash, "y": lab}).groupby("h")["y"].nunique()
    conflict_hashes = g.index[g > 1]
    dup = {
        "exact_dup_rows_excl_time": int(pd.Series(full_hash).duplicated().sum()),
        "feature_dup_rows (numeric features only)": int(fh_s.duplicated().sum()),
        "feature_dup_rows_same_label2": int(pd.DataFrame({"h": feat_hash, "y": lab}).duplicated().sum()),
        "feature_vectors_with_conflicting_label2": int(len(conflict_hashes)),
        "rows_in_conflicting_vectors": int(fh_s.isin(conflict_hashes).sum()),
        "all_zero_or_nan_feature_rows": int(zero_row.sum()),
    }
    # 0행 제외 후 중복/충돌 재계산
    nz = ~zero_row.values
    g2 = pd.DataFrame({"h": feat_hash[nz], "y": lab[nz]})
    gn = g2.groupby("h")["y"].nunique()
    dup.update({
        "nonzero_rows": int(nz.sum()),
        "nonzero_feature_dup_rows": int(g2["h"].duplicated().sum()),
        "nonzero_conflicting_vectors": int((gn > 1).sum()),
        "nonzero_rows_in_conflicting_vectors": int(g2["h"].isin(gn.index[gn > 1]).sum()),
    })
    dpl = pd.DataFrame({"h": feat_hash, "y": lab})
    dup_by_class = dpl[dpl.duplicated(keep="first")].groupby("y").size()
    dup_rate = (dup_by_class / pd.Series(lab).value_counts()).round(4)
    S["duplicates"] = dup
    S["feature_dup_rate_by_label2"] = dup_rate.fillna(0).to_dict()
    conf_pairs = (
        dpl[dpl["h"].isin(conflict_hashes)].groupby("h")["y"].apply(lambda v: "|".join(sorted(set(v))))
        .value_counts().head(10)
    )
    S["top_conflict_label_pairs"] = conf_pairs.to_dict()
    pd.DataFrame(list(dup.items()), columns=["type", "count"]).to_csv(out / "duplicates.csv", index=False)

    # ---- 6. 제안 분할 규칙 시뮬레이션 (0행 제거 → 중복 제거 → 그룹 층화 분할)
    S["split_feasibility"] = split_feasibility(df, zero_row.values, feat_hash, k, a.block_sec, a.seed, out)

    # ---- 저장 + 콘솔 요약
    (out / "summary.json").write_text(json.dumps(S, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    write_report(out, S, dist, mi, lk, per2)
    print_console(S, dist, lk, per2, out)


def split_feasibility(df, zero_row, feat_hash, k, block_sec, seed, out: Path) -> dict:
    """그룹 = (label_full, block_sec 시간블록). StratifiedGroupKFold로
    test ~1/7, val ~1/6(of rest) 를 떼어 label2별 비율과 그룹 수를 확인한다."""
    from sklearn.model_selection import StratifiedGroupKFold

    keep = ~zero_row
    d = df.loc[keep, ["label2", "label_full", "_seg", "timestamp_start"]].copy()
    d["h"] = feat_hash[keep]
    d["y"] = d["label2"].astype(str)
    d = d[~d.duplicated(["h", "y"])]
    conflict = d.groupby("h")["y"].transform("nunique") > 1
    d = d[~conflict]
    # 장치는 그룹 키에서 제외: 같은 시각을 여러 장치가 동시에 관측한 행은 같은 그룹에 묶는다
    lf_code = d["label_full"].cat.codes.astype("int64")
    t0 = d.groupby("label_full", observed=True)["timestamp_start"].transform("min")
    blk = ((d["timestamp_start"] - t0) // int(block_sec * 1e9)).astype("int64")
    d["group"] = lf_code * 100000 + blk
    y, g = d["y"].values, d["group"].values

    split = np.full(len(d), "train", dtype=object)
    sgk = StratifiedGroupKFold(n_splits=7, shuffle=True, random_state=seed)
    tr, te = next(sgk.split(np.zeros(len(d)), y, g))
    split[te] = "test"
    sgk2 = StratifiedGroupKFold(n_splits=6, shuffle=True, random_state=seed)
    tr2, va2 = next(sgk2.split(np.zeros(len(tr)), y[tr], g[tr]))
    split[tr[va2]] = "val"
    d["split"] = split

    tab = pd.crosstab(d["y"], d["split"])[["train", "val", "test"]]
    gtab = d.groupby(["y", "split"])["group"].nunique().unstack(fill_value=0)[["train", "val", "test"]]
    res = tab.copy()
    for c in ["train", "val", "test"]:
        res[f"{c}_pct"] = (tab[c] / tab.sum(1) * 100).round(1)
        res[f"{c}_groups"] = gtab[c]
    res.loc["TOTAL"] = res.sum(numeric_only=True)
    for c in ["train", "val", "test"]:
        res.loc["TOTAL", f"{c}_pct"] = round(tab[c].sum() / tab.values.sum() * 100, 1)
    res.to_csv(out / "split_feasibility.csv")

    # 같은 연속구간의 인접 블록이 다른 split에 들어간 경계 수 (purge 대상)
    o = d.sort_values(["_seg", "timestamp_start"])
    b = (o["_seg"].values[1:] == o["_seg"].values[:-1]) & (o["split"].values[1:] != o["split"].values[:-1])
    return {
        "rows_after_zero_dup_conflict_removal": int(len(d)),
        "removed_zero_rows": int(zero_row.sum()),
        "block_sec": block_sec,
        "n_groups": int(d["group"].nunique()),
        "cross_split_boundaries_in_same_segment": int(b.sum()),
        "purge_windows_suggested_per_boundary": int(k),
        "table": res.reset_index().to_dict("records"),
    }


def write_report(out: Path, S: dict, dist, mi, lk, per2) -> None:
    md = [f"# EDA report — {S['k']}s window\n"]
    md.append(f"- shape: {S['shape']}\n- numeric features: {S['n_numeric_features']}\n")
    md.append("## label distribution\n" + dist.to_markdown(index=False) + "\n")
    md.append("## missing / inf\n" + (mi.to_markdown() if len(mi) else "none") + "\n")
    md.append("## leakage candidates (non-KEEP)\n" + lk[lk.verdict != "KEEP"].to_markdown(index=False) + "\n")
    md.append("## segments per label2\n" + per2.to_markdown() + "\n")
    md.append("## duplicates\n```json\n" + json.dumps(S["duplicates"], indent=2) + "\n```\n")
    sf = S["split_feasibility"]
    md.append("## proposed group-stratified split (simulation)\n"
              + pd.DataFrame(sf["table"]).to_markdown(index=False) + "\n")
    (out / "report.md").write_text("\n".join(md), encoding="utf-8")


def print_console(S, dist, lk, per2, out) -> None:
    pd.set_option("display.width", 160)
    print(f"== EDA k={S['k']}s ==  shape={S['shape']}  same_columns={S['same_columns']}")
    print(f"label1/source mismatch={S['label1_vs_source_mismatch']}  label2 w/ >1 label1={S['label2_multi_label1']}")
    print(dist[["label1", "label2", "rows", "pct", "attack_pct", "n_label3", "n_label_full", "n_device"]].to_string(index=False))
    print("missing:", S["missing"], " constant:", S["constant_numeric_cols"])
    print("benign devices:", S["benign_devices"], " devices/label2:", S["devices_per_label2"])
    print("window len(s)=", S["window_len_sec_median"], " median step(s)=", S["median_window_step_sec"],
          " adjacent identical feature rate=", S["adjacent_identical_feature_rate"])
    print(per2.to_string())
    print("time range by label2:", S["label2_time_range"])
    print("duplicates:", S["duplicates"])
    print("dup rate by label2:", S["feature_dup_rate_by_label2"])
    print("verdicts:", S["leakage_verdict_counts"])
    cols = ["column", "verdict", "single_feat_macroF1", "H(label2|x)/H(label2)", "benign_nonzero_rate"]
    print(lk[lk.verdict != "KEEP"][cols].head(25).to_string(index=False))
    print("top single-feature (KEEP):")
    print(lk[lk.verdict == "KEEP"].nlargest(8, "single_feat_macroF1")[cols].to_string(index=False))
    sf = S["split_feasibility"]
    print("split feasibility:", {k_: v for k_, v in sf.items() if k_ != "table"})
    t = pd.DataFrame(sf["table"]).set_index("y")
    print(t[["train", "val", "test", "train_pct", "val_pct", "test_pct", "train_groups", "val_groups", "test_groups"]].to_string())
    print(f"-> reports: {out}")


if __name__ == "__main__":
    main()
