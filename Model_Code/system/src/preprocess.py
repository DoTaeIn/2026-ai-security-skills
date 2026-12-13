"""공통 전처리 모듈 — 로딩, 0행 규칙, 누수 차단, 그룹 분할, 경계 퍼지, 파생 피처.

파이프라인 (k = 1..10 공통):
  1. 로딩       : 수치 피처 float32, 리스트형 문자열(IP/MAC/포트/프로토콜)은 해시로만 보관
  2. 0행 규칙   : 수치 피처가 모두 0(또는 NaN)인 윈도우 = NO_TRAFFIC → 학습·평가에서 제외,
                  운영 시 모델을 호출하지 않고 규칙으로 판정 (inference.py)
  3. 메타 제외  : 타임스탬프·장치 식별자·IP/MAC/포트/프로토콜 목록·log_data-types (17개)
  4. 중복 제거  : (피처, label2) 중복 → 라벨 충돌 벡터 제거
  5. 그룹 분할  : (label_full, 30s 블록) StratifiedGroupKFold → test ~1/7, val ~1/6(of rest)
  6. 경계 퍼지  : 같은 (label_full, device) 구간에서 split이 다른 두 윈도우의 시작 시각 차
                  < (윈도우 길이 + 간격) 이면 우선순위 train > val > test 중 낮은 쪽 제거
  7. 파생 피처  : 비율/밀도 13개 (행 단위, fit 없음 → 분할 간 누수 없음)
"""
from __future__ import annotations

import gc
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.model_selection import StratifiedGroupKFold

ROOT = Path(__file__).resolve().parents[1]

LABEL_COLS = ["label_full", "label1", "label2", "label3", "label4"]
TIME_COLS = ["timestamp", "timestamp_start", "timestamp_end"]
ID_COLS = ["device_name", "device_mac"]
LIST_PREFIXES = ("network_ips_", "network_macs_", "network_ports_", "network_protocols_")
PRIORITY = {"train": 0, "val": 1, "test": 2}
EPS = 1e-6

NO_TRAFFIC = "NO_TRAFFIC"
FINGERPRINT_PATTERNS = ("network_ttl", "network_window-size")  # 호스트/OS 지문 후보 8개


def is_list_col(c: str) -> bool:
    return c.startswith(LIST_PREFIXES) and not c.endswith("_count")


def meta_columns(columns) -> list[str]:
    """학습에서 제외하는 메타 컬럼 17개 (timestamp는 로드 시 start/end로 대체)."""
    return [c for c in columns if c in TIME_COLS[1:] or c in ID_COLS or is_list_col(c)] + ["log_data-types"]


# ------------------------------------------------------------------ 로딩
def load_source(path: Path, source: str, chunksize: int = 20000) -> pd.DataFrame:
    head = pd.read_csv(path, nrows=500)
    num_cols = head.select_dtypes("number").columns.tolist()
    dtypes = {c: "float32" for c in num_cols}
    parts = []
    for ch in pd.read_csv(path, dtype=dtypes, chunksize=chunksize, low_memory=False):
        out = pd.DataFrame(index=ch.index)
        for c in ch.columns:
            if c in num_cols:
                out[c] = ch[c]
            elif c in LABEL_COLS or c in ID_COLS or c == "log_data-types":
                out[c] = ch[c].astype("category")
            elif c in ("timestamp_start", "timestamp_end"):
                out[c] = pd.to_datetime(ch[c], format="ISO8601", utc=True).astype("int64")
            elif c == "timestamp":
                continue
            else:
                out[c] = pd.util.hash_pandas_object(ch[c].fillna(""), index=False).values
        parts.append(out)
    df = pd.concat(parts, ignore_index=True)
    for c in df.columns:
        if df[c].dtype == object:
            df[c] = df[c].astype("category")
    df["source"] = source
    return df


# ------------------------------------------------------------------ 0행 규칙
def clean_numeric(X: pd.DataFrame) -> pd.DataFrame:
    """운영 입력 정리: ±inf → NaN (LightGBM이 NaN을 결측으로 처리). 학습 데이터에는 inf/NaN 0건."""
    return X.replace([np.inf, -np.inf], np.nan)


def is_zero_row(X: pd.DataFrame) -> np.ndarray:
    """수치 피처가 전부 0 또는 NaN인 윈도우 = 트래픽 없음(NO_TRAFFIC)."""
    return (clean_numeric(X).fillna(0) == 0).all(axis=1).values


# ------------------------------------------------------------------ 파생 피처
def add_ratio_features(X: pd.DataFrame) -> pd.DataFrame:
    """행 단위 비율/밀도 피처 13개."""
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


def make_features(df: pd.DataFrame, base_feats: list[str], drop_fingerprint: bool = False) -> pd.DataFrame:
    """모델 입력 생성: 기본 수치 피처 (+ 지문 피처 제외 옵션) + 파생 피처."""
    cols = [c for c in base_feats if not (drop_fingerprint and c.startswith(FINGERPRINT_PATTERNS))]
    return add_ratio_features(clean_numeric(df[cols]))


