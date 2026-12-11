"""Replay held-out causal prediction caches on the original one-second stream clock."""

import argparse
from collections import Counter, defaultdict
from contextlib import ExitStack
import csv
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta
import gzip
from itertools import product
import json
from pathlib import Path
from statistics import mean, median, quantiles
from tempfile import TemporaryDirectory

from scripts.audit_team_csv import ATTACK_TYPES
from scripts.build_splits import sha256
from scripts.replay_models import MIN_TYPE_ATTACK_GROUPS, TYPE_PRECISION_TARGET, TYPE_SCORES, type_gate


HORIZON = 10
METHODS = ("disjoint", "rolling", "fixed1", "fixed10")
PARTITIONS = ("validation", "test")
PREDICTION_COLUMNS = ("stream_id", "tick", "partition", "group_id", "label1", "label2", "binary",
                      "type_candidate", "type_score")


@dataclass(frozen=True)
class Prediction:
    binary: str
    candidate: str | None = None
    score: float | None = None


@dataclass
class Lane:
    start_tick: int
    tick: int = 0
    attack_votes: int = 0
    suspect_tick: int | None = None
    binary: str | None = None
    type_candidate: str | None = None
    type_score: float | None = None
    previous_candidate: str | None = None
    previous_score: float | None = None

    @property
    def age(self):
        return self.tick - self.start_tick + 1

    @property
    def verdict(self):
        if self.age < HORIZON:
            return None
        if self.attack_votes == HORIZON // 2:
            return "tie"
        return "attack" if self.attack_votes > HORIZON // 2 else "benign"

    def observe(self, tick, prediction):
        self.tick = tick
        self.binary = prediction.binary
        if prediction.binary == "attack":
            self.attack_votes += 1
            if self.suspect_tick is None:
                self.suspect_tick = tick
        if self.suspect_tick is not None:
            self.previous_candidate, self.previous_score = self.type_candidate, self.type_score
            self.type_candidate, self.type_score = prediction.candidate, prediction.score


class VoteEngine:
    """Independent lane state keyed by original stream even if observations interleave."""

    def __init__(self, stride):
        self.stride = stride
        self.active = {}
        self.last_tick = {}
        self.segment_start = {}

    def advance(self, stream, tick, predictions):
        last = self.last_tick.get(stream, 0)
        if tick <= last:
            raise ValueError(f"Non-increasing observation clock for stream {stream}: {tick}")
        active = self.active.setdefault(stream, [])
        interrupted = []
        if stream not in self.segment_start or tick != last + 1:
            interrupted = active.copy()
            active.clear()
            self.segment_start[stream] = tick
        if (tick - self.segment_start[stream]) % self.stride == 0:
            active.append(Lane(tick))
        for lane in active:
            age = tick - lane.start_tick + 1
            if age not in predictions:
                raise ValueError(f"Missing age {age} prediction at stream {stream}, tick {tick}")
            lane.observe(tick, predictions[age])
        self.last_tick[stream] = tick
        updated = active.copy()
        if active and active[0].age == HORIZON:
            active.pop(0)
        return updated, interrupted

    def end(self, stream):
        self.last_tick.pop(stream)
        self.segment_start.pop(stream)
        return self.active.pop(stream)


@dataclass(frozen=True)
class Source:
    stream_id: int
    device_mac: str
    partition: str
    group_id: str
    label1: str
    label2: str
    start_utc: str
    end_utc: str
    observed_seconds: int
    label_full: str = ""


class PredictionCursor:
    def __init__(self, rows, age):
        self.rows = rows
        self.age = age
        self.last = (0, 0)
        self.next = None
        self.advance()

    def advance(self):
        row = next(self.rows, None)
        if row is None:
            self.next = None
            return
        key = int(row["stream_id"]), int(row["tick"])
        if key <= self.last or key[0] < 1 or key[1] < self.age:
            raise ValueError(f"Duplicate, out-of-order or invalid age {self.age} prediction key {key}")
        binary, candidate, score = row["binary"], row["type_candidate"], float(row["type_score"])
        if binary not in ("benign", "attack") or candidate not in ATTACK_TYPES or not 0 <= score <= 1:
            raise ValueError(f"Invalid age {self.age} binary or type prediction at {key}")
        self.last = key
        identity = tuple(row[field] for field in ("partition", "group_id", "label1", "label2"))
        self.next = key, identity, Prediction(binary, candidate, score)

    def take(self, key, identity):
        if self.next is None or self.next[:2] != (key, identity):
            raise ValueError(f"Unmatched age {self.age} prediction at stream/tick {key}")
        prediction = self.next[2]
        self.advance()
        return prediction


