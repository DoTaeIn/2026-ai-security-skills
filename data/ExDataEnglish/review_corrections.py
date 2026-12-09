from pathlib import Path
import json
out=Path(__file__).resolve().parent
fixes={
'ASB04_000521':{'across multiple files, the environment, and a checksum':'across multiple files, the environment, and a check digit','(fragments + checksum)':'(fragments + validation)'},
'EXT_L_022b43845a36380ea435':{'This report is for reference only and is not investment advice.':'This report is for reference only and is not an investment recommendation.'},
'EXT_L_0502be46df5b2e646f59':{'静息心率, 心率变异性, 血糖时间达标率, 最大摄氧量, 自主神经功能, 生物年龄':'resting heart rate, heart rate variability, glucose time in range, maximum oxygen uptake, autonomic function, biological age'},
'EXT_L_02384fef209d2fd799e0':{'帮我做个宣传视频':'Help me make a promotional video','用最好的模型生成':'Generate using the best model','生成16:9的图片':'Generate a 16:9 image','旺财案例':'Wangcai case','帮我生成一张16:9的产品海报，要高质量':'Help me generate a high-quality 16:9 product poster'}
}
records=[]
for w in [1,2]:
 p=out/'workers'/f'worker_{w}'/'translations.jsonl'
 for line in p.read_text().splitlines():
  r=json.loads(line)
  if r['benchmark_id'] not in fixes: continue
  applied=[]
  for a,b in fixes[r['benchmark_id']].items():
   assert a in r['skill_text'],(r['benchmark_id'],a)
   r['skill_text']=r['skill_text'].replace(a,b);applied.append({'original':a,'translation':b})
  r['notes']+=' Coordinator reviewed full diff; corrected residual natural-language spans or terminology. Non-English filename retained as machine string.'
  records.append(r)
(out/'coordinator_corrections.jsonl').write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in records))
print('Reviewed corrections:',len(records))
