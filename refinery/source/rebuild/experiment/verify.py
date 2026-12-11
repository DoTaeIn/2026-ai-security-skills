"""Regression checks for thresholds, model routing, frozen rows and all simulated actions."""
import argparse
import json
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

from fit import FEATURES, RAW, sha256
from gate import ATTACKS, HERE, METHODS, Router, Thresholds, decide


def boundary_tests():
    cases = [
        (.149999, .10, .80, .6, "NORMAL", "B_NORMAL", False, ""),
        (.15, .60, .40, .3, "NORMAL", "M_CLEARED", True, ""),
        (.15, .29999, .65, .4, "ATTACK", "M_PROMOTED", True, "recon"),
        (.15, .30, .65, .4, "CAUTION", "M_REVIEW", True, ""),
        (.379999, .35, .64, .4, "CAUTION", "M_REVIEW", True, ""),
        (.38, .20, .45, .15, "ATTACK", "B_ATTACK", True, "recon"),
        (.38, .20, .45, .149999, "ATTACK", "B_ATTACK", True, ""),
        (.38, .20, .449999, .15, "ATTACK", "B_ATTACK", True, ""),
        (.38, .53, .46, .45, "ATTACK", "B_ATTACK", True, "recon"),
        (.38, 1., 0., 0., "ATTACK", "B_ATTACK", True, ""),
    ]
    for b,benign,peak,gap,verdict,reason,called,name in cases:
        scores=pd.DataFrame([dict(binary_score=b,benign_score=benign,best_score=peak,
                             gap=gap,candidate="recon",multi_label="benign")])
        row=decide(scores,"original",Thresholds()).iloc[0]
        assert (row.verdict,row.reason,row.m_called,row.attack_type)==(verdict,reason,called,name)
        if peak==0:
            assert row.candidate_type==""

    router=object.__new__(Router)
    router.rule=Thresholds()
    history=[]
    class Stub:
        feature_names_in_=np.array(["feature"])
        def __init__(self,family):
            self.family=family
            self.classes_=np.array(["attack","benign"] if family=="B" else ["benign",*ATTACKS])
        def predict_proba(self,x):
            if self.family=="B":
                return np.column_stack([x.feature,1-x.feature])
            return np.tile([.1,0,0,.9,0,0,0,0],(len(x),1))
    def load(name):
        history.append(name)
        return Stub(name[0])
    with patch.object(router,"model",side_effect=load):
        for k in range(1,11):
            for score in (.01,.25,.9):
                history.clear()
                row=pd.DataFrame([dict(timestamp_start="2026-01-01T00:00:00Z",
                                       timestamp_end=f"2026-01-01T00:00:{k:02}Z",feature=score)])
                out=router.predict(row,on_event=lambda i,t,v: history.append(t))
                if score==.01:
                    expected=[f"B{k}"]
                elif score==.25:
                    expected=[f"B{k}",f"M{k}","ATTACK","TYPE_UPDATE"]
                else:
                    expected=[f"B{k}","ATTACK",f"M{k}","TYPE_UPDATE"]
                assert history==expected and out.k.iloc[0]==k
        history.clear()
        invalid=pd.DataFrame({"timestamp_start":["2026-01-01T00:00:00Z"]*5,
                 "timestamp_end":["bad","2026-01-01T00:00:00Z","2026-01-01T00:00:01.5Z",
                                  "2026-01-01T00:00:11Z","2025-12-31T23:59:59Z"]})
        assert router.predict(invalid).verdict.eq("INPUT_ERROR").all() and not history


def check_all(results, source):
    audit=json.loads((results/"input_audit.json").read_text())
    assert sha256(source)==audit["source_sha256"]
    routers={}
    refs=[]
    fields=["verdict","reason","m_called","attack_type","candidate_type","action"]
    columns=["csv_record","k",*[m+"_"+c for m in METHODS for c in fields]]
    for fold in range(1,6):
        folder=results/f"fold-{fold:02}"
        routers[fold]=Router(folder)
        models=json.loads((folder/"models.json").read_text())
        for name, spec in models.items():
            assert sha256(folder/f"{name}.joblib")==spec["sha256"]
        refs.append(pd.read_csv(results/"comparison"/f"ledger_fold_{fold}.csv.gz",
                    usecols=columns,keep_default_na=False).assign(fold=fold))
    ledger=pd.concat(refs,ignore_index=True).set_index("csv_record")
    assert ledger.index.is_unique
    exclude=pd.read_csv(results/"excluded_boundary.csv").csv_record.to_numpy()
    assert len(ledger)==audit["retained"] and len(exclude)==audit["excluded_boundary"]
    assert np.array_equal(np.sort(np.r_[ledger.index,exclude]),np.arange(2,audit["source_rows"]+2))
    checked=0
    for chunk in pd.read_csv(source,usecols=["timestamp_start","timestamp_end","device_mac",*FEATURES],
                             chunksize=40000,dtype=dict.fromkeys(FEATURES,"float32")):
        # Row IDs belong only to the independent reference lookup, not the model inputs.
        chunk.index=chunk.index+2
        ref=ledger.reindex(chunk.index).dropna(subset=["fold"])
        for fold,expect in ref.groupby("fold"):
            raw=chunk.loc[expect.index]
            for method in METHODS:
                actual=routers[fold].predict(raw,method)
                assert np.array_equal(actual.k,expect.k)
                for col in fields:
                    if not np.array_equal(actual[col],expect[f"{method}_{col}"]):
                        raise AssertionError(f"재생 불일치: {fold}, {method}, {col}")
            checked+=len(raw)
    assert checked==len(ledger)
    return checked


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--all",action="store_true",help="원본 행 전체를 CLI와 같은 경로로 다시 추론")
    p.add_argument("--results",type=Path,default=HERE/"results")
    p.add_argument("--source",type=Path,default=RAW)
    args=p.parse_args()
    boundary_tests()
    print("PASS: 1~10초 라우팅, 조건부 M 호출, 즉시 경보 순서, 점수 경계, 잘못된 시간 입력",flush=True)
    if args.all:
        checked=check_all(args.results,args.source)
        print(f"PASS: {checked:,}행 × {len(METHODS)}방식 = {checked*len(METHODS):,}개 판정과 모의 대응 일치")