def read_roster(path):
    out = {}
    groups = {}
    with path.open(newline="", encoding="utf-8") as file:
        for row in csv.DictReader(file):
            if row["partition"] not in PARTITIONS:
                continue
            source = Source(int(row["stream_id"]), row["device_mac"], row["partition"], row["group_id"],
                            row["label1"], row["label2"], row["start_utc"], row["end_utc"], int(row["length_seconds"]),
                            row["label_full"])
            start, end = datetime.fromisoformat(source.start_utc), datetime.fromisoformat(source.end_utc)
            labels_valid = (source.label1 == "benign" and source.label2 == "benign"
                            or source.label1 == "attack" and source.label2 in ATTACK_TYPES)
            if (source.stream_id in out or source.observed_seconds < 1 or not labels_valid
                    or not source.group_id or not source.device_mac or not source.label_full
                    or start.utcoffset() != timedelta(0) or end.utcoffset() != timedelta(0)
                    or end - start != timedelta(seconds=source.observed_seconds)):
                raise ValueError(f"Invalid source stream metadata: {source}")
            group_identity = source.partition, source.label1, source.label2
            if groups.setdefault(source.group_id, group_identity) != group_identity:
                raise ValueError(f"Capture group crosses splits or contains mixed labels: {source.group_id}")
            out[source.stream_id] = source
    if not out:
        raise ValueError("No validation or test streams in roster")
    return out


def prediction_paths(directory):
    return [directory / f"h{age:02}.csv.gz" for age in range(1, HORIZON + 1)]


def check_lineage(manifest_path, paths, roster_path, roster):
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    prediction_specs = manifest["predictions"]
    expected_ages = set(range(1, HORIZON + 1))
    if (prediction_specs["columns"] != list(PREDICTION_COLUMNS)
            or set(map(int, prediction_specs["files"])) != expected_ages):
        raise ValueError("Model manifest prediction contract differs from replay")
    roster_digest = sha256(roster_path)
    if roster_digest != manifest["input_artifacts_sha256"]["stream_roster.csv"]:
        raise ValueError("Source roster checksum differs from the model manifest")
    digests = {}
    for age, path in enumerate(paths, 1):
        spec = prediction_specs["files"][str(age)]
        digests[path.name] = sha256(path)
        expected_rows = {partition: sum(max(0, source.observed_seconds - age + 1) for source in roster.values()
                                        if source.partition == partition) for partition in PARTITIONS}
        if (path.name != spec["filename"] or digests[path.name] != spec["sha256"]
                or spec["rows_by_partition"] != expected_rows):
            raise ValueError(f"Prediction lineage or row counts differ for {path.name}")
    return {"model_manifest_sha256": sha256(manifest_path), "input_audit_sha256": manifest["input_audit_sha256"],
            "type_score_semantics": prediction_specs["type_score_semantics"],
            "prediction_sha256": digests, "source_roster_sha256": roster_digest}


def iter_predictions(paths, roster):
    with ExitStack() as stack:
        cursors = {}
        for age, path in enumerate(paths, 1):
            file = stack.enter_context(gzip.open(path, mode="rt", newline="", encoding="utf-8"))
            rows = csv.DictReader(file)
            if rows.fieldnames != list(PREDICTION_COLUMNS):
                raise ValueError(f"Unexpected prediction file columns in {path}")
            cursors[age] = PredictionCursor(rows, age)
        base = cursors[1]
        counts = Counter()
        while base.next is not None:
            key, identity, _ = base.next
            stream, tick = key
            source = roster.get(stream)
            counts[stream] += 1
            if (source is None or tick != counts[stream] or tick > source.observed_seconds
                    or identity != (source.partition, source.group_id, source.label1, source.label2)):
                raise ValueError(f"Unmatched source clock or identity at stream/tick {key}")
            predictions = {age: cursors[age].take(key, identity) for age in range(1, min(tick, HORIZON) + 1)}
            yield source, tick, predictions
        if any(cursor.next is not None for cursor in cursors.values()):
            raise ValueError("Prediction at a longer age has no one-second source clock observation")
        if any(counts[stream] != source.observed_seconds for stream, source in roster.items()):
            raise ValueError("One or more one-second source clocks are truncated or absent")


