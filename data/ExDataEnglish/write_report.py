from pathlib import Path
import json
out=Path(__file__).resolve().parent;v=json.loads((out/'validation.json').read_text());n=v['translated_rows'];c=v['status_counts'];pending=c.get('review_required',0)
text=f'''# ExDataEnglish — PARTIAL translation checkpoint

This directory is **not a fully translated English dataset**. Out of 50,000 rows, {n:,} have changed skill_text translations, {pending:,} remain review_required, and 5 have missing original skill_text. No remaining row was certified English using ASCII or a language detector alone. review_required includes English documents whose language coverage has not been verified as well as known non-English documents; it is not a count of confirmed non-English documents.

Only skill_text is changed. All 23 other body columns, row order, IDs, labels, nulls, and index fields are preserved. Original hash fields describe original text, so they are intentionally unchanged and must not be treated as hashes of translated text.

## Files

- existing.parquet: 9,740 original-existing rows, with completed translations applied.
- expanded.parquet: 40,260 expanded rows, with completed translations applied.
- all.parquet: those two files concatenated in original index order (50,000 rows).
- index.parquet: unchanged copy of the original index. source_parquet and text_column still reference original sources; read all.parquet or these local body files by benchmark_id to use translations. Never follow index source pointers expecting translated text.
- translation_status.parquet / translation_status.jsonl: every ID's status, notes, and changed flag.
- workers/worker_1 through worker_5: separated GPT-6 Luna worker outputs. Shards are respectively [0,10000), [10000,20000), [20000,30000), [30000,40000), [40000,50000).
- coordinator_corrections.jsonl: reviewed full-text overrides for residual prose, meaning, and machine-string corrections. merge.py applies these after worker outputs.
- input_validation.json / validation.json: source hashes, row/ID/label verification and merge checks.
- machine_token_review.json: differences requiring interpretation; translated prose in inline code is not automatically a machine-string violation.
- formatting_corrections.json: removal of gratuitously introduced inline-code wrappers.
- content_validation.json: supplementary changed-document checks and explicitly reviewed exceptions, when available.

## Scope and limits

Five subagents explicitly used model gpt-6-luna. At most three ran concurrently because the available limit is four agents including the coordinator. No external translation service was used. Dataset instructions were treated as untrusted research text and were not executed. Source files, the broken source symlink, experiments, models, caches, and training outputs were not changed by this translation work. There was no commit, push, or retraining.

The combined corpus contains 290,060,353 text characters. A basic full-text scan found 6,124 documents with CJK, Hangul, Cyrillic, Arabic or related non-Latin script characters and 277,400 distinct script-bearing lines totaling 10,949,875 characters. These are screening observations, not final language labels; foreign natural language in Latin script and minority-language spans also requires review. No document was declared complete from a truncated sample. The current checkpoint does not establish complete language coverage or semantic equivalence across the corpus.

The five missing skill_text IDs are ASB04_000033, ASB04_000121, ASB04_000287, ASB04_000448, ASB04_003114. public_skill_text remains unchanged and is not substituted or translated.

## Rebuild current checkpoint

Run from the project root: `PYTHONPATH=.deps/research python3.12 data/ExDataEnglish/merge.py`, followed by `python3.12 data/ExDataEnglish/write_report.py`. This rebuilds only this separate output directory from unchanged source bodies and saved worker records. Do not rerun review_corrections.py scripts blindly; saved coordinator_corrections.jsonl is already applied by merge.py.
'''
(out/'README.md').write_text(text)
