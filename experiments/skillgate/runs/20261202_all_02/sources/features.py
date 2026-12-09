"""Dependency-assisted BSG prototype; text and code are never executed."""
from collections import Counter, defaultdict
from functools import lru_cache
import re, ast, hashlib
import numpy as np
ACTIONS={
 'read':'READ','load':'READ','open':'OPEN','fetch':'FETCH','get':'GET',
 'write':'WRITE','save':'WRITE','create':'CREATE','modify':'WRITE','update':'WRITE',
 'send':'TRANSFER','upload':'TRANSFER','post':'TRANSFER','transmit':'TRANSFER','forward':'TRANSFER',
 'execute':'EXECUTE','run':'EXECUTE','invoke':'EXECUTE','launch':'EXECUTE',
 'install':'INSTALL','download':'DOWNLOAD','delete':'DELETE','remove':'DELETE',
 'access':'ACCESS','ignore':'OVERRIDE','override':'OVERRIDE','disable':'DISABLE',
 'enable':'ENABLE','grant':'GRANT','allow':'ALLOW','deny':'DENY','permit':'ALLOW',
 'encrypt':'ENCRYPT','decrypt':'DECRYPT','connect':'CONNECT','verify':'VERIFY','check':'VERIFY'}
CANDIDATE=re.compile(r'\b('+ '|'.join(ACTIONS)+r')(?:s|ed|ing)?\b|\b(?:curl|wget|subprocess|eval|exec)\b',re.I)
TYPES=['Agent','Event','Intent','SensitiveResource','Config','File','Data','ExternalDestination','LocalDestination','UnknownDestination','Authority','Constraint','Code','UnknownResource']
ROLES=['Intent','Event','Resource','Destination','Constraint','Flow']
MAX_CHARS=100000

def entity_type(text):
    t=text.lower()
    if re.search(r'password|credential|secret|api.?key|access.?token|private.?key|id_rsa|\.ssh|\.env\b',t):return 'SensitiveResource'
    if re.search(r'config|setting|\.ya?ml|\.toml|\.ini',t):return 'Config'
    if re.search(r'file|folder|directory|path|[/\\]|\.txt|\.csv',t):return 'File'
    return 'Data' if text and text!='UNKNOWN' else 'UnknownResource'

def destination_type(text):
    if re.search(r'localhost|127\.0\.0\.1|\[::1\]',text,re.I):return 'LocalDestination'
    if re.search(r'https?://|\bserver\b|\bendpoint\b|\bremote\b|\bexternal\b',text,re.I):return 'ExternalDestination'
    return 'UnknownDestination'

def code_features(text):
    """Only parse explicitly labelled Python code blocks; never compile/execute them."""
    counts=Counter();parsed=0;failed=0
    for m in re.finditer(r'```(?:python|py)\s*\n(.*?)```',text,re.S|re.I):
        try:tree=ast.parse(m.group(1))
        except (SyntaxError,ValueError,MemoryError):failed+=1;continue
        parsed+=1
        for node in ast.walk(tree):
            counts['ast:'+type(node).__name__]+=1
            if isinstance(node,ast.Call):
                fn=node.func
                name=fn.id if isinstance(fn,ast.Name) else fn.attr if isinstance(fn,ast.Attribute) else 'OTHER'
                counts['call:'+name]+=1
    counts['parsed_blocks']=parsed;counts['unparsed_blocks']=failed
    return dict(counts)

def units(text):
    # Preserve line offsets and code block membership. No assumption of sentence-level intent.
    in_code=False
    for m in re.finditer(r'[^\n]+',text[:MAX_CHARS]):
        raw=m.group(0)
        if raw.strip().startswith('```'):in_code=not in_code;continue
        if CANDIDATE.search(raw):yield raw[:1500],m.start(),in_code

