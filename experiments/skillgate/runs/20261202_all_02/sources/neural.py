"""Small trainable heads over frozen, cached representations."""
import copy, time
import numpy as np
import torch
from torch import nn
from torch.nn import functional as F
from sklearn.metrics import f1_score

class Reverse(torch.autograd.Function):
    @staticmethod
    def forward(ctx,x,scale):ctx.scale=scale;return x.view_as(x)
    @staticmethod
    def backward(ctx,g):return -ctx.scale*g,None

class Dense(nn.Module):
    def __init__(self,d,n_sources=0):
        super().__init__();self.net=nn.Sequential(nn.Linear(d,128),nn.ReLU(),nn.Dropout(.2));self.head=nn.Linear(128,1)
        self.source=nn.Linear(128,n_sources) if n_sources else None
    def forward(self,b):
        z=self.net(b['dense']);return self.head(z).squeeze(-1),z

class RoleAttention(nn.Module):
    def __init__(self):
        super().__init__();self.proj=nn.Linear(300,128);self.pos=nn.Embedding(6,128)
        self.attn=nn.MultiheadAttention(128,4,dropout=.1,batch_first=True);self.head=nn.Linear(128,1)
    def forward(self,b):
        x=self.proj(b['roles'])+self.pos(torch.arange(6,device=b['roles'].device))
        h,_=self.attn(x,x,x,need_weights=False);z=h.mean(1);return self.head(z).squeeze(-1),z

class MIL(nn.Module):
    def __init__(self,pooling='attention',context=True):
        super().__init__();self.pooling=pooling;self.proj=nn.Linear(384,128)
        self.pos=nn.Embedding(32,128)
        layer=nn.TransformerEncoderLayer(128,4,256,.1,batch_first=True)
        self.context=nn.TransformerEncoder(layer,1,enable_nested_tensor=False) if context else None
        self.score=nn.Linear(128,1);self.head=nn.Linear(128,1)
    def forward(self,b):
        mask=b['chunk_mask'];h=self.proj(b['chunks'])+self.pos(torch.arange(32,device=mask.device))
        if self.context is not None:h=self.context(h,src_key_padding_mask=~mask)
        if self.pooling=='max':z=h.masked_fill(~mask[:,:,None],float('-inf')).max(1).values
        elif self.pooling=='mean':z=(h*mask[:,:,None]).sum(1)/mask.sum(1)[:,None]
        else:
            score=self.score(h).squeeze(-1).masked_fill(~mask,float('-inf'))
            if self.pooling=='topk':
                kth=score.topk(min(3,score.shape[1]),dim=1).values[:,-1:];score=score.masked_fill(score<kth,float('-inf'))
            w=score.softmax(1);z=(h*w[:,:,None]).sum(1)
        return self.head(z).squeeze(-1),z

class RelGNN(nn.Module):
    def __init__(self,edge_aware=False):
        super().__init__();self.proj=nn.Linear(319,64);self.self_layers=nn.ModuleList([nn.Linear(64,64) for _ in range(2)])
        self.rel=nn.ParameterList([nn.Parameter(torch.empty(14,64,64)) for _ in range(2)])
        for w in self.rel:nn.init.xavier_uniform_(w)
        self.edge_aware=edge_aware;self.gate=nn.Linear(5,1);self.head=nn.Linear(64,1)
    def forward(self,b):
        nodes=b['nodes'];mask=b['node_mask'];B,N,_=nodes.shape;h=self.proj(nodes).relu().reshape(B*N,64)
        e=b['edges'];valid=e[:,:,0]>=0;bi=torch.arange(B,device=h.device)[:,None].expand_as(valid)[valid]
        edge=e[valid];src=bi*N+edge[:,0];dst=bi*N+edge[:,1];relation=edge[:,2]
        for own,weights in zip(self.self_layers,self.rel):
            msg=torch.bmm(weights[relation],h[src].unsqueeze(-1)).squeeze(-1)
            if self.edge_aware:msg=msg*torch.sigmoid(self.gate(nodes.reshape(B*N,319)[src,-5:]))
            agg=torch.zeros_like(h).index_add_(0,dst,msg)
            degree=torch.zeros(B*N,device=h.device).index_add_(0,dst,torch.ones(len(dst),device=h.device)).clamp_min(1)
            h=(own(h)+agg/degree[:,None]).relu()
        h=h.reshape(B,N,64);z=(h*mask[:,:,None]).sum(1)/mask.sum(1)[:,None]
        return self.head(z).squeeze(-1),z

def fit(model,arrays,y,tr,va,seed,device,epochs=6,source=None,contrastive=False):
    torch.manual_seed(seed);rng=np.random.default_rng(seed);model=model.to(device)
    opt=torch.optim.AdamW(model.parameters(),lr=1e-3,weight_decay=.01)
    counts=np.bincount(y[tr],minlength=2);w=torch.tensor(len(tr)/(2*counts),dtype=torch.float32,device=device)
    best=-1;state=None;history=[];stale=0
    def batch(idx):
        return {k:torch.as_tensor(v[idx],device=device) for k,v in arrays.items()}
    def score(idx):
        model.eval();out=[]
        with torch.no_grad():
            for offset in range(0,len(idx),32):
                logits,_=model(batch(idx[offset:offset+32]));out.extend(logits.cpu().numpy())
        return np.array(out)
    for epoch in range(epochs):
        model.train();total=0
        for start in range(0,len(tr),32):
            if start==0:order=rng.permutation(tr)
            ix=order[start:start+32];target=torch.as_tensor(y[ix],dtype=torch.float32,device=device)
            b=batch(ix);logits,z=model(b);loss=(F.binary_cross_entropy_with_logits(logits,target,reduction='none')*w[target.long()]).mean()
            if contrastive and len(ix)>1:
                _,z2=model(b);z1=F.normalize(z,dim=1);z2=F.normalize(z2,dim=1)
                similarity=z1@z2.T/.2
                # Only identical-document dropout views are designated positive pairs.
                # Different same-label documents are masked as potential false negatives.
                same=torch.as_tensor(y[ix,None]==y[None,ix],device=device)
                same.fill_diagonal_(False);similarity=similarity.masked_fill(same,-1e4)
                loss=loss+.1*F.cross_entropy(similarity,torch.arange(len(ix),device=device))
            if source is not None:
                domain=model.source(Reverse.apply(z,.1));loss=loss+.1*F.cross_entropy(domain,torch.as_tensor(source[ix],device=device))
            opt.zero_grad();loss.backward();nn.utils.clip_grad_norm_(model.parameters(),1);opt.step();total+=loss.item()*len(ix)
        scores=score(va);f1=f1_score(y[va],scores>=0,average='macro');history.append(dict(epoch=epoch+1,train_loss=total/len(tr),val_macro_f1=f1))
        if f1>best:best=f1;state={k:v.detach().cpu().clone() for k,v in model.state_dict().items()};stale=0
        else:stale+=1
        if stale>=2:break
    model.load_state_dict(state);return model,score,history
