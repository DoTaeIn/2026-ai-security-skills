"""Evaluate frozen test scores, verify the runtime and produce operator-facing comparisons."""
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter_ns
import argparse
import json

import numpy as np
import pandas as pd

from fit import BASE
from gate import HERE, METHODS, Router, Thresholds, decide

COLUMNS = ["binary_score","benign_score","best_score","gap","candidate","multi_label"]
KEY = ["fold","stream_id"]
ROW_STATS = ["rows","attack_rows","normal_rows","confirmed","caution_attack","missed","false_alert",
             "normal_hold","review_rows","calls_m","typed_attack","typed_correct","typed_normal",
             "attack_unknown","rescued_by_m","normal_promoted","normal_cleared","confirmed_b_missed",
             "lost_vs_b"]


def row_indicators(s, d):
    true = s.label2.ne("benign")
    alarm = d.verdict.eq("ATTACK")
    review = d.verdict.eq("CAUTION")
    name = d.attack_type.ne("")
    return pd.DataFrame(dict(rows=np.ones(len(s),dtype=int),attack_rows=true,normal_rows=~true,
               confirmed=true&alarm,caution_attack=true&review,missed=true&~(alarm|review),
               false_alert=~true&alarm,normal_hold=~true&review,review_rows=review,
               calls_m=d.m_called,typed_attack=true&name,typed_correct=true&name&d.attack_type.eq(s.label2),
               typed_normal=~true&name, attack_unknown=alarm&~name,
               rescued_by_m=true&d.reason.eq("M_PROMOTED"),normal_promoted=~true&d.reason.eq("M_PROMOTED"),
               normal_cleared=~true&d.reason.eq("M_CLEARED"),
               confirmed_b_missed=true&alarm&s.binary_score.lt(.50),
               lost_vs_b=true&~alarm&s.binary_score.ge(.50)),index=s.index)


def row_rates(frame):
    frame=frame.copy()
    def ratio(a,b):
        return a.div(b.where(b.ne(0)))
    frame["confirm_recall"]=ratio(frame.confirmed,frame.attack_rows)
    frame["flag_recall"]=ratio(frame.confirmed+frame.caution_attack,frame.attack_rows)
    frame["false_alarm_per_1k"]=1000*ratio(frame.false_alert,frame.normal_rows)
    frame["false_hold_per_1k"]=1000*ratio(frame.normal_hold,frame.normal_rows)
    frame["review_rate"]=ratio(frame.review_rows,frame.rows)
    frame["m_call_rate"]=ratio(frame.calls_m,frame.rows)
    frame["type_recall_all_attacks"]=ratio(frame.typed_correct,frame.attack_rows)
    frame["type_accuracy_displayed"]=ratio(frame.typed_correct,frame.typed_attack+frame.typed_normal)
    frame["type_accuracy_displayed_true_attacks"]=ratio(frame.typed_correct,frame.typed_attack)
    frame["confirmed_precision"]=ratio(frame.confirmed,frame.confirmed+frame.false_alert)
    return frame


def records(s,d,roster):
    valid=s.on_common_clock
    s=s.loc[valid]
    status=d.loc[valid,"verdict"]
    grouped=s[["stream_id","elapsed"]].assign(
        first=s.elapsed.where(status.eq("ATTACK")),
        first_review=s.elapsed.where(status.eq("CAUTION")),
        first_either=s.elapsed.where(status.ne("NORMAL")))
    times=grouped.groupby("stream_id",sort=False)[["first","first_review","first_either"]].min()
    return roster.join(times,on="stream_id",validate="one_to_one").merge(
        s.groupby("stream_id").size().rename("offered_rows"),how="left",on="stream_id",validate="one_to_one")


