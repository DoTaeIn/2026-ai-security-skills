"""Compare the adopted B1-to-M2 rule and threshold proposals on identical records."""
import itertools
from pathlib import Path

import numpy as np
import pandas as pd

OUT = Path("results")
GRID = list(itertools.product([.10,.15,.20],[.38,.45,.50]))

def replay(df,limits):
    df=df.copy()
    g=df.groupby("stream_id",sort=False)
    prev=g.b.shift()
    strong=df.best.ge(.65)&df.p_benign.lt(.30)
    safe=df.p_benign.ge(.60)&df.best.lt(.65)
    if limits is None:
        direct=review=middle=pd.Series(False,index=df.index)
        pending=df.b_hit
        call=g.b_hit.shift(fill_value=False)
        reattack=call & df.m_label.ne("benign")
        primary_type=direct
    else:
        low,high=limits
        direct=df.b.ge(high)
        middle=df.b.ge(low)&~direct
        pending=middle
        prev_middle=prev.ge(low)&prev.lt(high)
        call=prev.ge(low)
        reattack=prev_middle&strong
        review=prev_middle&~strong&~safe
        primary_type=prev.ge(high)
    df["direct"]=direct
    df["reattack"]=reattack
    df["attack"]=direct|reattack
    df["review"]=review
    df["pending"]=pending
    df["call"]=call
    df["conflict"]=primary_type&df.m_label.eq("benign")
    df["known_type"]=reattack|(primary_type & ~df.conflict & df.best.ge(.45)&df.gap.ge(.15))
    df["type_from_primary"]=primary_type
    df["type_request_incomplete"]=(direct|pending)&g.tick.shift(-1).isna()
    df["display"]=np.select([df.attack,review,pending],["attack","review","pending"],default="normal")
    active=df.attack|review
    opens=active & ~active.groupby(df.stream_id).shift(fill_value=False)
    df["episode"]=opens.groupby(df.stream_id).cumsum().where(active)
    group=[df.stream_id,df.episode]
    rank=df.attack.groupby(group).cumsum()
    df["urgent_item"]=df.attack&rank.eq(1)
    df["review_item"]=review&opens&~df.attack
    df["escalation"]=df.urgent_item & ~opens
    # Link type evidence to the lane that produced this tick's attack. Prefer a
    # simultaneously completed M2 confirmation when both routes fire.
    next_known=df.known_type.groupby(df.stream_id).shift(-1,fill_value=False)
    next_type=g.candidate.shift(-1)
    df["first_lane_type"]=df.candidate.where(reattack,next_type.where(direct&next_known)).where(df.attack)
    df["type_tick"]=(df.tick+(direct&~reattack).astype(int)).where(df.first_lane_type.notna())
    return df


def records(d):
    g=d.groupby("stream_id",sort=False)
    out=g.agg(truth=("label2","first"),seconds=("tick","size"),attack_ticks=("attack","sum"),review_ticks=("review","sum"),urgent_items=("urgent_item","sum"),review_items=("review_item","sum"),escalations=("escalation","sum"),m_calls=("call","sum"),incomplete=("type_request_incomplete","sum"),conflict_calls=("conflict","sum"))
    hits=d[d.attack].drop_duplicates("stream_id").set_index("stream_id")
    out["first"]=hits.tick
    out["first_from_m2"]=hits.reattack
    out["first_type"]=hits.first_lane_type
    out["type_tick"]=hits.type_tick
    out["first_review"]=d[d.review].groupby("stream_id").tick.min()
    out["first_either"]=out[["first","first_review"]].min(axis=1)
    pd.testing.assert_series_equal(out["first"],d[d.urgent_item].groupby("stream_id").tick.min().reindex(out.index),check_names=False,check_dtype=False)
    return out.reset_index()


