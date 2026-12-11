"""Independently count complete ten-vote decisions directly from width-indexed predictions."""
import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd


def calculate(root):
    votes = []
    for age in range(1, 11):
        rows = pd.read_csv(root/f"predictions/h{age:02}.csv.gz", dtype={"stream_id":str})
        test = rows[rows.partition.eq("test")].copy()
        test["start"] = test.tick - age + 1
        series = test.set_index(["stream_id","start"]).binary.eq("attack")
        votes.append(series.rename(age))
        if age == 1:
            roster = test.groupby("stream_id").agg(length=("tick","max"),label=("label2","first"),group=("group_id","first"))
    all_votes = pd.concat(votes, axis=1)
    complete = all_votes.dropna().astype(bool)
    initial = all_votes[1].count()
    if initial != roster.length.sum():
        raise ValueError("Missing or extra one-second tick")
    if len(complete) != (roster.length-9).clip(lower=0).sum():
        raise ValueError("Incomplete rolling ten-second coverage")
    recordings = {}
    methods = {}
    # Start index defines the clock independently of the replay state machine.
    for name, windows in (("rolling", complete),("disjoint",complete.loc[complete.index.get_level_values("start")%10==1])):
        scores = windows.sum(axis=1)
        result = pd.DataFrame({"votes":scores, "positive":scores.gt(5), "tie":scores.eq(5)}).reset_index()
        result["end_tick"] = result.start + 9
        counts = result.groupby("stream_id").agg(windows=("votes","size"),positives=("positive","sum"),ties=("tie","sum"))
        per = roster.join(counts).fillna({"windows":0,"positives":0,"ties":0})
        per["first_final_attack"] = result.loc[result.positive].groupby("stream_id").end_tick.min()
        per["method"] = name
        recordings[name] = per
        whole = result.merge(roster,left_on="stream_id",right_index=True,validate="many_to_one")
        methods[name] = {
            "all_streams":len(per), "eligible_streams":int(per.windows.gt(0).sum()),
            "eligible_attack_streams":int((per.windows.gt(0)&per.label.ne("benign")).sum()),
            "eligible_normal_streams":int((per.windows.gt(0)&per.label.eq("benign")).sum()),
            "detected_attack_streams":int((per.positives.gt(0)&per.label.ne("benign")).sum()),
            "false_positive_normal_streams":int((per.positives.gt(0)&per.label.eq("benign")).sum()),
            "complete":len(whole),"ties":int(whole.tie.sum()),
            "references_by_label":{label:{"windows":len(g),"positive":int(g.positive.sum())}
                                   for label,g in whole.groupby("label")},
            "binary_calls":int(sum((roster.length-age+1).clip(lower=0).sum() for age in range(1,11)))
                    if name=="rolling" else int(roster.length.sum()),
        }
    separate = recordings["disjoint"]; rolling = recordings["rolling"]
    attack = separate.label.ne("benign"); normal = ~attack
    before, after = separate.positives.gt(0), rolling.positives.gt(0)
    if (before & ~after).any():
        raise ValueError("Lost a matching nonoverlapping detection in rolling replay")
    both = attack & before & after
    seconds_saved = separate.loc[both,"first_final_attack"]-rolling.loc[both,"first_final_attack"]
    assert seconds_saved.ge(0).all()
    paired = dict(common_detections=int(both.sum()),earlier=int(seconds_saved.gt(0).sum()),
                  earlier_only_median_seconds=float(seconds_saved[seconds_saved.gt(0)].median()) if seconds_saved.gt(0).any() else None,
                  additional_attack_streams=int((~before & after & attack).sum()),
                  additional_normal_streams_alerted=int((~before & after & normal).sum()))
    return {"methods":methods,"paired":paired}, pd.concat(recordings.values()).reset_index()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root",type=Path,default=Path("results/continuous"))
    args = parser.parse_args()
    results, per_stream = calculate(args.root)
    report = json.loads((args.root/"replay/comparison.json").read_bytes())
    # Column names in the replay report and the independent counts are deliberately explicit.
    for name, independent in results["methods"].items():
        main = report["evaluation"]["test"][name]
        checked = {
            "complete": main["lanes"]["completed"], "ties": main["lanes"]["tie"],
            "eligible_streams": main["stream"]["observations"],
            "eligible_attack_streams": main["stream"]["attack_observations"],
            "eligible_normal_streams": main["stream"]["benign_observations"],
            "detected_attack_streams": main["stream"]["attack_detected"],
            "false_positive_normal_streams": main["stream"]["false_alerts"],
            "binary_calls": main["exposure"]["binary_calls"],
        }
        if any(independent[k] != v for k,v in checked.items()):
            raise ValueError(f"Independent lane, stream, or call counts disagree for {name}")
    (args.root/"paired_check.json").write_text(json.dumps(results,indent=2)+"\n",encoding="utf-8")
    per_stream.to_csv(args.root/"paired_streams.csv",index=False)
    print(results["paired"])