def record_stats(frame):
    attack=frame.loc[frame.label2.ne("benign")]
    normal=frame.loc[frame.label2.eq("benign")]
    values=dict(attack_records=len(attack),normal_records=len(normal),
                no_input_records=int(frame.offered_rows.eq(0).sum()),
                missed_records=int(attack["first"].isna().sum()),
                within10=int(attack["first"].le(10).sum()),
                normal_any_alert=int(normal["first"].notna().sum()),
                normal_any_hold=int(normal.first_review.notna().sum()),
                normal_any_notice=int(normal.first_either.notna().sum()))
    values.update(within10_rate=values["within10"]/len(attack),
                  normal_any_alert_rate=values["normal_any_alert"]/len(normal),
                  normal_any_notice_rate=values["normal_any_notice"]/len(normal))
    for col in ("first","first_review","first_either"):
        vals=attack[col].dropna()
        values[col+"_count"]=len(vals)
        for q,suffix in ((.5,"median"),(.95,"p95")):
            values[col+"_"+suffix]=vals.quantile(q) if len(vals) else np.nan
    return values


def fold_summary(table,keys,path):
    numeric=[c for c in table if c not in ["fold",*keys]]
    out=table.groupby(keys)[numeric].agg(["mean","std"])
    out.columns=["_".join(pair) for pair in out.columns]
    out.to_csv(path)


def benchmark(results, out):
    # Warm single-row CLI inference, including feature adaptation and routing, excluding file I/O/model load.
    examples=pd.read_csv(results/"example.csv")
    keys=pd.read_csv(results/"example_keys.csv")
    refs=pd.read_csv(results/"fold-01/scores.csv.gz").set_index("csv_record")
    sample=refs.loc[keys.csv_record].reset_index()
    router=Router(results/"fold-01")
    for k in range(1,11):
        for family in ["B","M"]:
            router.model(f"{family}{k}")
    timings=[]
    for method in METHODS:
        rule=router.rule if method=="adjusted" else Thresholds()
        expected=decide(sample,method,rule)
        actual=router.predict(examples,method)
        for c in expected:
            pd.testing.assert_series_equal(actual[c],expected[c],check_dtype=False)
        for c in ("binary_score","benign_score","best_score","gap"):
            mask=pd.Series(method!="multi",index=sample.index) if c=="binary_score" else expected.m_called
            assert actual.loc[~mask,c].isna().all()
            np.testing.assert_allclose(actual.loc[mask,c],sample.loc[mask,c],rtol=0,atol=1e-14)
        for i in range(len(examples)):
            one=examples.iloc[i:i+1]
            for repeat in range(3):
                before=perf_counter_ns()
                decision=router.predict(one,method)
                elapsed=(perf_counter_ns()-before)/1e6
                timings.append(dict(method=method,k=int(keys.k.iloc[i]),csv_record=int(keys.csv_record.iloc[i]),
                               repeat=repeat+1,m_called=bool(decision.m_called.iloc[0]),milliseconds=elapsed))
    t=pd.DataFrame(timings)
    t.to_csv(out/"timings.csv",index=False)
    t.groupby("method").milliseconds.agg(samples="size",median_ms="median",p95_ms=lambda v:v.quantile(.95)
                                        ).to_csv(out/"timing_summary.csv")


