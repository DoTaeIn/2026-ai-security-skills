"""Encode text with a saved behavior checkpoint; text is never executed."""
from pathlib import Path
import argparse,json
import numpy as np,torch
from transformers import AutoTokenizer
from model import BehaviorEncoder,ROOT

def load_checkpoint(path,device='cpu'):
 path=Path(path);net=BehaviorEncoder().to(device)
 net.load_state_dict(torch.load(path,map_location='cpu',weights_only=True));net.eval()
 tok=AutoTokenizer.from_pretrained(ROOT/'data/embeddings/all-MiniLM-L6-v2',local_files_only=True)
 return net,tok

def encode(texts,path,device='cpu'):
 net,tok=load_checkpoint(path,device);vectors=[];fields=[]
 metadata=json.loads((ROOT/'data/processed/security_behavior/metadata.json').read_text())['labels']
 with torch.no_grad():
  for i in range(0,len(texts),32):
   tokens={k:v.to(device) for k,v in tok(texts[i:i+32],truncation=True,max_length=128,padding=True,return_tensors='pt').items()}
   z,heads,_=net(tokens);vectors.extend(z.cpu().numpy())
   for j in range(len(z)):
    fields.append({k:{'label':labels[int(heads[k][j].argmax())],'probability':float(heads[k][j].softmax(-1).max())} for k,labels in metadata.items()})
 return np.asarray(vectors),fields
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--checkpoint',type=Path,default=Path(__file__).resolve().parent/'runs/20261203_behavior_01/finetune_external.pt');p.add_argument('--text',required=True);a=p.parse_args()
 z,fields=encode([a.text],a.checkpoint);print(json.dumps({'dimension':z.shape[1],'attributes':fields[0],'vector':z[0].tolist(),'limit':'text-stated attributes only; not a maliciousness or verified-authorization decision'},ensure_ascii=False))
