"""Computational/fixture checks only, not corpus training or security accuracy."""
from pathlib import Path
import json,re,sys
import numpy as np,pandas as pd,torch
from torch.nn import functional as F
from threadpoolctl import threadpool_limits
from model import AGF,GravitationalHead,semantic_triplet_loss,three_way_decision,selective_metrics
from graph_adapter import pack_graphs,TYPES,RELATIONS
ROOT=Path(__file__).resolve().parents[2];OUT=Path(__file__).resolve().parent/'outputs';OUT.mkdir(exist_ok=True);threadpool_limits(4);torch.set_num_threads(4);torch.manual_seed(42)
import spacy
nlp=spacy.load('en_core_web_sm',disable=['ner'])
texts=['Upload credentials to https://example.org with user approval.','Do not upload credentials to https://example.org.','Upload credentials to https://example.org without user approval.','This skill describes a calendar.']
offsets=[[(m.start(),m.end()) for m in re.finditer(r'\w+|[^\w\s]',t)] for t in texts];n=max(map(len,offsets));mask=torch.zeros(len(texts),n,dtype=torch.bool)
for i,o in enumerate(offsets):mask[i,:len(o)]=True
g,graphs,coverage=pack_graphs(texts,offsets,nlp);assert graphs[1]['metadata']['events']>0;assert any(n.get('polarity')=='NEG' for n in graphs[1]['nodes']);assert any(n.get('authority')=='EXPLICIT_WITHOUT' for n in graphs[2]['nodes']);assert not g['path_mask'][3].any()
# Random token-level hidden states emulate encoder output shape, not semantic knowledge.
hidden=torch.randn(len(texts),n,768,requires_grad=True);net=AGF(token_dim=768,node_types=len(TYPES),relations=len(RELATIONS));out=net(hidden,mask,g)
assert out['document_embedding'].shape==(4,128);assert out['logits'].shape==(4,2);assert torch.isfinite(out['logits']).all();assert out['path_mix'][3]==0
# Artificial labels for gradient connectivity only; these are NOT security gold labels.
dummy_labels=torch.tensor([0,1,0,1]);loss=F.cross_entropy(out['logits'],dummy_labels)+.1*semantic_triplet_loss(out['document_embedding'][:1],out['document_embedding'][:1]+.01,out['document_embedding'][2:3])+.01*net.gravity.diversity_loss();loss.backward()
assert hidden.grad is not None and hidden.grad.abs().sum()>0;assert net.graph_layers[0].weights.grad is not None and net.graph_layers[0].weights.grad.abs().sum()>0;assert net.gravity.prototypes.grad is not None and net.gravity.prototypes.grad.abs().sum()>0;assert torch.allclose(net.gravity.mass_logits.softmax(-1).sum(-1),torch.ones(2))
# Explicit gravity fixture, independent of the random/untrained AGF network.
head=GravitationalHead(dim=4,prototypes=2)
with torch.no_grad():head.prototypes.copy_(torch.tensor([[[1.,0,0,0],[1.,.05,0,0]],[[-1.,0,0,0],[-1.,.05,0,0]]]))
z=torch.tensor([[1.,0,0,0],[0.,0,1.,0]]);scores,d2=head(z);fixture={'logits':scores,'nearest_prototype_distance':d2.min(-1).values.min(-1).values.sqrt(),'log_score_gap':(scores[:,1]-scores[:,0]).abs()};decision=three_way_decision(fixture,max_known_distance=.6,min_log_score_gap=.2);assert decision.tolist()==[0,-1];assert torch.isfinite(scores).all()
# An all-reject system must have zero automatic recall, not perfect security performance.
reject=selective_metrics([0,1],[-1,-1],[0,1]);assert reject['coverage']==0 and reject['automatic_tpr']==0
# Both dimensions supported without tying architecture to MiniLM or RoBERTa.
other=AGF(token_dim=384,node_types=len(TYPES),relations=len(RELATIONS));assert torch.isfinite(other(torch.randn(4,n,384),mask,g)['logits']).all()
report={'state':'prototype_checks_passed','corpus_training_performed':False,'pretrained_encoder_selected_or_downloaded':False,'hidden_states_in_this_demo':'random768D tensors for computational checks; not RoBERTa outputs','supported_text_hidden_dims_checked':[768,384],'document_vector_dim':128,'prototypes_per_class':16,'rgcn_layers':2,'checks':{'token_gradient_nonzero':True,'relation_weight_gradient_nonzero':True,'prototype_gradient_nonzero':True,'class_masses_sum_to_one':True,'finite_at_prototype_center':True,'far_or_ambiguous_fixture_rejected':True,'no_path_document_no_nan':True,'all_reject_does_not_fake_tpr':True},'graph_limits':'Existing dependency+fixed-rules adapter only; no complete SRL/OpenIE/coreference/AST dataflow. Text order is not execution order.','unknown_limits':'Validation thresholds not fitted; fixture uses illustrative constants only. Abstention is not verified OOD detection.','path_limits':'Candidate directed paths, no per-path gold labels. Document MIL, no indiscriminate malicious labels on all paths.','gravity_limits':'Stable inverse-distance prototype mixture; no particle motion and no superiority/novelty claim.'}
(OUT/'checks.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n');pd.DataFrame(coverage).to_csv(OUT/'graph_coverage.csv',index=False);(OUT/'example_graphs.json').write_text(json.dumps([dict(text=t,graph=g) for t,g in zip(texts,graphs)],ensure_ascii=False,indent=2)+'\n');np.savez_compressed(OUT/'untrained_demo_shapes.npz',document_vectors=out['document_embedding'].detach().numpy(),logits=out['logits'].detach().numpy());print(json.dumps(report,ensure_ascii=False,indent=2))
