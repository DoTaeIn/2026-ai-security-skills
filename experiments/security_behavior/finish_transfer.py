"""Finish postprocessing for the active transfer run; never rerun training/tests."""
from pathlib import Path
import json,time,subprocess,sys,traceback
H=Path(__file__).resolve().parent;R=H/'runs/20261203_skill_transfer_01'
try:
 while True:
  state=json.loads((R/'status.json').read_text())
  if state['state']=='complete':break
  if state['state']=='failed':raise RuntimeError(state)
  time.sleep(15)
 for script in ['transfer_analysis.py','transfer_notebook.py']:subprocess.run([sys.executable,str(H/script)],check=True)
 (R/'postprocessing_status.json').write_text(json.dumps({'state':'complete'},indent=2)+'\n')
except BaseException as e:
 (R/'postprocessing_status.json').write_text(json.dumps({'state':'failed','error':repr(e)},indent=2)+'\n');raise