class StreamReplay:
    def __init__(self, source, trace):
        self.source = source
        self.engines = {"disjoint": VoteEngine(HORIZON), "rolling": VoteEngine(1)}
        self.calls = {method: Counter() for method in self.engines}
        self.completed = {method: [] for method in self.engines}
        self.incomplete = {method: [] for method in self.engines}
        self.baseline = {"fixed1": [], "fixed10": []}
        self.common_ticks = 0
        self.trace = [] if trace else None

    def advance(self, tick, predictions):
        updated = {}
        for method, engine in self.engines.items():
            lanes, interrupted = engine.advance(self.source.stream_id, tick, predictions)
            self.incomplete[method].extend(interrupted)
            for lane in lanes:
                self.calls[method][f"B{lane.age}"] += 1
                if lane.suspect_tick is not None:
                    self.calls[method][f"M{lane.age}"] += 1
                if lane.verdict is not None:
                    self.completed[method].append(lane)
            updated[method] = lanes
        rolling = {lane.start_tick: lane for lane in updated["rolling"]}
        for lane in updated["disjoint"]:
            if lane != rolling.get(lane.start_tick):
                raise AssertionError(f"Matched start diverged at stream {self.source.stream_id}, tick {tick}")
            self.common_ticks += 1
        if self.trace is not None and tick <= 30:
            self.trace.append([asdict(lane) | {"age": lane.age, "verdict": lane.verdict}
                               for lane in updated["rolling"]])
        self.baseline["fixed1"].append((tick, predictions[1].binary))
        if updated["rolling"] and updated["rolling"][0].verdict is not None:
            self.baseline["fixed10"].append((tick, predictions[HORIZON].binary))

    def end(self):
        for method, engine in self.engines.items():
            self.incomplete[method].extend(engine.end(self.source.stream_id))


def gated_candidate(lane, threshold, repeat):
    if (threshold is None or lane.verdict != "attack" or lane.type_score is None
            or lane.type_score < threshold):
        return None
    if repeat and (lane.previous_candidate != lane.type_candidate
                   or lane.previous_score is None or lane.previous_score < threshold):
        return None
    return lane.type_candidate


def confirm_type(lane, policy):
    name = gated_candidate(lane, policy["threshold"], policy["repeat"])
    return name if name in policy["approved_labels"] else None


def assess_type_policy(cases, threshold, repeat):
    groups, families = defaultdict(list), defaultdict(list)
    for source, lane in cases:
        name = gated_candidate(lane, threshold, repeat)
        if name is not None:
            groups[source.group_id].append(source.label2 == name)
            families[name].append(source)
    family_reports = {family: {"precision": mean(source.label2 == family for source in sources),
                               "attack_groups": len({source.group_id for source in sources if source.label1 == "attack"}),
                               "predictions": len(sources)} for family, sources in sorted(families.items())}
    total, correct = sum(map(len, groups.values())), sum(map(sum, groups.values()))
    result = {"threshold": threshold, "repeat": repeat, "type_correct": correct, "type_predictions": total,
              "type_precision": ratio(correct, total),
              "type_group_balanced_precision": mean(map(mean, groups.values())) if groups else None,
              "type_metrics_by_predicted_label": family_reports}
    return result | {"passes": type_gate(result)}


