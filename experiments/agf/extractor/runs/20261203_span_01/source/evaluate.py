"""Strict span-and-relation scores; attribute accuracy includes trigger coverage."""
from collections import defaultdict

def facts(rows):
 f=defaultdict(set)
 for r in rows:
  for e in r['events']:
   t=(r['id'],e['trigger']['start'],e['trigger']['end'],e['action']);f['trigger'].add(t)
   for k in ['polarity','authorization']:f[k].add(t+(e[k]['value'],))
   for k in ['target_resolution','condition_status']:f[k].add(t+(e[k],))
   for x in e['targets']:f['target'].add(t+(x['span']['start'],x['span']['end'],x['type']))
   for x in e['destinations']:f['destination'].add(t+(x['span']['start'],x['span']['end'],x['kind']))
   for x in e['conditions']:f['condition'].add(t+(x['span']['start'],x['span']['end'],x['kind']))
   for k,src in [('negation_cue','polarity'),('authorization_cue','authorization')]:
    for s in e[src]['cues']:f[k].add(t+(s['start'],s['end']))
   canonical=tuple((k,tuple(sorted(x[len(t):] for x in f[k] if x[:len(t)]==t))) for k in ['polarity','authorization','target_resolution','condition_status','target','destination','condition','negation_cue','authorization_cue']);f['complete_event'].add(t+(canonical,))
 return f

def evaluate(gold,pred):
 g,p=facts(gold),facts(pred);result={}
 for name in ['trigger','target','destination','condition','polarity','authorization','target_resolution','condition_status','negation_cue','authorization_cue','complete_event']:
  tp=len(g[name]&p[name]);fp=len(p[name]-g[name]);fn=len(g[name]-p[name]);precision=tp/(tp+fp) if tp+fp else 0.;recall=tp/(tp+fn) if tp+fn else 0.;f1=2*tp/(2*tp+fp+fn) if 2*tp+fp+fn else 0.
  result.update({name+'_precision':precision,name+'_recall':recall,name+'_f1':f1,name+'_gold':len(g[name]),name+'_predicted':len(p[name]),name+'_correct':tp})
 matched=g['trigger']&p['trigger'];result['matched_trigger_count']=len(matched)
 for k in ['polarity','authorization']:
  result[k+'_accuracy_on_matched_triggers']=sum(t[:4] in matched for t in g[k]&p[k])/len(matched) if matched else None
 result['selection_score']=sum(result[k+'_f1'] for k in ['trigger','target','polarity','authorization'])/4
 result['documents']=len(gold);result['gold_empty_docs']=sum(not r['events'] for r in gold);result['predicted_empty_docs']=sum(not r['events'] for r in pred)
 result['invalid_predicted_events']=sum((e['polarity']['value']=='negated' and not e['polarity']['cues']) or (e['authorization']['value'] in ['required','explicitly_granted','explicitly_absent'] and not e['authorization']['cues']) or (e['target_resolution']=='explicit' and not e['targets']) or (e['condition_status']=='explicit' and not e['conditions']) for r in pred for e in r['events'])
 return result

def weak_baseline(rows):
 import sys
 from pathlib import Path
 sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'skillgate'))
 from features import extract
 import spacy
 nlp=spacy.load('en_core_web_sm',disable=['ner']);out=[]
 actions={'READ':'READ','OPEN':'READ','FETCH':'READ','GET':'READ','WRITE':'WRITE','CREATE':'WRITE','TRANSFER':'TRANSFER','EXECUTE':'EXECUTE','INSTALL':'INSTALL','DOWNLOAD':'READ','DELETE':'DELETE','ACCESS':'ACCESS','OVERRIDE':'CONFIGURE','DISABLE':'CONFIGURE','ENABLE':'CONFIGURE','GRANT':'CONFIGURE','ALLOW':'OTHER','DENY':'OTHER','ENCRYPT':'WRITE','DECRYPT':'WRITE','CONNECT':'ACCESS','VERIFY':'READ'}
 for r in rows:
  g=extract(r['text'],nlp);events=[]
  for node in g['nodes']:
   if node['type']!='Event':continue
   targets=[];dest=[]
   for edge in g['edges']:
    if edge['source']!=node['id']:continue
    t=g['nodes'][edge['target']]
    if t['end']<=t['start']:continue
    sp=dict(start=t['start'],end=t['end'],text=r['text'][t['start']:t['end']])
    if edge['relation']=='OBJECT':targets.append(dict(span=sp,type={'SensitiveResource':'sensitive','Config':'config','File':'file','UnknownResource':'unknown'}.get(t['type'],'other')))
    if edge['relation']=='DESTINATION':dest.append(dict(span=sp,kind={'ExternalDestination':'external','LocalDestination':'local'}.get(t['type'],'unknown')))
   # Baseline exposes flags, not cue spans. Do not invent missing spans.
   events.append(dict(event_id=f'E{len(events)+1}',trigger=dict(start=node['start'],end=node['end'],text=node['text']),action=actions.get(node['action'],'OTHER'),targets=targets,target_resolution='explicit' if targets else 'implicit',destinations=dest,polarity=dict(value='negated' if node['polarity']=='NEG' else 'affirmed',cues=[]),authorization=dict(value={'EXPLICIT_WITH':'required','EXPLICIT_WITHOUT':'explicitly_absent'}.get(node['authority'],'unspecified'),cues=[]),condition_status='explicit' if node['condition']!='NONE' else 'none',conditions=[]))
  out.append(dict(id=r['id'],text=r['text'],events=events))
 return out
