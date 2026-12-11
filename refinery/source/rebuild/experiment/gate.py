"""Offline inference on one completed DataSense aggregate per input row."""
from contextlib import nullcontext
from dataclasses import dataclass
from pathlib import Path
import argparse
import json
import sys

import joblib
import numpy as np
import pandas as pd


HERE = Path(__file__).resolve().parent
ATTACKS = ("bruteforce", "ddos", "dos", "malware", "mitm", "recon", "web")
CLASSES = ("benign", *ATTACKS)
METHODS = ("binary", "multi", "original", "adjusted")
ACTIONS = {"NORMAL": "ALLOW", "CAUTION": "SIMULATED_TEMP_HOLD", "ATTACK": "SIMULATED_BLOCK_AND_ALERT"}


@dataclass(frozen=True)
class Thresholds:
    low: float = .15
    high: float = .38
    safe: float = .60
    strong: float = .65


def durations(frame):
    start = pd.to_datetime(frame["timestamp_start"], format="ISO8601", utc=True, errors="coerce")
    end = pd.to_datetime(frame["timestamp_end"], format="ISO8601", utc=True, errors="coerce")
    delta = end - start
    width = delta.dt.total_seconds()
    return width.where(width.isin(range(1, 11))).astype("Int8"), start, end


def multi_scores(model, features):
    proba = model.predict_proba(features)
    if set(model.classes_) != set(CLASSES):
        raise ValueError("M 모델에 정상과 공격 7종이 모두 필요합니다.")
    pos = {c: i for i, c in enumerate(model.classes_)}
    scores = proba[:, [pos[c] for c in ATTACKS]]
    ranked = np.argsort(-scores, axis=1, kind="stable")
    best, second = ranked[:, 0], ranked[:, 1]
    rows = np.arange(len(features))
    peak = scores[rows, best]
    return pd.DataFrame(dict(benign_score=proba[:, pos["benign"]], best_score=peak,
                             gap=peak-scores[rows, second], candidate=np.array(ATTACKS)[best],
                             multi_label=model.classes_[proba.argmax(axis=1)]), index=features.index)


def attack_score(model, features):
    if set(model.classes_) != {"attack", "benign"}:
        raise ValueError("B 모델의 클래스가 호환되지 않습니다.")
    return model.predict_proba(features)[:, list(model.classes_).index("attack")]


def verdicts(b, benign, peak, rule):
    check = (b >= rule.low) & (b < rule.high)
    clear = (benign >= rule.safe) & (peak < rule.strong)
    promoted = check & (peak >= rule.strong) & (benign < .30)
    attack = (b >= rule.high) | promoted
    caution = check & ~clear & ~promoted
    return attack, caution


def decide(scores, method, rule):
    b, benign, peak = (scores[n].to_numpy() for n in ("binary_score", "benign_score", "best_score"))
    no = np.zeros(len(b), dtype=bool)
    if method == "binary":
        attack, caution, called = b >= .50, no, no
        named, candidate, reason = no, no, np.where(attack, "B_ATTACK", "B_NORMAL")
    elif method == "multi":
        attack = scores.multi_label.ne("benign").fillna(False).to_numpy(dtype=bool)
        caution, called, named, candidate = no, ~no, attack, attack
        reason = np.where(attack, "M_ATTACK", "M_NORMAL")
    else:
        attack, caution = verdicts(b, benign, peak, rule)
        called = b >= rule.low
        high = b >= rule.high
        reliable = (peak >= .45) & (scores.gap.to_numpy() >= .15)
        named = attack & (~high | reliable)
        candidate = (attack | caution) & (peak > 0)
        reason = np.select([high, ~called, attack, caution],
                           ["B_ATTACK", "B_NORMAL", "M_PROMOTED", "M_REVIEW"], default="M_CLEARED")
    status = np.select([attack, caution], ["ATTACK", "CAUTION"], default="NORMAL")
    labels = scores.candidate.fillna("").to_numpy()
    return pd.DataFrame(dict(verdict=status, reason=reason, m_called=called,
                             attack_type=np.where(named, labels, ""),
                             candidate_type=np.where(candidate, labels, ""),
                             action=pd.Series(status).map(ACTIONS).to_numpy()), index=scores.index)


