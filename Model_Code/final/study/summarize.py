"""Offline, paired task summary. No external dependencies."""
import json, sys, statistics as stats
from pathlib import Path
ORDERS=[['AX','BY'],['BY','AX'],['BX','AY'],['AY','BX']]

def parse(data):
    pid=data['pid']
    if data['version']!=1 or type(pid)!=int or not 1<=pid<=999:raise ValueError("bad schema or ID")
    rows=data['results']
    if [r['task'] for r in rows]!=ORDERS[(pid-1)%4]:raise ValueError("order mismatch")
    pair={}
    for r in rows:
        for field,lo,hi in [('count',3,10),('top',0,5),('critical',0,5),('load',1,5),('first_ms',1,10**10),('task_ms',r['first_ms'],10**10)]:
            if type(r[field])!=int or not lo<=r[field]<=hi: raise ValueError(field)
        if type(r['interrupted'])!=bool:raise ValueError('interrupted')
        mode,case=r['task']
        pair[mode]={'top':int(r['top']==(4 if case=='X' else 2)),'count':int(r['count']==6),
                    'critical':int(r['critical']==3),'first_s':r['first_ms']/1000,
                    'task_s':r['task_ms']/1000,'load':r['load']}
    return pid,None if any(r['interrupted'] for r in rows) else pair

def summarize(folder):
    files=sorted(Path(folder).glob('*.json'))
    if not files:raise SystemExit('No responses. Do not report participant results.')
    people={}
    for p in files:
        try:
            pid,pair=parse(json.loads(p.read_text(encoding='utf-8-sig')))
            if pid in people:raise ValueError("duplicate participant")
        except Exception as exc: raise SystemExit(f'{p.name}: {exc}') from exc
        people[pid]=pair
    pairs=[p for p in people.values() if p]
    print('Complete pairs:',len(pairs),'Excluded (tab hidden):',len(files)-len(pairs))
    if not pairs:raise SystemExit('No uninterrupted pairs.')
    print('Order counts:',[sum((p-1)%4==i and bool(x) for p,x in people.items()) for i in range(4)])
    for field in ('top','count','critical','first_s','task_s','load'):
        subset=[p for p in pairs if field!='first_s' or (p['A']['top'] and p['B']['top'])]
        if not subset:
            print(field,'No pairs with both first choices correct');continue
        a,b=([p[m][field] for p in subset] for m in 'AB')
        if field in ('top','count','critical'):
            print(f'{field} correct: A {sum(a)}/{len(a)}, B {sum(b)}/{len(b)}')
        else:
            print(f'{field} (n={len(a)}) median: A {stats.median(a):.2f}, B {stats.median(b):.2f}, median paired B - A {stats.median(y-x for x,y in zip(a,b)):.2f}')
if __name__=='__main__':summarize(sys.argv[1] if len(sys.argv)>1 else Path(__file__).parent/'responses')
