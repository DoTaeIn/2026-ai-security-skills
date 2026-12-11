"""Regenerate split lookups and old/new evaluation from the user-supplied public dataset."""
from pathlib import Path
import argparse
import hashlib
import os
import subprocess
import sys

HERE=Path(__file__).resolve().parent
EXPECTED="4db33c7b73a6e715d1b4484f4d4c77747a5e9355abf70c394c043cd27579a9f9"
def main(source):
    from scripts import build_splits,continuous_inputs,continuous_cv
    source=source.resolve()
    with source.open("rb") as f:
        if hashlib.file_digest(f,"sha256").hexdigest()!=EXPECTED:
            raise ValueError("집계 CSV 해시를 확인하세요.")
    frozen=HERE/'results/base'; extended=HERE/'results/voting/splits'
    legacy=HERE/'baseline'; inputs=legacy/'results/input'
    if any(p.exists() for p in (HERE/'results',legacy,HERE/'experiment/results')):
        raise FileExistsError("출력 폴더가 없는 새 작업 복사본에서 실행하세요.")
    build_splits.build_manifest(source,frozen)
    build_splits.build_manifest(source,extended,frozen_dir=frozen)
    continuous_inputs.prepare(source,extended,frozen,inputs)
    _,roster=continuous_cv.base_folds(inputs)
    groups=roster.groupby(["fold","group_id","label1","label2"]).agg(
        start_utc=("start_utc","min"),end_utc=("end_utc","max"),runs=("stream_id","size"),
        device_seconds=("length_seconds","sum")).reset_index()
    groups["fold"]+=1
    directory=HERE/'results/continuous_cv5';directory.mkdir()
    groups.to_csv(directory/'capture_folds.csv',index=False)
    env={**os.environ,"PYTHONPATH":str(HERE),"PYTHONDONTWRITEBYTECODE":"1"}
    for name in ("train_final","assessment"):
        subprocess.run([sys.executable,"-m","scripts."+name],cwd=legacy,env=env,check=True)
    for script,args in [("fit",["--source",str(source)]),("evaluate",[]),("verify",["--all","--source",str(source)])]:
        subprocess.run([sys.executable,str(HERE/"experiment"/(script+".py")),*args],env=env,check=True)
if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("csv",type=Path)
    main(p.parse_args().csv)