def run(results, out):
    roster=pd.read_csv(results/"roster.csv")
    base=pd.read_csv(BASE/"records.csv.gz").query("policy=='baseline'")
    keys=["stream_id","device_mac","label_full","group_id","label2","start_utc","end_utc","length_seconds"]
    common=roster[["fold","stream_id","label2","length_seconds"]]
    paired=common.merge(base,on=KEY,validate="one_to_one",how="outer",indicator=True)
    assert paired._merge.eq("both").all() and paired.truth.eq(paired.label2).all() and paired.seconds.eq(paired.length_seconds).all()
    row_tables=[]
    type_tables=[]
    record_tables=[]
    total_rows=0
    for fold in range(1,6):
        directory=results/f"fold-{fold:02}"
        test_roster=roster.loc[roster.fold.eq(fold)]
        original_roster=pd.read_csv(BASE/f"fold-{fold:02}"/"stream_roster.csv").query("partition=='test'")
        pd.testing.assert_frame_equal(test_roster[keys].sort_values("stream_id").reset_index(drop=True),
                                    original_roster[keys].sort_values("stream_id").reset_index(drop=True))
        scores=pd.read_csv(directory/"scores.csv.gz")
        assert scores.fold.eq(fold).all() and scores.csv_record.is_unique
        total_rows+=len(scores)
        rule=Thresholds(**json.loads((directory/"policy.json").read_text())["adjusted"])
        ledger=scores[["csv_record","group_id","device_mac","timestamp_start","timestamp_end","k","label2",
                       "stream_id","elapsed","binary_score","benign_score","best_score","gap","candidate","multi_label"]].copy()
        for method in METHODS:
            d=decide(scores,method,rule if method=="adjusted" else Thresholds())
            counts=row_indicators(scores,d)
            by_k=counts.groupby(scores.k).sum()
            by_k.loc[0]=by_k.sum()
            row_tables.append(by_k.reset_index().assign(method=method,fold=fold))
            type_tables.append(counts.groupby([scores.k,scores.label2]).sum().reset_index().assign(fold=fold,method=method))
            for c in d:
                ledger[f"{method}_{c}"]=d[c]
            for k,subset in [(0,scores),*scores.groupby("k",sort=False)]:
                rec=records(subset,d.loc[subset.index],test_roster[["fold","stream_id","label2","length_seconds"]])
                record_tables.append(rec.assign(k=k,method=method))
        ledger.to_csv(out/f"ledger_fold_{fold}.csv.gz",index=False,compression={"method":"gzip","compresslevel":3})
    assert total_rows == json.loads((results/"input_audit.json").read_text())["retained"]
    rows=pd.concat(row_tables,ignore_index=True)
    rates=row_rates(rows)
    rates.to_csv(out/"row_by_fold_width.csv",index=False)
    fold_summary(rates,["method","k"],out/"row_mean_sd.csv")
    row_rates(rows.groupby(["method","k"])[ROW_STATS].sum().reset_index()).to_csv(out/"row_pooled.csv",index=False)
    types=pd.concat(type_tables,ignore_index=True)
    types.to_csv(out/"type_by_fold_width.csv",index=False)
    type_pool=types.groupby(["method","k","label2"])[ROW_STATS].sum().reset_index()
    all_k=types.groupby(["method","label2"])[ROW_STATS].sum().reset_index().assign(k=0)
    row_rates(pd.concat([all_k,type_pool],ignore_index=True)).to_csv(out/"type_pooled.csv",index=False)
    historical=paired[KEY+["label2","length_seconds","first","first_review","first_either"]].copy()
    historical=historical.assign(offered_rows=historical.length_seconds,method="previous_B1_M2",k=0)
    rec=pd.concat([*record_tables,historical],ignore_index=True)
    rec["offered_rows"]=rec.offered_rows.fillna(0).astype(int)
    rec.to_csv(out/"records.csv.gz",index=False)
    for groupcols,name in ((["method","k","fold"],"record_by_fold_width"),(["method","k"],"record_pooled")):
        summary=pd.DataFrame([{**dict(zip(groupcols,key)),**record_stats(data)} for key,data in rec.groupby(groupcols)])
        summary.to_csv(out/(name+".csv"),index=False)
        if "fold" in groupcols:
            fold_summary(summary,["method","k"],out/"record_mean_sd.csv")
    comp=rec[(rec.k==0)&(rec.method!="previous_B1_M2")].merge(historical[KEY+["first"]].rename(
        columns={"first":"previous_first"}),on=KEY,validate="many_to_one")
    comp["delta_seconds"]=comp["first"]-comp.previous_first
    comp.to_csv(out/"paired_records.csv.gz",index=False)
    benchmark(results,out)


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--results",type=Path,default=HERE/"results")
    p.add_argument("--output",type=Path,default=None)
    a=p.parse_args()
    output=a.output or a.results/"comparison"
    if output.exists(): p.error("새 --output 폴더를 지정하세요.")
    with TemporaryDirectory(dir=output.parent,prefix=".bm-eval-") as tmp:
        stage=Path(tmp)/"comparison"
        stage.mkdir()
        run(a.results,stage)
        stage.rename(output)