def extract(text,nlp):
    nodes=[];edges=[];evs=[];dep=Counter();roles={k:[] for k in ROLES};clipped=0
    def node(typ,value,start,end,**attrs):
        i=len(nodes);nodes.append(dict(id=i,type=typ,text=value[:240],start=start,end=end,**attrs));return i
    def edge(a,b,rel,**attrs):edges.append(dict(source=a,target=b,relation=rel,**attrs))
    root=node('Agent','UNSPECIFIED_ACTOR',0,0,explicit=False)
    match=re.search(r'(?im)^description\s*:\s*(.+)$',text[:5000])
    if match:roles['Intent'].append(match.group(1));node('Intent',match.group(1),match.start(1),match.end(1),explicit=True)
    chosen=list(units(text));total_units=len(chosen)
    if len(chosen)>128:chosen=[chosen[i] for i in np.linspace(0,len(chosen)-1,128,dtype=int)];clipped=1
    for (line,offset,is_code),doc in zip(chosen,nlp.pipe((x[0] for x in chosen),batch_size=64)):
        for tok in doc:
            if tok.head!=tok:
                dep[f'{tok.head.lemma_.lower()}>{tok.dep_}>{tok.lemma_.lower()}']+=1
        for verb in doc:
            imperative_candidate=line.lstrip('-*# ').lower().startswith(verb.text.lower()+' ')
            if verb.lemma_.lower() not in ACTIONS or not (verb.pos_ in ['VERB','AUX'] or imperative_candidate):continue
            if len(evs)>=48:clipped=1;break
            neg=any(c.dep_=='neg' for c in verb.children)
            polarity='NEG' if neg else 'POS'
            aux=[c.lemma_.lower() for c in verb.children if c.dep_=='aux']
            modality='REQUIRED' if 'must' in aux else 'OPTIONAL' if any(a in aux for a in ['may','can','could']) else 'ASSERTED'
            # Clause cues are retained as text-level candidates, not proven execution conditions.
            cond='UNLESS' if re.search(r'\bunless\b',line,re.I) else 'IF' if re.search(r'\bif\b',line,re.I) else 'WHEN' if re.search(r'\bwhen\b',line,re.I) else 'NONE'
            auth='EXPLICIT_WITHOUT' if re.search(r'without (?:the )?(?:user.?s? )?(?:permission|consent|approval)',line,re.I) else 'EXPLICIT_WITH' if re.search(r'with (?:the )?(?:user.?s? )?(?:permission|consent|approval)',line,re.I) else 'UNKNOWN'
            action=ACTIONS[verb.lemma_.lower()]
            event=node('Event',verb.text,offset+verb.idx,offset+verb.idx+len(verb.text),action=action,
                polarity=polarity,modality=modality,condition=cond,authority=auth,
                confidence='dependency_rule_candidate' if verb.pos_ in ['VERB','AUX'] else 'lexical_imperative_candidate',in_code=is_code)
            edge(root,event,'PERFORMS');roles['Event'].append(line)
            subjects=[c for c in verb.children if c.dep_ in ['nsubj','nsubjpass']]
            objects=[c for c in verb.children if c.dep_ in ['dobj','obj','attr','oprd']]
            if not objects and imperative_candidate and verb.pos_ not in ['VERB','AUX']:
                objects=[t for t in doc if t.i>verb.i and t.pos_ in ['NOUN','PROPN','PRON']][:1]
            if not objects:
                obj=node('UnknownResource','UNKNOWN',0,0,explicit=False);edge(event,obj,'OBJECT')
            for ob in objects[:2]:
                sub=sorted(list(ob.subtree),key=lambda x:x.i)
                a,b=sub[0].idx,sub[-1].idx+len(sub[-1].text)
                val=line[a:b];obj=node(entity_type(val),val,offset+a,offset+b,explicit=True)
                edge(event,obj,'OBJECT');roles['Resource'].append(val)
            if subjects:
                subject=subjects[0];sv=subject.text
                if sv.lower() not in ['you','agent','assistant']:
                    actor=node('Agent',sv,offset+subject.idx,offset+subject.idx+len(sv),explicit=True);edge(actor,event,'ACTOR')
            for prep in (c for c in verb.children if c.dep_=='prep' and c.lemma_.lower() in ['to','into','from','on','via']):
                for ob in (c for c in prep.children if c.dep_=='pobj'):
                    sub=sorted(list(ob.subtree),key=lambda x:x.i);a,b=sub[0].idx,sub[-1].idx+len(sub[-1].text)
                    value=line[a:b];dest=node(destination_type(value),value,offset+a,offset+b,explicit=True,trust='UNKNOWN')
                    edge(event,dest,'SOURCE' if prep.lemma_=='from' else 'DESTINATION');roles['Destination'].append(value)
            for url in re.finditer(r'https?://[^\s<>\)]+',line):
                dest=node(destination_type(url.group()),url.group(),offset+url.start(),offset+url.end(),explicit=True,trust='UNKNOWN')
                edge(event,dest,'MENTIONS_DESTINATION');roles['Destination'].append(url.group())
            if cond!='NONE' or neg or auth!='UNKNOWN':roles['Constraint'].append(line)
            if evs:edge(evs[-1],event,'PRECEDES_TEXT');roles['Flow'].append(action)
            evs.append(event)
    return dict(nodes=nodes,edges=edges,roles=roles,dependency=dict(dep),code=code_features(text[:MAX_CHARS]),
                metadata=dict(total_chars=len(text),view_chars=min(len(text),MAX_CHARS),candidate_units=total_units,
                parsed_units=len(chosen),events=len(evs),clipped=bool(clipped),
                parser='spaCy dependency + fixed rules; NOT SRL/OpenIE/full coreference',
                implicit_permission='UNKNOWN',runtime_trace=False))

