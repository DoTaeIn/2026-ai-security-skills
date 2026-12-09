"""Static EDA; never executes or exports raw skill instructions."""
import csv, hashlib, html, itertools, json, statistics
from collections import Counter, defaultdict
from pathlib import Path
import pyarrow.parquet as pq
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/'data/raw/MaliciousSkillBench'
OUT=ROOT/'outputs/dataset_analysis'; OUT.mkdir(parents=True,exist_ok=True)
rows=pq.read_table(DATA/'primary.parquet').to_pylist()
assert len({r['benchmark_id'] for r in rows})==len(rows)
for r in rows:
 r['label']=int(r['label'])
 r['_text']=r['skill_text'] if r['skill_text'] is not None else r['public_skill_text']
 assert isinstance(r['_text'],str)
 r['_length']=len(r['_text'])
mal=[r for r in rows if r['label']==1]; benign=[r for r in rows if r['label']==0]
mapped=[r for r in mal if r['attack_categories']]
attacks=Counter(c for r in mapped for c in set(r['attack_categories']))
pairs=Counter(pair for r in mapped for pair in itertools.combinations(sorted(set(r['attack_categories'])),2))
def save_csv(name,records):
 records=list(records)
 if not records:return
 with (OUT/name).open('w',newline='',encoding='utf-8-sig') as f:
  w=csv.DictWriter(f,fieldnames=list(records[0]));w.writeheader();w.writerows(records)
attack_records=[{'category':c,'count':n,'pct_mapped_malicious':100*n/len(mapped),'pct_all_malicious':100*n/len(mal)} for c,n in attacks.most_common()]
save_csv('attack_categories.csv',attack_records)
save_csv('attack_cooccurrence.csv',({'category_a':a,'category_b':b,'count':n} for (a,b),n in pairs.most_common()))
sources=[]
for sid in sorted({r['source_id'] for r in rows}):
 group=[r for r in rows if r['source_id']==sid]; m=[r for r in group if r['label']==1]
 sources.append({'source_id':sid,'source_name':group[0]['source_name'],'total':len(group),'malicious':len(m),'benign':len(group)-len(m),'malicious_pct':100*len(m)/len(group),'attack_mapped':sum(bool(r['attack_categories']) for r in m),'malicious_median_chars':statistics.median([r['_length'] for r in m]) if m else None})
save_csv('source_composition.csv',sources)
# source_id is representative attribution; multi-source records counted separately below.
lengths=[]
for label,group in [('Benign',benign),('Malicious',mal)]:
 vals=sorted(r['_length'] for r in group)
 def quant(q):
  p=(len(vals)-1)*q;i=int(p);return vals[i]+(vals[min(i+1,len(vals)-1)]-vals[i])*(p-i)
 lengths.append({'label':label,'n':len(vals),'min_chars':min(vals),'median_chars':statistics.median(vals),'p90_chars':quant(.9),'p95_chars':quant(.95),'p99_chars':quant(.99),'max_chars':max(vals),'over_10000_chars':sum(v>10000 for v in vals),'over_50000_chars':sum(v>50000 for v in vals)})
save_csv('text_lengths.csv',lengths)
category_sources=Counter((c,r['source_name']) for r in mapped for c in set(r['attack_categories']))
save_csv('attack_by_source.csv',({'category':c,'source_name':source,'count':n} for (c,source),n in category_sources.most_common()))
cat_count=Counter(len(set(r['attack_categories'])) for r in mal)
family=Counter(r['structural_family_id'] for r in mal if r['structural_family_id'])
protocols=[]
lookup={r['benchmark_id']:r for r in rows}
for path in sorted((DATA/'splits').glob('*.parquet')):
 records=pq.read_table(path).to_pylist()
 # schema may use membership field split or partition
 key=next(k for k in ['split','partition','subset'] if k in records[0])
 for part in sorted({r[key] for r in records}):
  group=[lookup[r['benchmark_id']] for r in records if r[key]==part]
  protocols.append({'protocol':path.stem,'split':part,'n':len(group),'malicious':sum(r['label'] for r in group),'benign':sum(1-r['label'] for r in group)})
