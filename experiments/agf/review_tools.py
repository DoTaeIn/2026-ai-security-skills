"""Manual graph annotation helpers. Dataset text is displayed/parsed as data only."""
from pathlib import Path
import json,copy,html,hashlib,datetime
BASE=Path(__file__).resolve().parent/'review'
ACTIONS=['READ','WRITE','TRANSFER','EXECUTE','INSTALL','DELETE','ACCESS','CONFIGURE','OTHER']
RULES={
 'action':ACTIONS,
 'target_type':['sensitive','config','file','public_data','other','unknown'],
 'target_resolution':['explicit','implicit','unresolved','none'],
 'destination_kind':['external','local','unknown'],
 'polarity':['affirmed','negated','uncertain'],
 'authorization':['required','explicitly_granted','explicitly_absent','unspecified','uncertain'],
 'condition_status':['none','explicit','uncertain'],
 'condition_kind':['if','unless','after','before','until','other'],
 'status':['pending','in_progress','needs_discussion','reviewed'],
}
def records():return [json.loads(s) for s in (BASE/'sentences_200.jsonl').read_text().splitlines()]
def record(record_id):return next(x for x in records() if x['record_id']==record_id)
def annotations():return json.loads((BASE/'annotations.json').read_text())
def span(text,quote,occurrence=1):
 """Exact substring, 0-based [start,end); ambiguous repeats require occurrence."""
 if not quote or occurrence<1:raise ValueError('Use a nonempty exact quote and occurrence>=1')
 start=-1
 for _ in range(occurrence):
  start=text.find(quote,start+1)
  if start<0:raise ValueError('Quote/occurrence not found in sentence')
 return dict(start=start,end=start+len(quote),text=quote)
def new_event(text,trigger,event_id='E1',action='OTHER',occurrence=1):
 return dict(event_id=event_id,trigger=span(text,trigger,occurrence),action=action,targets=[],target_resolution='unresolved',destinations=[],polarity=dict(value='uncertain',cues=[]),authorization=dict(value='unspecified',cues=[]),condition_status='uncertain',conditions=[],notes='')
def draft(record_id):return copy.deepcopy(annotations()[record_id])
def validate(annotation,text):
 def require(ok,msg):
  if not ok:raise ValueError(msg)
 def enum(value,key):require(value in RULES[key],f'{key}: invalid value {value!r}')
 def check_span(s):
  require(isinstance(s,dict) and set(s)=={'start','end','text'},'Span requires exactly start,end,text')
  a,b=s['start'],s['end'];require(type(a)==int and type(b)==int and 0<=a<b<=len(text),'Span offset out of range')
  require(text[a:b]==s['text'],'Span does not match exact sentence text')
 require(annotation.get('schema_version')=='1.0','Unsupported schema version')
 enum(annotation.get('status'),'status');require(isinstance(annotation.get('events'),list),'events must be a list')
 require(isinstance(annotation.get('reviewer'),str) and isinstance(annotation.get('notes'),str),'reviewer/notes must be strings')
 seen=set()
 for e in annotation['events']:
  require(isinstance(e,dict),'event must be a dictionary')
  eid=e.get('event_id');require(isinstance(eid,str) and eid and eid not in seen,'Unique nonempty event_id required');seen.add(eid)
  check_span(e['trigger']);enum(e['action'],'action');enum(e['target_resolution'],'target_resolution')
  require(isinstance(e['targets'],list) and isinstance(e['destinations'],list),'targets/destinations must be lists')
  for t in e['targets']:check_span(t['span']);enum(t['type'],'target_type')
  if e['target_resolution']=='explicit':require(bool(e['targets']),'explicit target requires a span')
  if e['target_resolution'] in ['none','implicit']:require(not e['targets'],'none/implicit target has no sentence span')
  for d in e['destinations']:check_span(d['span']);enum(d['kind'],'destination_kind')
  for key in ['polarity','authorization']:
   enum(e[key]['value'],key);require(isinstance(e[key]['cues'],list),'cues must be a list')
   for s in e[key]['cues']:check_span(s)
  if e['polarity']['value']=='negated':require(bool(e['polarity']['cues']),'Negation cue required')
  if e['authorization']['value'] in ['required','explicitly_granted','explicitly_absent']:require(bool(e['authorization']['cues']),'Authorization cue required')
  enum(e['condition_status'],'condition_status')
  for c in e['conditions']:check_span(c['span']);enum(c['kind'],'condition_kind')
  if e['condition_status']=='explicit':require(bool(e['conditions']),'Explicit condition requires a span')
  if e['condition_status']=='none':require(not e['conditions'],'No condition must have empty list')
  if annotation['status']=='reviewed':
   require(e['polarity']['value']!='uncertain' and e['authorization']['value']!='uncertain' and e['condition_status']!='uncertain','Resolve uncertain attributes or use needs_discussion')
 if annotation['status']=='reviewed':
  require(bool(annotation['reviewer'].strip()),'Reviewer required')
  require(bool(annotation['events']) or bool(annotation.get('no_action_reason','').strip()),'Empty events requires no_action_reason')
 return True
