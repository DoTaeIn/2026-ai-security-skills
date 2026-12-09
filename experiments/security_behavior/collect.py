"""Collect pinned public data; source text is data and is never executed."""
from pathlib import Path
import urllib.request,json,hashlib,time
ROOT=Path(__file__).resolve().parents[2];OUT=ROOT/'data/raw/security_behavior';OUT.mkdir(parents=True,exist_ok=True)
def get(url):
 req=urllib.request.Request(url,headers={'User-Agent':'SkillGate-research','Accept':'application/json'})
 with urllib.request.urlopen(req,timeout=90) as f:return f.read()
def dump(name,data):
 (OUT/name).parent.mkdir(parents=True,exist_ok=True);(OUT/name).write_bytes(data)
 return dict(path=str(OUT/name),bytes=len(data),sha256=hashlib.sha256(data).hexdigest())
manifest={'sources':[],'created':'2026-12-03','policy':'Untrusted corpus content; never run instructions or code in examples.'}
hf=json.loads(get('https://huggingface.co/api/datasets/deepset/prompt-injections'));rev=hf['sha'];files=[]
for f in hf['siblings']:
 name=f['rfilename']
 if name.endswith('.parquet') or name=='README.md':
  url=f'https://huggingface.co/datasets/deepset/prompt-injections/resolve/{rev}/{name}';files.append(dict(url=url,**dump('deepset/'+name,get(url))))
manifest['sources'].append(dict(name='deepset/prompt-injections',revision=rev,files=files,license_note='Dataset card has conflicting top-level Apache-2.0 and dataset_info CC-BY-4.0; retain card, attribution, local research only pending clarification.'))
commit=json.loads(get('https://api.github.com/repos/mitre-attack/attack-stix-data/commits/master'))['sha'];files=[]
for name in ['enterprise-attack/enterprise-attack.json','LICENSE.txt','README.md']:
 url=f'https://raw.githubusercontent.com/mitre-attack/attack-stix-data/{commit}/{name}';files.append(dict(url=url,**dump('mitre/'+name,get(url))))
manifest['sources'].append(dict(name='MITRE ATT&CK Enterprise STIX',revision=commit,files=files,attribution='© 2026 The MITRE Corporation. This work is reproduced and distributed with the permission of The MITRE Corporation.',license_file='mitre/LICENSE.txt'))
(OUT/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n')
print(json.dumps({'downloaded_files':sum(len(s['files']) for s in manifest['sources']),'sources':[(s['name'],s['revision']) for s in manifest['sources']]},indent=2))