def choose_type_policy(runs):
    cases = [(run.source, lane) for run in runs if run.source.partition == "validation"
             for lane in run.completed["disjoint"]]
    trials = [assess_type_policy(cases, threshold, repeat)
              for threshold, repeat in product(TYPE_SCORES, (False, True))]
    candidates = [trial for trial in trials if trial["passes"]]
    selected = max(candidates, key=lambda v: (v["type_correct"], v["type_group_balanced_precision"],
                                               v["type_precision"], -v["repeat"], v["threshold"])) if candidates else {}
    return {"threshold": selected.get("threshold"), "repeat": selected.get("repeat", False),
            "approved_labels": sorted(selected.get("type_metrics_by_predicted_label", {})),
            "selection_cohort": "validation partition, complete disjoint lanes at common starts",
            "minimum_precision": TYPE_PRECISION_TARGET, "minimum_attack_groups": MIN_TYPE_ATTACK_GROUPS,
            "validation_complete_lanes": len(cases),
            "validation_complete_lanes_by_family": dict(Counter(source.label2 for source, _ in cases)),
            "validation_capture_groups": len({source.group_id for source, _ in cases}), "trials": trials}


def ratio(numerator, denominator):
    return numerator / denominator if denominator else None


def method_summary(run, method, policy):
    counts = Counter()
    candidates, named = Counter(), Counter()
    truth = run.source.label2
    if method in run.engines:
        lane_ends = run.completed[method]
        incomplete = run.incomplete[method]
        all_lanes = [*lane_ends, *incomplete]
        suspect = min((lane.suspect_tick for lane in all_lanes if lane.suspect_tick is not None), default=None)
        decision = min((lane.tick for lane in lane_ends if lane.verdict == "attack"), default=None)
        for lane in lane_ends:
            counts[lane.verdict] += 1
            if lane.verdict == "attack" and lane.type_candidate is not None:
                candidates[lane.type_candidate] += 1
            name = confirm_type(lane, policy)
            if name is not None:
                named[name] += 1
        calls = run.calls[method]
    else:
        calls = Counter({"B1" if method == "fixed1" else "B10": len(run.baseline[method])})
        counts.update(verdict for _, verdict in run.baseline[method])
        decision = min((tick for tick, verdict in run.baseline[method] if verdict == "attack"), default=None)
        suspect = decision
        incomplete = []
        all_lanes = run.baseline[method]
    return asdict(run.source) | {"clock_eligible": bool(run.completed["disjoint"]), "first_suspect": suspect,
                                "first_attack_decision": decision, "started": len(all_lanes),
                                "completed": sum(counts.values()), "incomplete": len(incomplete),
                                "benign": counts["benign"], "attack": counts["attack"], "tie": counts["tie"],
                                "type_candidates": dict(candidates), "type_candidate_correct": candidates[truth],
                                "confirmed_types": dict(named), "confirmed_type_correct": named[truth],
                                "calls": calls}


def latency(rows, field, label1):
    cohort = [row for row in rows if row["label1"] == label1]
    times = [row[field] for row in cohort if row[field] is not None]
    return {"observations": len(cohort), "events": len(times), "right_censored_without_event": len(cohort)-len(times),
            "event_fraction": ratio(len(times), len(cohort)), "event_min_seconds": min(times, default=None),
            "event_median_seconds": median(times) if times else None,
            "event_p95_seconds": quantiles(times, n=20, method="inclusive")[-1] if len(times) > 1 else next(iter(times), None),
            "event_max_seconds": max(times, default=None)}


def decision_rates(rows):
    attack = [row for row in rows if row["label1"] == "attack"]
    benign = [row for row in rows if row["label1"] == "benign"]
    detections = sum(bool(row["attack"]) for row in attack)
    alerts = sum(bool(row["attack"]) for row in benign)
    return {"observations": len(rows), "attack_observations": len(attack), "attack_detected": detections,
            "attack_missed_by_end": len(attack) - detections, "attack_detection_rate": ratio(detections, len(attack)),
            "benign_observations": len(benign), "false_alerts": alerts, "false_alert_rate": ratio(alerts, len(benign))}


def identity_summary(rows, by):
    # Report a device separately in attack- and benign-labeled contexts if both are present.
    units = defaultdict(list)
    for row in rows:
        units[row[by], row["label1"]].append(row)
    values = [{"label1": label, "attack": any(row["attack"] for row in streams)}
              for (_, label), streams in units.items()]
    return decision_rates(values) | {"distinct_ids": len({row[by] for row in rows})}


def lane_summary(rows):
    stats = {key: sum(row[key] for row in rows) for key in ("started", "completed", "incomplete", "benign", "attack", "tie")}
    return stats | {"attack_verdict_rate": ratio(stats["attack"], stats["completed"]),
                    "tie_rate": ratio(stats["tie"], stats["completed"])}


