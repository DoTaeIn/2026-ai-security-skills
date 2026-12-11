"""Rebuild the grouped five-fold experiment on the original aggregate rows."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory
import argparse
import json
import sys

import joblib
import numpy as np
import pandas as pd
from sklearn.impute import SimpleImputer
from sklearn.metrics import f1_score
from sklearn.pipeline import Pipeline
from sklearn.tree import DecisionTreeClassifier
from threadpoolctl import threadpool_limits

from gate import HERE, CLASSES, Thresholds, durations, attack_score, multi_scores, verdicts

ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
from scripts.build_splits import read_split_summary, sha256
from scripts.train_models import FEATURES
from scripts.datasense_models import MAX_DEPTHS, CLASS_WEIGHTS, MIN_SAMPLES_LEAF, RANDOM_STATE

SPLITS = ROOT / "results/voting/splits"
CAPTURES = ROOT / "results/continuous_cv5/capture_folds.csv"
BASE = ROOT / "baseline/results"
RAW = ROOT / "raw/combined_dataset.csv"
FEATURES = list(FEATURES)


def save_json(path, data):
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False)+"\n")


def prepare(source, stage):
    summary = read_split_summary(SPLITS)
    digest = sha256(source)
    if digest != summary["source"]["sha256"]:
        raise ValueError("원본 CSV 해시 불일치")
    tags = ["device_mac","label_full","label1","label2","timestamp_start","timestamp_end"]
    data = pd.read_csv(source, usecols=tags+FEATURES, dtype=dict.fromkeys(FEATURES, "float32"))
    data[FEATURES] = data[FEATURES].replace([np.inf,-np.inf],np.nan)
    data["csv_record"] = np.arange(2,len(data)+2)
    assignments = pd.read_csv(SPLITS/"assignments.csv.gz", usecols=["csv_record","window_seconds","group_id"])
    if not np.array_equal(assignments.csv_record,data.csv_record):
        raise ValueError("원본 행과 기존 분할 인덱스 불일치")
    data["group_id"] = assignments.group_id
    width, start, end = durations(data)
    if width.isna().any() or not np.array_equal(width.to_numpy(int), assignments.window_seconds):
        raise ValueError("집계 길이 검증 실패")
    data["k"] = width.astype("int8")
    # The original group envelopes include whole aggregates, including trailing partial captures.
    groups = pd.read_csv(SPLITS/"groups.csv").set_index("group_id")
    for col in ("start_utc","end_utc"):
        groups[col] = pd.to_datetime(groups[col],utc=True,format="mixed")
    ordered = groups.sort_values("start_utc")
    if (ordered.start_utc.iloc[1:].array < ordered.end_utc.iloc[:-1].array).any():
        raise ValueError("수집 경계 중첩")
    caps = pd.read_csv(CAPTURES).set_index("group_id")
    normal = data.label2.eq("benign")
    if not (normal.eq(data.label1.eq("benign")).all() and set(data.label2)==set(CLASSES)
            and data.group_id.map(groups.label2).eq(data.label2).all()):
        raise ValueError("원본 그룹 라벨 불일치")
    attack = ~normal
    if ((start[attack] < data.loc[attack,"group_id"].map(groups.start_utc)) |
        (end[attack] > data.loc[attack,"group_id"].map(groups.end_utc))).any():
        raise ValueError("공격 수집 경계를 벗어난 행")
    normals = caps[caps.label2.eq("benign")].sort_values("start_utc")
    bounds = pd.to_datetime(normals.start_utc,utc=True,format="mixed")
    edges = pd.to_datetime(normals.end_utc,utc=True,format="mixed")
    if not (np.array_equal(bounds.iloc[1:].array,edges.iloc[:-1].array)
            and (edges-bounds).dt.total_seconds().eq(720).all()
            and start[normal].min() == bounds.min() and end[normal].max() == edges.max()):
        raise ValueError("정상 12분 블록 경계 불일치")
    block = pd.cut(start[normal],bins=[*bounds,edges.iloc[-1]],labels=normals.index,right=False)
    data.loc[normal,"group_id"] = block.astype(str)
    data["fold"] = data.group_id.map(caps.fold).astype(int)
    assert data.group_id.map(caps.label2).eq(data.label2).all()
    boundary = normal & end.gt(data.group_id.map(dict(zip(normals.index,edges))))
    excluded = data.loc[boundary,["csv_record","device_mac","group_id","k","timestamp_start","timestamp_end"]]
    excluded.to_csv(stage/"excluded_boundary.csv",index=False)
    roster = pd.read_csv(BASE/"fold-01/stream_roster.csv").drop(columns="partition")
    merge_keys = ["group_id","device_mac","label_full","label2"]
    data = data.loc[~boundary].merge(roster[merge_keys+["stream_id","start_utc","end_utc"]],
                                    on=merge_keys,how="left",validate="many_to_one")
    width,start,end = durations(data)
    stream_start = pd.to_datetime(data.start_utc,utc=True,format="mixed")
    stream_end = pd.to_datetime(data.end_utc,utc=True,format="mixed")
    data["elapsed"] = (end-stream_start).dt.total_seconds()
    data["on_common_clock"] = start.ge(stream_start) & end.le(stream_end)
    # All frozen 1s inputs must reproduce every device-second exactly.
    ones = data[data.k.eq(1)]
    assert ones.on_common_clock.all()
    assert ones.groupby("stream_id").size().sort_index().equals(
        roster.set_index("stream_id").length_seconds.sort_index())
    audit = dict(source_sha256=digest, source_rows=len(assignments), retained=len(data),
                 excluded_boundary=len(excluded), excluded_by_width={int(k):int(n) for k,n in excluded.k.value_counts().items()},
                 common_rows=int(data.on_common_clock.sum()), paired_streams=len(roster),
                 capture_folds_sha256=sha256(CAPTURES), assignments_sha256=sha256(SPLITS/"assignments.csv.gz"),
                 feature_columns=FEATURES, source="original_preaggregated_csv")
    save_json(stage/"input_audit.json",audit)
    roster.assign(fold=roster.group_id.map(caps.fold)).to_csv(stage/"roster.csv",index=False)
    data.groupby(["fold","k","label2"]).size().rename("rows").to_csv(stage/"coverage.csv")
    sample = data[data.fold.eq(1)].groupby(["k","label2"],sort=True).head(1)
    sample[["device_mac","timestamp_start","timestamp_end",*FEATURES]].to_csv(stage/"example.csv",index=False)
    sample[["csv_record","k","label2"]].to_csv(stage/"example_keys.csv",index=False)
    print("input", {k:audit[k] for k in ["source_rows","retained","excluded_boundary","common_rows"]},flush=True)
    return data


def fit_width(k, data, fold, directory):
    rows = data.loc[data.k.eq(k)]
    val_fold = fold%5+1
    train = rows.loc[~rows.fold.isin((fold,val_fold))]
    valid = rows.loc[rows.fold.eq(val_fold)]
    held = rows.loc[rows.fold.isin((fold,val_fold))]
    assert set(train.group_id).isdisjoint(held.group_id)
    assert set(train.label2) == set(valid.label2) == set(rows.loc[rows.fold.eq(fold),"label2"]) == set(CLASSES)
    x, v, h = (frame[FEATURES] for frame in (train, valid, held))
    if x.isna().all().any():
        raise ValueError("전체 학습값이 결측인 특징")
    scores = held[["csv_record","group_id","device_mac","timestamp_start","timestamp_end","fold","k",
                   "label2","stream_id","elapsed","on_common_clock"]].copy()
    models = {}
    for family,target in (("B","label1"),("M","label2")):
        best_rank = None
        candidates = []
        for depth,weight in product(MAX_DEPTHS,CLASS_WEIGHTS):
            pipe = Pipeline([("imputer",SimpleImputer(strategy="median")),
                             ("tree",DecisionTreeClassifier(max_depth=depth,class_weight=weight,
                                    min_samples_leaf=MIN_SAMPLES_LEAF,random_state=RANDOM_STATE))])
            pipe.fit(x,train[target])
            score = float(f1_score(valid[target],pipe.predict(v),average="macro",zero_division=0))
            candidates.append(dict(depth=depth,weight=weight,macro_f1=score))
            rank = (-score,depth,weight is not None)
            if best_rank is None or rank < best_rank:
                best_rank,best,choice = rank,pipe,candidates[-1]
        name = f"{family}{k}"
        path = directory/f"{name}.joblib"
        joblib.dump(best,path,compress=3)
        restored = joblib.load(path)
        assert np.array_equal(best.predict_proba(h),restored.predict_proba(h))
        models[name] = dict(selected=choice,validation_candidates=candidates,classes=list(best.classes_),
                            sha256=sha256(path),train=len(train),validation=len(valid),test=len(held)-len(valid))
        if family=="B":
            scores["binary_score"] = attack_score(best,h)
        else:
            scores = scores.join(multi_scores(best,h),validate="one_to_one")
    return scores,models


def choose(validation):
    b, benign, peak = [validation[c].to_numpy() for c in ["binary_score","benign_score","best_score"]]
    truth = validation.label2.ne("benign").to_numpy()
    original = Thresholds()
    best = original
    def counts(rule):
        a,c = verdicts(b,benign,peak,rule)
        return tuple(int(np.count_nonzero(mask)) for mask in
                     (a & truth,(a|c) & truth,(a|c) & ~truth,a & ~truth))
    ref = counts(original)
    burden = ref[2:]
    trials=[]
    for values in product((.10,.15,.20),(.30,.38,.45,.50),(.50,.60,.70),(.55,.65,.75)):
        rule = Thresholds(*values)
        result = counts(rule)
        feasible = result[0]>=ref[0] and result[1]>=ref[1]
        trials.append(dict(**asdict(rule),attack_confirmed=result[0],attack_flagged=result[1],
                           normal_flagged=result[2],normal_confirmed=result[3],feasible=feasible))
        if feasible and result[2:] < burden:
            best,burden = rule,result[2:]
    return best,trials


def run(stage, source, jobs):
    data = prepare(source,stage)
    for fold in range(1,6):
        directory = stage/f"fold-{fold:02}"
        directory.mkdir()
        with ThreadPoolExecutor(max_workers=jobs) as pool:
            results = list(pool.map(lambda k: fit_width(k,data,fold,directory),range(1,11)))
        scores = pd.concat([s for s,_ in results]).sort_values("csv_record")
        save_json(directory/"models.json",{k:v for _,models in results for k,v in models.items()})
        valid = scores[scores.fold.ne(fold)]
        rule,trials = choose(valid)
        save_json(directory/"policy.json",dict(original=asdict(Thresholds()),adjusted=asdict(rule),
                  validation_fold=fold%5+1,test_fold=fold))
        pd.DataFrame(trials).to_csv(directory/"validation_grid.csv",index=False)
        scores.loc[scores.fold.eq(fold)].to_csv(directory/"scores.csv.gz",index=False,
                                                compression={"method":"gzip","compresslevel":2})
        print(f"fold {fold}: 20 models verified; adjusted {rule}",flush=True)


if __name__=="__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source",type=Path,default=RAW)
    p.add_argument("--output",type=Path,default=HERE/"results")
    p.add_argument("--jobs",type=int,default=4)
    args=p.parse_args()
    if args.output.exists(): p.error("기존 결과를 보존합니다. 새 --output 폴더를 지정하세요.")
    with TemporaryDirectory(dir=args.output.parent,prefix=".bm-training-") as tmp, threadpool_limits(limits=1):
        stage=Path(tmp)/"results"
        stage.mkdir()
        run(stage,args.source,args.jobs)
        stage.rename(args.output)