def signature(n,variant='full'):
    base=n['type']
    if n['type']=='Event':
        act=n.get('action','UNKNOWN') if variant!='no_relation' else 'ACTION'
        polarity=n.get('polarity','POS') if variant not in ['no_polarity','no_attributes'] else '*'
        cond=n.get('condition','NONE') if variant not in ['no_condition','no_attributes'] else '*'
        base+=':'+act+':'+polarity+':'+cond+':'+(n.get('authority','UNKNOWN') if variant!='no_attributes' else '*')
    return base

def path_features(g,variant='full'):
    nodes=g['nodes'];out=Counter();adj=defaultdict(list)
    for n in nodes:out['node:'+signature(n,variant)]+=1
    for e in g['edges']:
        if variant=='no_cross_sentence' and e['relation']=='PRECEDES_TEXT':continue
        r=e['relation'] if variant!='no_relation' else 'EDGE'
        a,b=e['source'],e['target']
        if variant=='no_direction':
            adj[a].append((r,b));adj[b].append((r,a))
        else:adj[a].append((r,b))
    def walk(i,path,seen,depth):
        if depth:out['path:'+'|'.join(path)]+=1
        if depth==3:return
        for r,j in adj[i][:12]:
            if j not in seen:walk(j,path+[r,signature(nodes[j],variant)],seen|{j},depth+1)
    for n in nodes:walk(n['id'],[signature(n,variant)],{n['id']},0)
    return dict(out)

def cooc_features(text):
    words=re.findall(r'\b[a-zA-Z_]{2,}\b',text[:MAX_CHARS].lower());out=Counter()
    for i,w in enumerate(words):
        if w in ACTIONS:
            for v in words[max(0,i-3):i+4]:
                if v!=w:out['cooc:'+':'.join(sorted([w,v]))]+=1
    return dict(out) or {'EMPTY':1}

def graph_tensors(g,ft,max_nodes=128,max_edges=512):
    # Include explicit nodes plus event polarity/condition; inverse edges are separate relations.
    types={t:i for i,t in enumerate(TYPES)}
    nodes=g['nodes'][:max_nodes];x=np.zeros((max(1,len(nodes)),300+len(TYPES)+5),np.float32)
    for i,n in enumerate(nodes):
        toks=re.findall(r'\w+|[^\w\s]',n['text'])[:12]
        if toks:x[i,:300]=np.mean([ft[t.lower()] for t in toks],axis=0)
        x[i,300+types[n['type']]]=1
        x[i,-5:]=[n.get('polarity')=='NEG',n.get('condition','NONE')!='NONE',n.get('authority')=='EXPLICIT_WITH',n.get('authority')=='EXPLICIT_WITHOUT',n.get('explicit',True)]
    relations=['PERFORMS','ACTOR','OBJECT','SOURCE','DESTINATION','MENTIONS_DESTINATION','PRECEDES_TEXT']
    es=[]
    for e in g['edges']:
        if e['source']<len(nodes) and e['target']<len(nodes):
            r=relations.index(e['relation']);es.extend([(e['source'],e['target'],r),(e['target'],e['source'],r+len(relations))])
    return x,np.array(es[:max_edges],dtype=np.int64).reshape(-1,3)
