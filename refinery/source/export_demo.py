"""Export the actual fold-2 trees and ten excerpts; recheck each window with the Python gate."""
import argparse
from pathlib import Path
import sys,json
import numpy as np
import pandas as pd
import joblib

OUT=Path(__file__).resolve().parents[1]
SCENES=[
 ("반복되는 정상 검토","benign","M_REVIEW","crude","1초 행이 반복해서 주의가 될 때 검토량을 확인합니다."),
 ("분산 서비스 거부","ddos","named","control","집중된 통신이 긴급 경보와 유형 표시로 이어지는 시점을 봅니다."),
 ("평상시 제품 이송","benign","quiet","product","통신이 정상으로 통과할 때도 공정 지표는 계속 움직입니다."),
 ("정찰 통신","recon","named","preheat","정찰 행이 처음 확정되는 구간의 시작과 끝을 확인합니다."),
 ("서비스 거부","dos","named","heating","모의 차단이 생긴 뒤에도 공정 상태와 통신 판정을 따로 확인합니다."),
 ("중간자 통신","mitm","M_PROMOTED","distillation","유형 이름과 이진 판정 근거를 따로 읽습니다."),
 ("무차별 대입","bruteforce","named","control","7초 통신이 완성되면 B7과 필요한 M7이 같은 행을 봅니다."),
 ("악성코드 통신","malware","named","product","긴 관측창의 행이 도착하는 간격과 유형을 확인합니다."),
 ("정상 장비의 긴급 오경보","benign","false","preheat","경보에 시험 정답을 겹쳐 정상 장비의 오경보를 확인합니다."),
 ("웹 계열 통신","web","named","crude","10초 집계가 끝난 뒤 판정이 가능한 시점을 확인합니다.")]
def js(path,name,obj):
 path.write_text('window.'+name+'='+json.dumps(obj,ensure_ascii=False,separators=(',',':'),allow_nan=False)+';\n')
def main(experiment,source):
 sys.path.insert(0,str(experiment))
 from gate import Router
 results=experiment/'results'; fold=results/'fold-02'
 feats=json.loads((results/'input_audit.json').read_text())['feature_columns']
 registry={}; stats=[]
 for k in range(1,11):
  for family in 'BM':
   name=f'{family}{k}'
   pipe=joblib.load(fold/(name+'.joblib')); tree=pipe['tree'].tree_
   nodes=[]
   for i,left in enumerate(tree.children_left):
    if left==-1:
     prob=tree.value[i,0].astype(float);nodes.append((prob/prob.sum()).tolist())
    else:nodes.append([int(tree.feature[i]),float(tree.threshold[i]),int(left),int(tree.children_right[i])])
   registry[name]=dict(nodes=nodes,classes=pipe.classes_.tolist(),medians=pipe['imputer'].statistics_.tolist())
   imps=[]
   for n in range(1,6):
    model=joblib.load(results/f'fold-{n:02}'/(name+'.joblib'))['tree']
    imps.append(model.feature_importances_)
   mean=np.mean(imps,axis=0)
   stats.extend((name,f,float(value)) for f,value in zip(feats,mean))
 pd.DataFrame(stats,columns=['model','feature','mean_impurity_importance']).to_csv(OUT/'evidence/feature_importance.csv',index=False)
 js(OUT/'assets/trees.js','DS_TREES',registry)
 led=pd.read_csv(results/'comparison/ledger_fold_2.csv.gz')
 selections=[]; keys=[]
 for k,(title,truth,want,zone,caption) in enumerate(SCENES,1):
  group=led[(led.k==k)&(led.label2==truth)].copy()
  group['t']=pd.to_datetime(group.timestamp_end,format='mixed',utc=True)
  if want=='named': match=group.original_attack_type.eq(truth)
  elif want=='false': match=group.original_verdict.eq('ATTACK')
  elif want=='quiet': match=group.original_reason.eq('M_CLEARED')
  else:match=group.original_reason.eq(want)
  for _,point in group[match].sort_values(['stream_id','t']).iterrows():
   stream=group[group.stream_id==point.stream_id].sort_values('t')
   rel=(stream.t-point.t).dt.total_seconds()
   excerpt=stream[(rel>=-12)&(rel<=27)].copy()
   if len(excerpt)<3 or (want=='quiet' and excerpt.original_verdict.ne('NORMAL').any()):continue
   break
  else:raise ValueError((k,truth,want))
  keys.extend(excerpt.csv_record.tolist())
  selections.append((title,truth,zone,caption,excerpt))
 samples=[]
 for chunk in pd.read_csv(source,usecols=feats,chunksize=60000,dtype='float32'):
  chunk.index+=2
  samples.append(chunk[chunk.index.isin(keys)])
 raw=pd.concat(samples); cases=[]; expected=[]; router=Router(fold)
 for k,(title,truth,zone,caption,ex) in enumerate(selections,1):
  start=pd.to_datetime(ex.timestamp_start,utc=True,format='mixed').min()
  values=raw.loc[ex.csv_record].copy()
  values['timestamp_start']=ex.timestamp_start.to_list();values['timestamp_end']=ex.timestamp_end.to_list()
  replay=router.predict(values,'original')
  events=[]
  for i,(_,r) in enumerate(ex.iterrows()):
   result=replay.iloc[i]
   assert result.verdict==r.original_verdict and result.reason==r.original_reason
   features=[None if pd.isna(v) else float(v) for v in values.iloc[i][feats]]
   t=int((r.t-start).total_seconds())
   events.append(dict(t=t,start=r.timestamp_start,end=r.timestamp_end,row=int(r.csv_record),x=features))
   expected.append(dict(case=k,row=int(r.csv_record),verdict=result.verdict,reason=result.reason,
                     name=result.attack_type,candidate=result.candidate_type,m=bool(result.m_called),
                     score=float(result.binary_score)))
  cases.append(dict(title=title,truth=truth,zone=zone,caption=caption,k=k,events=events,duration=events[-1]['t']))
 js(OUT/'assets/cases.js','DS_CASES',cases)
 (OUT/'evidence/demo_reference.json').write_text(json.dumps(expected,ensure_ascii=False,separators=(',',':')))
 print([(c['title'],len(c['events']),c['duration']) for c in cases])
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('experiment',type=Path);p.add_argument('csv',type=Path)
 a=p.parse_args();main(a.experiment.resolve(),a.csv)
