"""Download the static dataset snapshot without executing dataset contents."""
import hashlib
import json
from pathlib import Path
from urllib.request import urlopen

REPO = 'ProtectSkills/MaliciousSkillBench'
REVISION = 'd4b42ce5766a6e0359c987cf59c1007cb3795a90'
ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / 'data/raw/MaliciousSkillBench'

def main():
    with urlopen(f'https://huggingface.co/api/datasets/{REPO}/revision/{REVISION}', timeout=60) as response:
        metadata = json.load(response)
    DEST.mkdir(parents=True, exist_ok=True)
    manifest = {'repository': REPO, 'revision': REVISION, 'files': []}
    for entry in metadata['siblings']:
        name = entry['rfilename']
        path = DEST / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with urlopen(f'https://huggingface.co/datasets/{REPO}/resolve/{REVISION}/{name}', timeout=180) as response:
            content = response.read()
        path.write_bytes(content)
        manifest['files'].append({'path': name, 'bytes': len(content), 'sha256': hashlib.sha256(content).hexdigest()})
        print(f'{name}: {len(content):,} bytes', flush=True)
    (DEST / 'download_manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')

if __name__ == '__main__':
    main()
