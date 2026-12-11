#!/bin/sh
set -eu

here=$(CDPATH='' cd -- "$(dirname -- "$0")" && pwd)
if [ "$#" -lt 1 ] || [ "$#" -gt 2 ]; then
    echo "Usage: $0 /path/to/combined_dataset.csv [new-output-dir]" >&2
    exit 2
fi
source_csv=$1
output_dir=${2:-"$here/rebuilt"}
python_bin=${REFINERYWATCH_PYTHON:-python3.12}
export PYTHONDONTWRITEBYTECODE=1

"$python_bin" "$here/train.py" --source "$source_csv" --output "$output_dir"
"$python_bin" "$here/evaluate.py" --output "$output_dir"
"$python_bin" "$here/export_replay.py" --source "$source_csv" --output "$output_dir"
"$python_bin" "$here/export_browser.py" --source "$source_csv" --output "$output_dir"
"$python_bin" "$here/verify.py" --output "$output_dir"
