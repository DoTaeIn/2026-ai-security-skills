"""Quantify unknown WordPieces in the actual cached MiniLM input, not prose detector text."""
from pathlib import Path
import numpy as np,pandas as pd,json
ROOT=Path(__file__).resolve().parents[2];H=Path(__file__).resolve().parent;C=H/'cache/20261203_inputs';O=H/'runs/20261203_exdata_01/language_audit'
def main():
 d=pd.read_csv(O/'document_languages.csv').set_index('benchmark_id');ids=np.load(C/'ids.npy');refs=np.load(C/'minilm_document_chunks.npy');lengths=np.load(C/'minilm_chunk_lengths.npy');tokens=np.load(C/'minilm_chunk_ids.npy',mmap_mode='r');unk=(ROOT/'data/embeddings/all-MiniLM-L6-v2/vocab.txt').read_text().splitlines().index('[UNK]');counts=np.zeros(len(lengths),np.int32)
 for a in range(0,len(counts),8192):counts[a:a+8192]=(tokens[a:a+8192]==unk).sum(1)
 valid=refs>=0;safe=np.maximum(refs,0);den=np.where(valid,np.maximum(lengths[safe]-2,0),0).sum(1);num=np.where(valid,counts[safe],0).sum(1);q=d.loc[ids].reset_index();q['model_content_token_occurrences']=den;q['unknown_token_occurrences']=num;q['unknown_fraction']=num/np.maximum(den,1);q.to_csv(O/'model_input_unknown_rates.csv',index=False)
 for groups,name in [(['detected_language'],'tokenization_by_language'),(['split','language_bucket'],'tokenization_by_split_bucket')]:
  g=q.groupby(groups).agg(documents=('benchmark_id','size'),mean_unknown_fraction=('unknown_fraction','mean'),median_unknown_fraction=('unknown_fraction','median'),unknown_occurrences=('unknown_token_occurrences','sum'),content_occurrences=('model_content_token_occurrences','sum'));g['pooled_unknown_fraction']=g.unknown_occurrences/g.content_occurrences;g.to_csv(O/f'{name}.csv')
 (O/'token_method.json').write_text(json.dumps({'unknown_id':unk,'input':'actual max16 selected128-WordPiece chunks; padding and CLS/SEP excluded','overlap':'Overlapping token occurrences counted as model receives them, not unique text tokens','interpretation':'UNK documents information loss, not a causal error estimate; low false-positive rate does not establish non-English comprehension'},indent=2)+'\n')
 print(pd.read_csv(O/'tokenization_by_language.csv').query('documents>=20').round(4).to_string(index=False))
if __name__=='__main__':main()
