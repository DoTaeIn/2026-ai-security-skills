"""Additional paired evaluation. Uses only trusted local project CV artifacts.
Usage: python compare.py <combined_dataset.csv>. No production models are saved.
"""
from pathlib import Path
import sys, json, argparse, time
import joblib, numpy as np, pandas as pd
from sklearn.ensemble import ExtraTreesClassifier
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[1]/'system'/'src'))
from preprocess import meta_columns, LABEL_COLS, make_features, is_zero_row
from scenario_data import clean
from mass_eval import CV, KS, score_attacks, benign_load, POLICY
from factory_scenario import make_schedule, load_pool

def train(path, oof):
    hdr=pd.read_csv(path,nrows=0).columns
    feats=[c for c in hdr if c not in meta_columns(hdr) + LABEL_COLS + ['timestamp']]
    assert len(feats)==71,len(feats)
    cols=feats+['device_name','label_full','timestamp_start','timestamp_end']
    base=joblib.load(CV/'meta.pkl')['t0']
    parts=[]
    for d in pd.read_csv(path,usecols=cols,chunksize=24000,dtype={c:'float32' for c in feats}):
        ts,te=[pd.to_datetime(d[c],utc=True,format='ISO8601') for c in ['timestamp_start','timestamp_end']]
        m=(te-ts).dt.total_seconds().round(3).eq(1)
        if not m.any():continue
        r=d.loc[m].copy()
        ns=ts[m].to_numpy(dtype='datetime64[ns]').astype('int64')
        r['sec']=np.rint((ns-r.label_full.map(base))/1e9).astype(int)
        parts.append(r.drop(columns=['timestamp_start','timestamp_end']))
    d=pd.concat(parts,ignore_index=True)
    r=oof.reset_index(drop=True).merge(d,on=['label_full','device_name','sec'],how='left',validate='1:1',sort=False)
    assert len(r)==len(oof) and r[feats].notna().any(axis=1).all()
    assert np.array_equal(is_zero_row(r[feats]),r.zero)
    out=np.full(len(r),np.nan)
    for f in range(5):
        fit=clean(r[~r.fold.isin([f,(f+1)%5])],feats)
        mask=(r.fold==f)&~r.zero
        model=ExtraTreesClassifier(n_estimators=120,min_samples_leaf=3,max_features='sqrt',
                                   class_weight='balanced',random_state=42,n_jobs=4)
        X=make_features(fit,feats).fillna(0)
        assert X.shape[1]==84
        model.fit(X,fit.label1.ne('benign'))
        out[mask]=model.predict_proba(make_features(r[mask],feats).fillna(0))[:,1]
        print('trained',f,len(fit),mask.sum(),flush=True)
    return out

def paired(events,baseline,hit):
    x=events[['type','source']].assign(delta=hit-baseline)
    g=x.groupby(['type','source']).delta.agg(['sum','size']).reset_index()
    rng=np.random.RandomState(57)
    num,den=np.zeros(3000),np.zeros(3000)
    for _,v in g.groupby('type'):
        i=rng.randint(len(v),size=(len(num),len(v)))
        num+=v['sum'].values[i].sum(1)
        den+=v['size'].values[i].sum(1)
    return np.percentile(100*num/den,[2.5,97.5])

def main():
    arg=argparse.ArgumentParser()
    arg.add_argument('csv',type=Path)
    arg.add_argument('--n',type=int,default=40)
    args=arg.parse_args()
    data={}
    for k in KS:
        o=joblib.load(CV/f'{k}s.pkl')
        data[k]=o['df'].copy()
        classes=o['classes']
    pc=['p_'+c for c in classes]
    ben=classes.index('benign')
    P=json.loads(POLICY.read_text())['approx_10']
    pool=load_pool(data[1])
    ev=pd.concat([make_schedule(np.random.RandomState(27000+s),*pool).assign(scenario=s)
                  for s in range(args.n)],ignore_index=True)
    print('schedules',len(ev),ev.source.nunique(),flush=True)
    p=data[1].p_attack.to_numpy(copy=True)
    extra=train(args.csv,data[1])
    # Two predetermined combinations change the first gate only. The unseen
    # second's true label, device identity and timestamp are never features.
    variants={'original':p,'blend':.75*p+.25*extra,
              'rescue':np.where((extra>=.98)&(p>=.15)&(p<.95),.951,p)}
    # Confirm strong multi evidence for reconnaissance even if the binary gate
    # is below 'low'. Escalate to multi review, never force an audible alert.
    variants['recon_review']=np.where((data[1].p_recon>=.995)&(p<.15),.16,p)
    variants['wider_review']=np.where((p>=.05)&(p<.95)&(data[1].p_benign<.03)&
        (data[1][[c for c in pc if c!='p_benign']].max(axis=1)>=.97),.951,p)
    rows=[]
    for mode in ('strict','approx'):
        for name,pr in variants.items():
            data[1]['p_attack']=pr
            scores=score_attacks(data,pc,ben,ev,mode=='approx',P)
            b=benign_load(data,pc,ben,mode=='approx',P)
            assert np.array_equal(ev.id,scores.id) and np.array_equal(ev.source,scores.source)
            if name=='original':base=scores.hit.to_numpy(copy=True)
            h=scores.hit==1
            lo,hi=paired(ev,base,scores.hit.to_numpy())
            row=dict(mode=mode,model=name,scenarios=args.n,n=len(ev),sources=ev.source.nunique(),
                     hits=int(h.sum()),detect_pct=100*h.mean(),delta_pp=100*(scores.hit-base).mean(),
                     lo_pp=lo,hi_pp=hi,recon_pct=100*h[scores.type=='recon'].mean(),
                     plug_pct=100*h[scores.device.str.startswith('plug')].mean(),
                     type_pct=100*(scores.pred[h]==scores.type[h]).mean(),ring_eligible_pct=100*scores.ring.mean(),
                     false_alerts=b['alarm'],false_sounds=b['ring'],caution=b['caution'])
            print(row,flush=True)
            rows.append(row)
    pd.DataFrame(rows).to_csv(HERE/'challenge.csv',float_format='%.5f',index=False)
if __name__=='__main__':main()