class Router:
    def __init__(self, folder):
        self.folder = Path(folder)
        self.rule = Thresholds(**json.loads((self.folder / "policy.json").read_text())["adjusted"])
        self.cache = {}

    def model(self, name):
        if name not in self.cache:
            self.cache[name] = joblib.load(self.folder / f"{name}.joblib")
        return self.cache[name]

    @staticmethod
    def features(model, frame):
        cols = list(model.feature_names_in_)
        missing = set(cols) - set(frame)
        if missing:
            raise ValueError(f"누락된 입력 열: {', '.join(sorted(missing))}")
        x = frame[cols].apply(pd.to_numeric, errors="raise").astype("float32")
        return x.replace([np.inf, -np.inf], np.nan)

    def predict(self, frame, method="original", on_event=None):
        if method not in METHODS:
            raise ValueError("알 수 없는 방식")
        frame = frame.reset_index(drop=True)
        widths, _, _ = durations(frame)
        rule = self.rule if method == "adjusted" else Thresholds()
        parts = []
        for k, rows in frame.groupby(widths, sort=False):
            s = pd.DataFrame(index=rows.index, columns=["binary_score", "benign_score", "best_score", "gap"],
                             dtype=float)
            if method != "multi":
                m = self.model(f"B{k}")
                s["binary_score"] = attack_score(m, self.features(m, rows))
            if on_event and method in ("original", "adjusted"):
                for idx in s.index[s.binary_score.ge(rule.high)]:
                    on_event(idx, "ATTACK", "SIMULATED_BLOCK_AND_ALERT")
            called = (s.binary_score >= rule.low) if method != "multi" else pd.Series(True,index=rows.index)
            if method == "binary":
                called[:] = False
            s["candidate"] = pd.Series(index=rows.index, dtype="str")
            s["multi_label"] = pd.Series(index=rows.index, dtype="str")
            if called.any():
                m = self.model(f"M{k}")
                subset = rows.loc[called]
                ms = multi_scores(m, self.features(m, subset))
                for key in ms:
                    s.loc[called, key] = ms[key]
            decision = decide(s, method, rule)
            if on_event:
                for idx, rec in decision.iterrows():
                    primary = method in ("original", "adjusted") and rec.reason == "B_ATTACK"
                    if primary:
                        on_event(idx, "TYPE_UPDATE", rec.attack_type or "UNRESOLVED")
                    elif rec.verdict != "NORMAL":
                        on_event(idx, rec.verdict, rec.action)
                        if rec.attack_type:
                            on_event(idx, "TYPE_UPDATE", rec.attack_type)
            parts.append(pd.concat([widths.loc[rows.index].rename("k"), s[["binary_score", "benign_score",
                                        "best_score", "gap"]], decision], axis=1))
        if widths.isna().any():
            parts.append(pd.DataFrame({"verdict":"INPUT_ERROR","reason":"INVALID_DURATION"},
                                      index=widths.index[widths.isna()]))
        if not parts:
            return pd.DataFrame()
        out = pd.concat(parts).sort_index()
        for name in reversed(["device_mac","timestamp_start","timestamp_end"]):
            if name in frame:
                out.insert(0, name, frame[name])
        return out


def main():
    parser = argparse.ArgumentParser(description="완성된 1~10초 DataSense CSV 행을 오프라인 판정합니다.")
    parser.add_argument("csv", help="입력 CSV 경로. 표준 입력은 -")
    parser.add_argument("--fold", type=int, choices=range(1,6), default=1)
    parser.add_argument("--method", choices=METHODS, default="original")
    parser.add_argument("--results", type=Path, default=HERE/"results")
    parser.add_argument("--events", type=Path, help="모의 경보를 발생 순서대로 새 JSONL 파일에 기록")
    args = parser.parse_args()
    wrote = False
    try:
        router = Router(args.results/f"fold-{args.fold:02}")
        with (args.events.open("x", encoding="utf-8") if args.events else nullcontext()) as log:
            chunks = pd.read_csv(sys.stdin if args.csv == "-" else args.csv,
                                 chunksize=1 if log else 10000)
            for chunk in chunks:
                if chunk.empty:
                    continue
                def record(idx, kind, value):
                    row = chunk.iloc[idx]
                    event = dict(input_row=int(chunk.index[idx])+2, event=kind, value=value)
                    for name in ("device_mac","timestamp_start","timestamp_end"):
                        if name in row and pd.notna(row[name]):
                            event[name] = str(row[name])
                    log.write(json.dumps(event,ensure_ascii=False)+"\n")
                    log.flush()
                out = router.predict(chunk,args.method,record if log else None)
                # Preserve a stable schema even if every timestamp in a chunk is invalid.
                columns = [c for c in ("device_mac","timestamp_start","timestamp_end") if c in chunk]
                columns += ["k","binary_score","benign_score","best_score","gap","verdict","reason",
                            "m_called","attack_type","candidate_type","action"]
                out.reindex(columns=columns).to_csv(sys.stdout, index=False, header=not wrote)
                wrote = True
    except (KeyError, ValueError, OSError) as exc:
        parser.exit(2, f"입력/모델 오류: {exc}\n")


if __name__ == "__main__":
    main()