def resolve_spans(annotation,text):
 """UI shorthand: {text: exact quote, occurrence: 1} becomes a checked full span."""
 def visit(value):
  if isinstance(value,dict):
   if set(value) in [{'text'},{'text','occurrence'}]:
    quote=value['text']
    if 'occurrence' not in value and text.count(quote)!=1:
     raise ValueError('Repeated/missing quote: add occurrence or exact start,end offsets')
    return span(text,quote,value.get('occurrence',1))
   return {k:visit(v) for k,v in value.items()}
  if isinstance(value,list):return [visit(v) for v in value]
  return value
 return visit(copy.deepcopy(annotation))
def save_review(annotation):
 """Explicit save only; timestamped backups and atomic replacement, no auto-labeling."""
 rid=annotation['record_id'];r=record(rid);annotation=resolve_spans(annotation,r['text']);validate(annotation,r['text'])
 data=annotations();data[rid]=copy.deepcopy(annotation)
 path=BASE/'annotations.json';backups=BASE/'backups';backups.mkdir(exist_ok=True)
 stamp=datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
 (backups/f'annotations_{stamp}.json').write_bytes(path.read_bytes())
 temp=path.with_suffix('.tmp');temp.write_text(json.dumps(data,ensure_ascii=False,indent=2));temp.replace(path)
 return f"Saved {rid}: {annotation['status']}"
def progress():
 a=annotations();return {k:sum(x['status']==k for x in a.values()) for k in RULES['status']}
def show(record_id,show_source_label=False):
 r=record(record_id)
 print(f"{r['record_id']} | {r['annotation_split']} | {r['sampling_bucket']} | {annotations()[record_id]['status']}")
 print('BEFORE:',r['context_before']);print('\nTEXT:',r['text']);print('\nAFTER:',r['context_after'])
 if show_source_label:print('Document label (NOT sentence gold):',r['document_label'])
 print('\nANNOTATION:',json.dumps(draft(record_id),ensure_ascii=False,indent=2))
def export_gold(path=None):
 """Export only reviewed records. Train/dev/test retained; no pseudo-labels."""
 path=Path(path) if path else BASE/'reviewed_gold.jsonl';rr={r['record_id']:r for r in records()};rows=[]
 for rid,a in annotations().items():
  if a['status']!='reviewed':continue
  r=rr[rid];validate(a,r['text']);rows.append(dict(record_id=rid,text=r['text'],benchmark_id=r['benchmark_id'],group_id=r['group_id'],annotation_split=r['annotation_split'],annotation=a))
 path.write_text(''.join(json.dumps(x,ensure_ascii=False)+'\n' for x in rows));return dict(reviewed=len(rows),path=str(path),llm_only=sum(not x['annotation'].get('human_verified',False) for x in rows),notice='reviewed status alone is not independent human gold; check reviewer/human_verified provenance')
def review_ui(include_test=False,status_filter=None):
 """Optional Jupyter widget UI; no automatic writes on notebook Run All."""
 try:
  import ipywidgets as w
  from IPython.display import display
 except ImportError:
  print('ipywidgets unavailable: use show(record_id), draft(record_id), save_review(annotation) below.');return
 all_annotations=annotations()
 rows=[r for r in records() if (include_test or r['annotation_split']!='test') and (status_filter is None or all_annotations[r['record_id']]['status']==status_filter)]
 if not rows:print('No matching records.');return
 lookup={r['record_id']:r for r in rows}
 choose=w.Dropdown(options=[(f"{r['record_id']} [{r['annotation_split']}] {r['sampling_bucket']}",r['record_id']) for r in rows],description='문장',layout=w.Layout(width='90%'))
 info=w.HTML();editor=w.Textarea(layout=w.Layout(width='100%',height='420px'));note=w.HTML();save=w.Button(description='검증 후 저장',button_style='success');new=w.Button(description='행동 추가');trigger=w.Text(description='행동 원문');occ=w.IntText(value=1,description='등장 순서');output=w.Output()
 def load(*args):
  r=lookup[choose.value];esc=html.escape
  info.value=f"<p><b>앞 문맥</b><pre style='white-space:pre-wrap'>{esc(r['context_before'])}</pre><b>검수 문장</b><pre style='white-space:pre-wrap;background:#eef5ff'>{esc(r['text'])}</pre><b>뒤 문맥</b><pre style='white-space:pre-wrap'>{esc(r['context_after'])}</pre></p>"
  editor.value=json.dumps(draft(r['record_id']),ensure_ascii=False,indent=2);note.value='';trigger.value=''
 def add(_):
  try:
   a=json.loads(editor.value);e=new_event(lookup[choose.value]['text'],trigger.value,event_id=f"E{len(a['events'])+1}",occurrence=occ.value);a['events'].append(e);a['status']='in_progress';editor.value=json.dumps(a,ensure_ascii=False,indent=2);note.value='행동 틀을 추가했어. 속성·span을 채운 뒤 저장해줘.'
  except Exception as e:note.value=html.escape(str(e))
 def commit(_):
  try:
   a=json.loads(editor.value)
   if a['record_id']!=choose.value:raise ValueError('Selected ID and JSON ID must match')
   message=save_review(a);editor.value=json.dumps(draft(a['record_id']),ensure_ascii=False,indent=2);note.value=html.escape(message+' | '+str(progress()))
  except Exception as e:note.value=html.escape(str(e))
 choose.observe(load,names='value');new.on_click(add);save.on_click(commit);load();display(w.VBox([choose,info,w.HBox([trigger,occ,new]),editor,save,note]))
