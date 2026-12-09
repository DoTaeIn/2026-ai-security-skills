from pathlib import Path
import sys,json,time,subprocess
H=Path(__file__).resolve().parent;R=H/'runs/20261203_exdata_01'
try:
 while True:
  x=json.loads((R/'training_status.json').read_text())
  if x['state']=='complete':break
  if x['state']=='failed':raise RuntimeError(x)
  time.sleep(15)
 for name in ['analyze.py','notebook.py']:subprocess.run([sys.executable,str(H/name)],check=True)
 (R/'postprocessing_status.json').write_text(json.dumps({'state':'complete'})+'\n')
except BaseException as e:(R/'postprocessing_status.json').write_text(json.dumps({'state':'failed','error':repr(e)})+'\n');raise
