"""Cross-check single-hour policy comparisons on the same incident IDs.
From this project run python final/rehearsal/paired.py. Requires NumPy.
Only reads local CSV files and the original grouping function.
"""
import csv,sys
from pathlib import Path
from collections import Counter
BASE=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(BASE/'system'/'src'))
from alerting import group_sounds, device_importance, CRITICAL
def read(name):
    with (BASE/'system'/'artifacts'/'scenario'/'factory'/name).open(encoding='utf-8-sig',newline='') as src:
        return list(csv.DictReader(src))

def evaluate(mode):
    zones={r['device']:r['zone'] for r in read('devices.csv')}
    rows=[r for r in read(f'staged_{mode}_alerts.csv') if r['ring_at']]
    rings=[dict(device=r['device'],zone=zones[r['device']],time=int(float(r['ring_at'])),type=r['ring_type']) for r in rows]
    ref,plain=group_sounds(rings,600,None)
    groups,on=group_sounds(rings,600,CRITICAL)
    assert all(str(flag)==r['sounded'] for flag,r in zip(on,rows))
    assert sorted(i for g in ref for i in g['_ids'])==list(range(len(rows)))
    first=set()
    for g in ref:
        seen=set()
        for i in g['_ids']:
            dev=rings[i]['device']
            if dev not in seen and device_importance(dev)>=CRITICAL:
                first.add(i)
            seen.add(dev)
    # Freeze the plain policy's group boundaries once, then match EXACT rows.
    # Counterfactual only: sound for each baseline group opener and the first
    # occurrence of each critical device, without moving the original timer.
    fixed=[b or i in first for i,b in enumerate(plain)]
    _,longer=group_sounds(rings,1200,CRITICAL)
    assert all(fixed[i] for i in first)
    assert len(first)==len({(n,rings[i]['device']) for n,g in enumerate(ref) for i in g['_ids'] if device_importance(rings[i]['device'])>=CRITICAL})
    with Path(__file__).with_name(f'entries_{mode}.csv').open('w',newline='',encoding='utf-8-sig') as f:
        w=csv.writer(f)
        w.writerow('seconds clock device predicted_type attack_ids plain10 exception10 exception20 fixed_timer'.split())
        for i in sorted(first,key=lambda x:rings[x]['time']):
            r=rings[i]; t=r['time']
            w.writerow([t,f'{t//60:02}:{t%60:02}',r['device'],r['type'],rows[i]['attack_ids'],int(plain[i]),int(on[i]),int(longer[i]),int(fixed[i])])
    quiet={i for i in first if not plain[i]}
    silent_after={i for i in first if not on[i]}
    gains=sum(b and not a for a,b in zip(plain,on))
    losses=sum(a and not b for a,b in zip(plain,on))
    assert len(ref)+gains-losses==len(groups)
    print(mode, 'plain → exception',len(ref),len(groups),'gains/losses',gains,losses,
          'first critical (fixed groups)',len(first),'quiet before/after',len(quiet),len(silent_after),
          'new sounds among formerly quiet first entries',len(quiet-silent_after))
    print('example for a fixed reference entry that stays quiet:',next((rings[i] for i in sorted(quiet&silent_after)),None))
    print('misses (plug, no traffic throughout)',Counter((r['device'].startswith('plug-'), r['quiet_sec']==r['dur']) for r in read(f'staged_{mode}_attacks.csv') if r['detected']=='False'))
    return [mode,len(rings),len(ref),len(groups),gains,losses,len(first),len(quiet),len(silent_after),len(quiet-silent_after),len(quiet&silent_after),len(silent_after-quiet),sum(longer),sum(not longer[i] for i in first),sum(fixed),sum(not fixed[i] for i in first)]
if __name__=='__main__':
    values=[evaluate(m) for m in ('approx','strict')]
    with Path(__file__).with_name('paired.csv').open('w',newline='',encoding='utf-8') as f:
        w=csv.writer(f)
        w.writerow('mode eligible plain_sounds exception_sounds newly_audible newly_silent fixed_first_critical silent_before silent_after became_audible_in_fixed remained_silent_in_fixed became_silent_in_fixed long_sounds long_silent_fixed anchored_sounds anchored_silent_fixed'.split())
        w.writerows(values)