def type_summary(rows, field, correct_key):
    predicted = Counter()
    for row in rows:
        predicted.update(row[field])
    predictions, correct = sum(predicted.values()), sum(row[correct_key] for row in rows)
    return {"count": predictions, "correct_capture_labels": correct, "precision_against_capture_label": ratio(correct, predictions),
            "by_predicted_family": {family: {"count": predicted[family],
                                             "correct": sum(row[field].get(family, 0) for row in rows if row["label2"] == family)}
                                    for family in sorted(ATTACK_TYPES)}}


def exposure(rows, calls, method):
    seconds = sum(row["observed_seconds"] for row in rows)
    binary = sum(calls[f"B{age}"] for age in range(1, HORIZON + 1))
    typed = sum(calls[f"M{age}"] for age in range(1, HORIZON + 1))
    benign_seconds = sum(row["observed_seconds"] for row in rows if row["label1"] == "benign")
    false_decisions = sum(row["attack"] for row in rows if row["label1"] == "benign")
    return {"observed_device_seconds": seconds,
            "benign_device_seconds": benign_seconds, "benign_attack_verdicts": false_decisions,
            "benign_attack_verdicts_per_1000_device_seconds": ratio(false_decisions * 1000, benign_seconds),
            "binary_calls": binary, "type_calls": typed, "total_calls": binary + typed,
            "binary_calls_per_device_second": ratio(binary, seconds), "type_calls_per_device_second": ratio(typed, seconds),
            "calls_by_model": {f"{name}{age}": calls[f"{name}{age}"] for name in ("B", "M")
                               for age in range(1, HORIZON + 1)},
            "always_type_calls_counterfactual": binary if method in ("disjoint", "rolling") else None,
            "type_calls_saved_by_suspect_gate": binary - typed if method in ("disjoint", "rolling") else None}


def compare_method(rows, method):
    eligible = [row for row in rows if row["clock_eligible"]]
    calls = Counter()
    eligible_calls = Counter()
    for row in rows:
        calls.update(row["calls"])
        if row["clock_eligible"]:
            eligible_calls.update(row["calls"])
    first_fields = ("first_suspect", "first_attack_decision")
    lanes = lane_summary(rows)
    lanes["by_truth"] = {label: lane_summary([row for row in rows if row["label1"] == label])
                         for label in ("attack", "benign")}
    families = {}
    for label in sorted(ATTACK_TYPES):
        family = [row for row in eligible if row["label2"] == label]
        families[label] = decision_rates(family) | {
            "lanes": lane_summary(family),
            "observed_captures": len({row["group_id"] for row in family}),
            **{field: latency(family, field, "attack") for field in first_fields},
        }
    return {"lanes": lanes,
            "exposure": exposure(rows, calls, method), "eligible_clock_exposure": exposure(eligible, eligible_calls, method),
            "stream": decision_rates(eligible), "all_recorded_streams": decision_rates(rows),
            "device": identity_summary(eligible, "device_mac"), "capture": identity_summary(eligible, "group_id"),
            **{field: {label: latency(eligible, field, label) for label in ("attack", "benign")} for field in first_fields},
            "all_recorded_stream_latency": {field: {label: latency(rows, field, label) for label in ("attack", "benign")}
                                            for field in first_fields},
            "families": families,
            "final_attack_type_candidates": type_summary(rows, "type_candidates", "type_candidate_correct"),
            "confirmed_attack_types": type_summary(rows, "confirmed_types", "confirmed_type_correct"),
            "attack_verdicts_with_type_unconfirmed": sum(row["attack"] - sum(row["confirmed_types"].values()) for row in rows)
            if method in ("disjoint", "rolling") else None}


def paired_outcomes(eligible, label1):
    pair = Counter((bool(a["attack"]), bool(b["attack"])) for a, b in eligible if a["label1"] == label1)
    return {"observations": sum(pair.values()), "both": pair[(True, True)], "disjoint_only": pair[(True, False)],
            "rolling_only": pair[(False, True)], "neither": pair[(False, False)]}