def metrics(r):
    a=r[r.truth!="benign"]; n=r[r.truth=="benign"]
    hits=a[a["first"].notna()]
    known=hits[hits.first_type.notna()]
    values=dict(attacks=len(a), normals=len(n),missed=a["first"].isna().sum(),
                median=a["first"].median(),p95=a["first"].quantile(.95),
                fp=n["first"].notna().sum(),fp_rate=n["first"].notna().mean(),
                n_review_records=n.first_review.notna().sum(),n_overlap=(n.first_review.notna()&n["first"].notna()).sum(),
                n_attack_ticks=n.attack_ticks.sum(),n_urgent=n.urgent_items.sum(),n_review_ticks=n.review_ticks.sum(),
                n_reviews=n.review_items.sum(),n_escalations=n.escalations.sum(),all_reviews=r.review_items.sum(),
                all_review_ticks=r.review_ticks.sum(),review_rate=r.review_ticks.sum()/r.seconds.sum(),
                call_rate=r.m_calls.sum()/r.seconds.sum(),a_review_only=(a["first"].isna()&a.first_review.notna()).sum(),
                a_any=a.first_either.notna().sum(),a_any_rate=a.first_either.notna().mean(),a_any_median=a.first_either.median(),a_any_p95=a.first_either.quantile(.95),
                typed=len(known),typed_correct=known.truth.eq(known.first_type).sum(),unknown=len(hits)-len(known),
                first_type_median=known.type_tick.median(),conflict_calls=r.conflict_calls.sum(),incomplete=r.incomplete.sum())
    for field in ("n_attack_ticks","n_urgent","n_review_ticks","n_reviews"):
        values[field+"_per1000"]=1000*values[field]/n.seconds.sum()
    for t in (1,2,5,10):
        values[f"within{t}"]=a["first"].le(t).sum()
        values[f"rate{t}"]=a["first"].le(t).mean()
    return values


def run():
    OUT.mkdir(exist_ok=True)
    tables=[]; choices=[]; validations=[]; calibration=[]
    for fold in range(1,6):
        raw=pd.read_csv(OUT/f"fold-{fold:02}"/"scores.csv.gz")
        val=raw[raw.partition.eq("validation")]
        for label,prob,target in [("B1",val.b,val.label2.ne("benign")),("M2",val.p_benign,val.label2.eq("benign")),("M2_normal_only",val.p_benign[val.label2.eq("benign")],val.label2.eq("benign"))]:
            temp=pd.DataFrame(dict(score=prob,actual=target.reindex(prob.index))).dropna()
            temp["bin"]=pd.cut(temp.score,[-.001,.1,.15,.2,.3,.38,.45,.5,.6,.65,.8,1])
            for bucket,group in temp.groupby("bin",observed=True):
                calibration.append((fold,label,str(bucket),len(group),group.score.mean(),group.actual.mean()))
        base=metrics(records(replay(val,None)))
        candidates=[]
        for i,(lo,hi) in enumerate(GRID):
            m=metrics(records(replay(val,(lo,hi))))
            allow=m["within10"]>=base["within10"] and m["missed"]<=base["missed"]
            validations.append(dict(fold=fold,low=lo,high=hi,eligible=allow,baseline_within10=base["within10"],baseline_missed=base["missed"],**m))
            if allow: candidates.append((m["fp"],m["n_reviews"],i))
        chosen=GRID[min(candidates)[2]] if candidates else None
        choices.append((fold,*(chosen or (None,None))))
        test=raw[raw.partition.eq("test")]
        for policy,limits in [("baseline",None),("fixed",(.15,.38)),("selected",chosen)]:
            d=replay(test,limits)
            r=records(d).assign(fold=fold,policy=policy)
            tables.append(r)
            cols=["stream_id","tick","label2","b","pending","call","m_label","direct","reattack","review","display","episode","urgent_item","review_item","escalation","conflict","known_type","type_from_primary","type_request_incomplete","candidate","best","gap","p_benign"]
            logs=d[cols].copy()
            logs.loc[~logs.call,["candidate","best","gap","p_benign","m_label"]]=np.nan
            if policy=="baseline":
                logs.to_csv(OUT/f"clock_{fold}_baseline.csv.gz",index=False)
        print("Verified fold",fold,"selected",chosen,flush=True)
    data=pd.concat(tables,ignore_index=True)
    data.to_csv(OUT/"records.csv.gz",index=False)
    totals=pd.DataFrame([dict(policy=k,**metrics(g)) for k,g in data.groupby("policy")])
    totals.to_csv(OUT/"comparison.csv",index=False)
    by=pd.DataFrame([dict(fold=f,policy=p,**metrics(g)) for (f,p),g in data.groupby(["fold","policy"])])
    by.to_csv(OUT/"by_fold.csv",index=False)
    by.drop(columns="fold").groupby("policy").agg(["mean","std"]).to_csv(OUT/"mean_sd.csv")
    pd.DataFrame(choices,columns=["fold","low","high"]).to_csv(OUT/"choices.csv",index=False)
    pd.DataFrame(validations).to_csv(OUT/"validation.csv",index=False)
    pd.DataFrame(calibration,columns=["fold","score","interval","count","mean_score","empirical_rate"]).to_csv(OUT/"score_distribution.csv",index=False)
    print(totals.T.to_string(index=True))
if __name__=="__main__":
    run()
