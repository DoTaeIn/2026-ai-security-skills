"""Check both timing modes against the production grouping function."""
import csv, sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]/'system'
sys.path.insert(0,str(ROOT/'src'))
from alerting import group_sounds, device_importance, CRITICAL
D=ROOT/'artifacts'/'scenario'/'factory'

def read(name):
    with (D/name).open(encoding='utf-8-sig',newline='') as f:
        return list(csv.DictReader(f))

def check(mode):
    zones={r['device']:r['zone'] for r in read('devices.csv')}
    a=[r for r in read(f'staged_{mode}_alerts.csv') if r['ring_at']]
    events=[dict(device=r['device'],zone=zones[r['device']],type=r['ring_type'],time=int(float(r['ring_at']))) for r in a]
    out=[]
    for gap,threshold in [(0,None),(600,None),(600,CRITICAL),(1200,CRITICAL)]:
        groups,on=group_sounds(events,gap,threshold)
        seen={}; last={}; quiet=critical=wrong=over=0
        for i in sorted(range(len(events)),key=lambda i:(events[i]['time'],-device_importance(events[i]['device']))):
            r=events[i]; key=(r['zone'],r['type']); t=r['time']; device=r['device']
            if t-last.get(key,-99999)>=gap:seen[key]=set()
            if on[i]:last[key]=t
            else:
                if device not in seen[key]:
                    quiet+=1
                    critical+=int(device_importance(device)>=CRITICAL)
                over+=int(t-last[key]>=600)
                wrong+=int(r['type']!=a[i]['truth'])
            seen[key].add(device)
        assert len(groups)==sum(on)
        if gap==600 and threshold==CRITICAL:
            assert all(str(v)==row['sounded'] for row,v in zip(a,on))
            assert [(r['time'],r['device'],on[i]) for i,r in sorted(enumerate(events),key=lambda kv:kv[1]['time'])
                    if r['zone']=='탱크 저장' and 374<=r['time']<=406]==[(374,'gas-sensor',True),(384,'soil-sensor',False),(406,'water-sensor',True)]
        out.append([mode,gap,threshold or '-',len(groups),quiet,critical,wrong,over])
    return out
if __name__=='__main__':
    rows=check('strict')+check('approx')
    with Path(__file__).with_name('policy_check.csv').open('w',newline='') as f:
        w=csv.writer(f);w.writerow('mode gap_s critical_cut sounds silent_new_devices silent_new_critical silent_wrong_type silent_after_600s'.split());w.writerows(rows)
    for r in rows: print(*r)