save_csv('split_composition.csv',protocols)
summary={'repository_revision':json.loads((DATA/'download_manifest.json').read_text())['revision'],'total':len(rows),'malicious':len(mal),'benign':len(benign),'malicious_pct':100*len(mal)/len(rows),'attack_mapped':len(mapped),'attack_unmapped':len(mal)-len(mapped),'attack_mapping_pct':100*len(mapped)/len(mal),'multi_attack_mapped':sum(n for k,n in cat_count.items() if k>=2),'attack_count_histogram':dict(sorted(cat_count.items())),'sanitized':sum(r['public_skill_text'] is not None for r in rows),'text_redacted_flag':sum(r['text_redacted'] for r in rows),'exact_text_missing':sum(r['skill_text'] is None for r in rows),'multi_source_records':sum(len(r['source_ids'])>1 for r in rows),'malicious_families':len(family),'largest_family':max(family.values()),'exact_hash_duplicate_rows':len(rows)-len({r['exact_hash'] for r in rows}),'normalized_hash_duplicate_rows':len(rows)-len({r['normalized_hash'] for r in rows}),'lengths':lengths,'sources':sources,'attacks':attack_records,'top_pairs':[{'a':a,'b':b,'count':n} for (a,b),n in pairs.most_common(10)]}
(OUT/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2)+'\n')
plt.rcParams.update({'font.family':'DejaVu Sans','font.size':10,'axes.spines.top':False,'axes.spines.right':False,'figure.facecolor':'white'})
fig,ax=plt.subplots(figsize=(7,3.7)); bars=ax.bar(['Benign','Malicious'],[len(benign),len(mal)],color=['#329b91','#7760ad'])
for b in bars:ax.text(b.get_x()+b.get_width()/2,b.get_height()+100,f'{int(b.get_height()):,} ({100*b.get_height()/len(rows):.1f}%)',ha='center')
ax.set_ylim(0,len(mal)*1.2);ax.set_ylabel('Skills');ax.set_title('Benchmark class composition');fig.tight_layout();fig.savefig(OUT/'class_balance.png',dpi=180);plt.close(fig)
fig,ax=plt.subplots(figsize=(10,6)); items=attacks.most_common()[::-1];ax.barh([c for c,n in items],[n for c,n in items],color='#329b91')
for i,(c,n) in enumerate(items):ax.text(n+15,i,f'{n:,} ({100*n/len(mapped):.1f}%)',va='center',fontsize=9)
ax.set_xlim(0,max(attacks.values())*1.25);ax.set_xlabel('Skills (multi-label; denominator = 4,983 mapped malicious skills)');ax.set_title('Annotated attack categories');fig.tight_layout();fig.savefig(OUT/'attack_categories.png',dpi=180);plt.close(fig)
fig,ax=plt.subplots(figsize=(9,5));ss=sorted(sources,key=lambda x:x['total']);names=[s['source_name'] for s in ss];ax.barh(names,[s['benign'] for s in ss],label='Benign',color='#329b91');ax.barh(names,[s['malicious'] for s in ss],left=[s['benign'] for s in ss],label='Malicious',color='#7760ad');ax.legend();ax.set_xlabel('Skills by representative source_id');ax.set_title('Source and class composition');fig.tight_layout();fig.savefig(OUT/'source_composition.png',dpi=180);plt.close(fig)
fig,ax=plt.subplots(figsize=(8,4));ax.boxplot([[r['_length'] for r in benign],[r['_length'] for r in mal]],tick_labels=['Benign','Malicious'],showfliers=False);ax.set_yscale('log');ax.set_ylabel('Characters (log scale; outliers hidden)');ax.set_title('Document length distribution');fig.tight_layout();fig.savefig(OUT/'text_lengths.png',dpi=180);plt.close(fig)
print(json.dumps(summary,ensure_ascii=False,indent=2))
