"""Apply a saved joint model to a text file without executing its contents."""
from pathlib import Path
import argparse,json
import numpy as np,torch
from transformers import AutoTokenizer
from joint_model import JointSkillModel
from model import ROOT
HOME=Path(__file__).resolve().parent

def predict_text(text,run,view='security_backbone_384',policy='high_recall',device='cpu'):
 run=Path(run);selection=json.loads((run/'fixed_test_plan.json').read_text())['selections'];r=next(r for r in selection if r['view']==view)
 net=JointSkillModel(view,r['pooling']).to(device);net.load_state_dict(torch.load(run/f'{view}_selected.pt',map_location='cpu',weights_only=True));net.eval()
 tok=AutoTokenizer.from_pretrained(ROOT/'data/embeddings/all-MiniLM-L6-v2',local_files_only=True);tokens=tok.encode(text[:100000],add_special_tokens=False,truncation=False,verbose=False);starts=[];start=0
 while start<len(tokens):
  starts.append(start)
  if start+126>=len(tokens):break
  start+=110
 if not starts:starts=[0]
 chosen=starts if len(starts)<=32 else [starts[i] for i in np.linspace(0,len(starts)-1,32,dtype=int)]
 ids=np.zeros((1,32,128),np.int64);attention=np.zeros_like(ids);chunk_mask=np.zeros((1,32),bool)
 for j,start in enumerate(chosen):
  item=tok.build_inputs_with_special_tokens(tokens[start:start+126]);ids[0,j,:len(item)]=item;attention[0,j,:len(item)]=1;chunk_mask[0,j]=True
 with torch.no_grad():score=float(net(torch.as_tensor(ids,device=device),torch.as_tensor(attention,device=device),torch.as_tensor(chunk_mask,device=device)).cpu().item())
 threshold=r['selected_threshold'] if policy=='high_recall' else 0.
 return dict(view=view,selected_epoch=r['selected_epoch'],score=score,threshold=threshold,prediction='malicious' if score>=threshold else 'benign',tokens=len(tokens),used_chunks=len(chosen),total_chunks=len(starts),limit='Uncalibrated model prediction, not a verified security or permission decision. Text and embedded code are never executed.')
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--text-file',type=Path,required=True);p.add_argument('--run',type=Path,default=HOME/'runs/20261203_joint_01');p.add_argument('--view',choices=['original_384','security_behavior_128','security_backbone_384'],default='security_backbone_384');p.add_argument('--policy',choices=['high_recall','default_0'],default='high_recall');a=p.parse_args();print(json.dumps(predict_text(a.text_file.read_text(),a.run,a.view,a.policy),ensure_ascii=False,indent=2))