def paired_latency(eligible, field, label1):
    earlier = []
    same = 0
    for before, after in eligible:
        if before["label1"] != label1 or before[field] is None:
            continue
        if after[field] is None or before[field] < after[field]:
            raise AssertionError("An event on a matching base lane was missing or late in rolling replay")
        gain = before[field] - after[field]
        if gain:
            earlier.append(gain)
        else:
            same += 1
    return {"shared_events": same + len(earlier), "same_tick": same, "earlier_with_rolling": len(earlier),
            "earlier_only_median_seconds_saved": median(earlier) if earlier else None,
            "earlier_only_max_seconds_saved": max(earlier, default=None)}


def checkpoints(by_method):
    out = []
    for tick in (1, 3, 5, 10, 15, 20, 30, 60):
        result = {}
        for method, rows in by_method.items():
            cohorts = {label: [row for row in rows if row["clock_eligible"] and row["label1"] == label
                               and row["observed_seconds"] >= tick] for label in ("attack", "benign")}
            result[method] = {label: {"observations": len(cohort),
                                    **{field: sum(row[field] is not None and row[field] <= tick for row in cohort)
                                       for field in ("first_suspect", "first_attack_decision")}}
                              for label, cohort in cohorts.items()}
        out.append({"seconds_from_stream_start": tick, "methods": result})
    return out


def select_timeline_sources(roster):
    eligible = sorted((source for source in roster.values() if source.partition == "test" and source.observed_seconds >= 30),
                      key=lambda source: source.stream_id)
    tracks = []
    for source in [s for s in eligible if s.label1 == "benign"] + [s for s in eligible if s.label1 == "attack"]:
        if source.device_mac not in {s.device_mac for s in tracks} and source.label2 not in {s.label2 for s in tracks}:
            tracks.append(source)
        if len(tracks) == 3:
            break
    return [source.stream_id for source in tracks]


def timeline_track(run, policy):
    source = run.source
    start = datetime.fromisoformat(source.start_utc)
    ticks = []
    for tick, active_lanes in enumerate(run.trace, 1):
        lanes = []
        for row in active_lanes:
            lane = Lane(**{key: value for key, value in row.items() if key not in {"age", "verdict"}})
            lanes.append({key: value for key, value in row.items() if key not in {"tick", "previous_candidate", "previous_score"}}
                         | {"confirmed_type": confirm_type(lane, policy)})
        ticks.append({"tick": tick, "end_utc": (start + timedelta(seconds=tick)).isoformat(), "lanes": lanes})
    return {"source": asdict(source), "ticks": ticks}


