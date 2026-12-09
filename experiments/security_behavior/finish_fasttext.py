from pathlib import Path
import json,time,subprocess,sys
H=Path(__file__).resolve().parent;R=H/'runs/20261203_fasttext_two_stage_01'
try:
 while True:
  state=json.loads((R/'status.json').read_text())
  if state['state']=='complete':break
  if state['state']=='failed':raise RuntimeError(state)
  time.sleep(10)
 for name in ['fasttext_analysis.py','fasttext_notebook.py']:subprocess.run([sys.executable,str(H/name)],check=True)
 (R/'postprocessing_status.json').write_text(json.dumps({'state':'complete'})+'\n')
except BaseException as e:(R/'postprocessing_status.json').write_text(json.dumps({'state':'failed','error':repr(e)})+'\n');raise