# ------------------------------------------------------------------ 분할/퍼지
def window_structure(df: pd.DataFrame) -> dict:
    out = {}
    for src, d in df.groupby("source", observed=True):
        d = d.sort_values(["_segkey", "timestamp_start"])
        ln = (d["timestamp_end"] - d["timestamp_start"]) / 1e9
        st = np.diff(d["timestamp_start"].values) / 1e9
        same = d["_segkey"].values[1:] == d["_segkey"].values[:-1]
        st = st[same & (st > 0)]
        out[str(src)] = {
            "len_sec": float(np.median(ln)),
            "step_sec": float(np.median(st)) if len(st) else float("nan"),
            "overlap_share": float((st < np.median(ln)).mean()) if len(st) else 0.0,
        }
    return out


def purge_victims(seg, ts, pr, purge_ns: int, max_shift: int = 6) -> np.ndarray:
    """seg/ts는 (segkey, timestamp) 정렬 상태. 우선순위(pr)가 다른 인접 윈도우 중 낮은 쪽 표시."""
    victim = np.zeros(len(seg), dtype=bool)
    for j in range(1, max_shift + 1):
        a, b = slice(0, len(seg) - j), slice(j, len(seg))
        hit = (seg[a] == seg[b]) & (pr[a] != pr[b]) & ((ts[b] - ts[a]) < purge_ns)
        ia, ib = np.where(hit)[0], np.where(hit)[0] + j
        victim[np.where(pr[ia] > pr[ib], ia, ib)] = True
    return victim


def build_dataset(k: int, block_sec: float = 30.0, seed: int = 42, max_shift: int = 6):
    """k초 데이터 전처리 + Train/Val/Test 분할. 반환: (df, base_feats, log)."""
    att = load_source(ROOT / "attack_data" / f"attack_samples_{k}sec.csv", "attack")
    ben = load_source(ROOT / "benign_data" / f"benign_samples_{k}sec.csv", "benign")
    df = pd.concat([att, ben], ignore_index=True)
    del att, ben
    gc.collect()
    feats = [c for c in df.columns if df[c].dtype == "float32"]
    log: dict = {"raw_rows": len(df), "dropped_meta_cols": len(meta_columns(df.columns)),
                 "n_base_features": len(feats)}
    df = df[["source", "label_full", "label1", "label2", "device_name", "timestamp_start", "timestamp_end"] + feats]
    for c in ("source", "label_full", "label1", "label2", "device_name"):
        df[c] = df[c].astype(str)
    df["_segkey"] = df["label_full"] + "|" + df["device_name"]
    struct = window_structure(df)
    log["window_structure"] = struct

    zero = is_zero_row(df[feats])
    df = df.loc[~zero]
    log["removed_zero_rows"] = int(zero.sum())
    df = df.assign(_h=pd.util.hash_pandas_object(df[feats], index=False).values)
    n0 = len(df)
    df = df[~df.duplicated(["_h", "label2"])]
    log["removed_dup_rows"] = n0 - len(df)
    conflict = df.groupby("_h")["label2"].transform("nunique") > 1
    df = df[~conflict].copy()
    log["removed_conflict_rows"] = int(conflict.sum())

    t0 = df.groupby("label_full")["timestamp_start"].transform("min")
    df["group"] = pd.factorize(df["label_full"])[0].astype("int64") * 100000 + (
        (df["timestamp_start"] - t0) // int(block_sec * 1e9)).astype("int64")
    y, g = df["label2"].values, df["group"].values
    split = np.full(len(df), "train", dtype=object)
    tr, te = next(StratifiedGroupKFold(7, shuffle=True, random_state=seed).split(np.zeros(len(df)), y, g))
    split[te] = "test"
    _, va = next(StratifiedGroupKFold(6, shuffle=True, random_state=seed).split(np.zeros(len(tr)), y[tr], g[tr]))
    split[tr[va]] = "val"
    df["split"] = split

    ln = max(v["len_sec"] for v in struct.values())
    step = np.nanmax([v["step_sec"] for v in struct.values()])
    purge_ns = int((ln + step) * 1e9)
    o = df.sort_values(["_segkey", "timestamp_start"])
    victim = purge_victims(o["_segkey"].values, o["timestamp_start"].values,
                           o["split"].map(PRIORITY).values, purge_ns, max_shift)
    df = df.drop(index=o.index.values[victim])
    log.update({"purge_window_sec": round(purge_ns / 1e9, 2), "purged_rows": int(victim.sum()),
                "final_rows": len(df), "_purge_ns": purge_ns})
    return df[["label1", "label2", "split", "group", "_segkey", "timestamp_start"] + feats], feats, log


BENIGN_BLOCK_SEC = 60


def scenario_groups(pool: pd.DataFrame) -> np.ndarray:
    """시나리오 홀드아웃용 그룹: 공격은 label_full 전체, 정상(단일 label_full)은 1분 블록."""
    lf = pool["_segkey"].str.split("|", n=1).str[0]
    ben = (pool["label1"] == "benign").values
    key = lf.where(~ben, "benign_blk" + (pool["timestamp_start"] // int(BENIGN_BLOCK_SEC * 1e9)).astype(str))
    return pd.factorize(key)[0]