def run_experiment(predictions, roster_path, manifest_path, output):
    roster = read_roster(roster_path)
    selected = select_timeline_sources(roster)
    paths = prediction_paths(predictions)
    lineage = check_lineage(manifest_path, paths, roster_path, roster)
    runs = []
    run = None
    for source, tick, values in iter_predictions(paths, roster):
        if run is None or run.source.stream_id != source.stream_id:
            if run is not None:
                run.end()
            run = StreamReplay(source, source.stream_id in selected)
            runs.append(run)
        run.advance(tick, values)
    run.end()
    policy = choose_type_policy(runs)
    evaluated, all_rows = {}, []
    for partition in PARTITIONS:
        members = [run for run in runs if run.source.partition == partition]
        by_method = {method: [method_summary(run, method, policy) for run in members] for method in METHODS}
        paired = [(a, b) for a, b in zip(by_method["disjoint"], by_method["rolling"], strict=True) if a["clock_eligible"]]
        evaluated[partition] = {method: compare_method(rows, method) for method, rows in by_method.items()}
        evaluated[partition].update({"common_start_equality": {
            "all_lane_ticks_equal": True, "compared_lane_ticks": sum(run.common_ticks for run in members),
            "compared_complete_lanes": sum(len(run.completed["disjoint"]) for run in members),
            "compared_incomplete_lanes": sum(len(run.incomplete["disjoint"]) for run in members)},
            "paired_stream_attack_verdicts": {label: paired_outcomes(paired, label) for label in ("attack", "benign")},
            "paired_stream_latency": {field: {label: paired_latency(paired, field, label) for label in ("attack", "benign")}
                                      for field in ("first_suspect", "first_attack_decision")},
            "clock_checkpoints": checkpoints(by_method)})
        all_rows.extend(dict(row, method=method) for method, rows in by_method.items() for row in rows)
    report = {"horizon_seconds": HORIZON, "type_policy": policy,
              "lineage": lineage,
              "definitions": {
                  "truth": "Labels identify recorded capture context. Precise packet attack onset is unavailable.",
                  "time": "Tick t is the end of the t-th observed second after the stream start. Prediction age h ends at t and starts at t-h+1.",
                  "disjoint": "Start at ticks 1, 11, 21, etc. within each contiguous source segment. Close with vote 10.",
                  "rolling": "Start at each observed tick. Every lane votes independently and closes with vote 10.",
                  "fixed1": "B1 alone at every observed second; no M inference; suspect and decision coincide.",
                  "fixed10": "B10 alone at every completed rolling window; no M inference; suspect and decision coincide.",
                  "vote": "Six or more attack votes confirms binary attack; 5 is a tie; four or fewer is benign.",
                  "type": "First attack vote enables M immediately and through each remaining lane tick. A type name can be confirmed only after terminal binary attack and a passing validation rule.",
                  "incomplete": "Incomplete lanes have no verdict. They can contribute observed suspect events and logical calls.",
                  "matched_clock": "Primary stream, device, capture and latency rates use the same streams with a full ten-second lane for both methods. Full recorded exposure and all-stream rates are also reported. At each checkpoint both methods use streams observed through that checkpoint.",
                  "device": "A device can count once per truth context, benign and attack, across the eligible records. An alert means at least one positive decision in that context.",
                  "capture": "Estimated capture groups on the same eligible exposure; one or more positive decisions marks a group positive.",
                  "calls": "Logical model calls at replay cadence; input predictions were computed offline. The always-type counterfactual counts one M per B invocation.",
                  "latency": "Seconds from the recorded stream start. Event quantiles use observed events and non-events are reported as right-censored at the end of available data.",
              }, "evaluation": evaluated}
    traced = {run.source.stream_id: run for run in runs if run.trace is not None}
    timeline = {"method": "rolling", "horizon_seconds": HORIZON, "timeline_seconds": 30,
                "alignment": "Independent real source recordings aligned by elapsed observation time for illustration.",
                "tracks": [timeline_track(traced[stream], policy) for stream in selected]}
    output.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output) as directory:
        temp = Path(directory)
        for filename, payload in (("comparison.json", report), ("timeline.json", timeline)):
            (temp / filename).write_text(json.dumps(payload, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")
        with (temp / "stream_outcomes.csv").open("w", newline="", encoding="utf-8") as file:
            fields = [key for key in all_rows[0] if key not in {"calls", "type_candidates", "confirmed_types"}]
            fields.extend(("binary_calls", "type_calls", "type_candidates", "confirmed_types"))
            writer = csv.DictWriter(file, fields)
            writer.writeheader()
            for row in all_rows:
                row = row.copy()
                calls = row.pop("calls")
                row["binary_calls"] = sum(value for key, value in calls.items() if key.startswith("B"))
                row["type_calls"] = sum(value for key, value in calls.items() if key.startswith("M"))
                for key in ("type_candidates", "confirmed_types"):
                    row[key] = json.dumps(row[key], sort_keys=True)
                writer.writerow(row)
        for artifact in temp.iterdir():
            artifact.replace(output / artifact.name)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--predictions", type=Path, default=Path("results/continuous/predictions"))
    parser.add_argument("--roster", type=Path, default=Path("results/continuous/input/stream_roster.csv"))
    parser.add_argument("--model-manifest", type=Path, default=Path("results/continuous/models/model_manifest.json"))
    parser.add_argument("--output", type=Path, default=Path("results/continuous/replay"))
    args = parser.parse_args()
    report = run_experiment(args.predictions, args.roster, args.model_manifest, args.output)
    test = report["evaluation"]["test"]
    print(json.dumps({"type_policy": {key: report["type_policy"][key] for key in ("threshold", "repeat", "approved_labels")},
                      "test_streams": {method: test[method]["stream"] for method in METHODS}}, indent=2))


if __name__ == "__main__":
    main()
