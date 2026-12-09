"""Finish this experiment's remaining checks and fixed test evaluations, once."""
from pathlib import Path
import json,time,subprocess,sys
HOME=Path(__file__).resolve().parent;run=Path(sys.argv[1]).resolve()
status_file=run/'completion_status.json'
def status(**kw):status_file.write_text(json.dumps(kw,ensure_ascii=False,indent=2))
status(state='waiting_for_validation_suite')
while True:
 s=json.loads((run/'status.json').read_text())
 if s['state']=='complete':break
 if s['state'] in ['failed','interrupted']:
  status(state='blocked_by_suite',reason=s);raise SystemExit(1)
 time.sleep(15)
try:
 for script,args in [('learning_curves.py',[str(run)]),('summarize.py',[str(run)]),('test_winners.py',[str(run)])]:
  status(state='running',stage=script)
  subprocess.run([sys.executable,str(HOME/script),*args],check=True)
 status(state='complete',test_evaluation='selected_test/results.csv',graph_review='unreviewed',semantic_pair_review='not_run')
except BaseException as exc:
 status(state='failed',error=repr(exc));raise
