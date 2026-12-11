"""Run the DataSense two-device state machine against existing aggregate rows."""

import argparse
import csv
import json
import math
from collections import Counter
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Generic, TypeVar


DEFAULT_CSV = Path("중간팀플 재사용 자료/combined_dataset.csv")
DEFAULT_RESULT = Path("results/preaggregated_replay.json")
SECONDS = range(1, 6)
TYPE_THRESHOLD = 0.85
ATTACK_RUN_THRESHOLD = 2
ReplayInput = TypeVar("ReplayInput")


@dataclass(frozen=True)
class SourceKey:
    mac: str
    start: datetime


@dataclass(frozen=True)
class Features:
    packets: int
    mean_payload_bytes: float
    log_messages: int


@dataclass(frozen=True)
class SourceWindow:
    row_number: int
    features: Features


@dataclass
class SourceSeries:
    device_name: str
    label1: str
    label2: str
    windows: dict[int, SourceWindow] = field(default_factory=dict)
    capture_label: str = ""


def select_sources(path: Path) -> dict[str, tuple[SourceKey, SourceSeries]]:
    """Select the earliest complete benign series and DoS on a different MAC."""
    columns = (
        "device_mac",
        "timestamp_start",
        "timestamp_end",
        "device_name",
        "label1",
        "label2",
        "label_full",
        "network_packets_all_count",
        "network_payload-length_avg",
        "log_messages_count",
    )
    widths = {timedelta(seconds=second): second for second in SECONDS}
    groups: dict[SourceKey, SourceSeries] = {}
    ambiguous: set[SourceKey] = set()
    csv.field_size_limit(2**31 - 1)
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream)
        header = next(reader, [])
        missing_columns = set(columns).difference(header)
        if missing_columns:
            raise ValueError(f"CSV is missing columns: {', '.join(sorted(missing_columns))}")
        indices = [header.index(column) for column in columns]
        for row_number, row in enumerate(reader, start=2):
            if len(row) != len(header):
                raise ValueError(f"CSV record {row_number} does not match the header width")
            mac, start, end, device, label1, label2, capture_label, packets, payload, logs = (
                row[index] for index in indices
            )
            mac = mac.strip().lower()
            if not mac:
                continue
            start_time = datetime.fromisoformat(start)
            end_time = datetime.fromisoformat(end)
            if start_time.utcoffset() is None or end_time.utcoffset() is None:
                raise ValueError(f"CSV record {row_number} is missing a timestamp offset")
            second = widths.get(end_time - start_time)
            if second is None:
                continue
            key = SourceKey(mac, start_time.astimezone(timezone.utc))
            series = groups.get(key)
            if series is None:
                series = groups[key] = SourceSeries(device, label1, label2, capture_label=capture_label)
            if second in series.windows or (series.device_name, series.label1, series.label2, series.capture_label) != (
                device, label1, label2, capture_label
            ):
                ambiguous.add(key)
                continue
            features = Features(int(packets), float(payload), int(logs))
            series.windows[second] = SourceWindow(row_number, features)

    complete = [
        (key, series)
        for key, series in groups.items()
        if key not in ambiguous and series.windows.keys() == set(SECONDS)
    ]
    complete.sort(key=lambda item: (item[0].start, item[1].device_name, item[0].mac))
    benign = next(
        (item for item in complete if (item[1].label1, item[1].label2) == ("benign", "benign")),
        None,
    )
    if benign is None:
        raise ValueError("No complete benign 1–5 second series")
    attack = next(
        (
            item for item in complete
            if (item[1].label1, item[1].label2) == ("attack", "dos")
            and item[0].mac != benign[0].mac
        ),
        None,
    )
    if attack is None:
        raise ValueError("No complete DoS 1–5 second series on a different MAC")
    return {"device-a": benign, "device-b": attack}


@dataclass(frozen=True)
class TypeCandidate:
    label: str
    score: float


@dataclass(frozen=True)
class Step:
    relative_second: int
    status: str
    binary: str | None
    attack_run: int
    first_suspect_second: int | None
    first_confirm_second: int | None
    type_candidate: TypeCandidate | None
    confirmed_type: str | None
    closed: bool
    close_reason: str | None


@dataclass
class DeviceState:
    attack_run: int = 0
    first_suspect: int | None = None
    first_confirm: int | None = None
    closed: bool = False
    steps: dict[int, Step] = field(default_factory=dict)


class Replay(Generic[ReplayInput]):
    def __init__(
        self,
        binary_predict: Callable[[SourceKey, int, ReplayInput], str],
        type_predict: Callable[[SourceKey, int, ReplayInput], TypeCandidate],
        *,
        attack_run_threshold: int = ATTACK_RUN_THRESHOLD,
        type_score_threshold: float | None = TYPE_THRESHOLD,
        require_type_repeat: bool = False,
    ) -> None:
        if attack_run_threshold not in SECONDS:
            raise ValueError("Attack run threshold must be between 1 and 5")
        if type_score_threshold is not None and not 0 <= type_score_threshold <= 1:
            raise ValueError("Type score threshold must be between zero and one")
        self.binary_predict = binary_predict
        self.type_predict = type_predict
        self.attack_run_threshold = attack_run_threshold
        self.type_score_threshold = type_score_threshold
        self.require_type_repeat = require_type_repeat
        self.states: dict[SourceKey, DeviceState] = {}

    def on_tick(self, key: SourceKey, second: int, features: ReplayInput | None,
                *, observation_ended: bool = False) -> Step | None:
        if second not in SECONDS:
            raise ValueError("Relative second must be between 1 and 5")
        state = self.states.setdefault(key, DeviceState())
        if second in state.steps:
            return state.steps[second]
        if state.closed:
            return None
        if features is None or second != len(state.steps) + 1:
            return self._record(state, second, close_reason="capture_gap")

        binary = self.binary_predict(key, second, features)
        if binary not in {"benign", "attack"}:
            raise ValueError(f"Unrecognized binary output: {binary}")
        candidate = None
        if second >= 2 and (state.first_suspect is not None or binary == "attack"):
            candidate = self.type_predict(key, second, features)
            if not candidate.label or not math.isfinite(candidate.score) or not 0 <= candidate.score <= 1:
                raise ValueError("Invalid type candidate")

        if binary == "attack":
            state.attack_run += 1
            if state.first_suspect is None:
                state.first_suspect = second
            if state.attack_run >= self.attack_run_threshold and state.first_confirm is None:
                state.first_confirm = second
        else:
            state.attack_run = 0

        close_reason = None
        if (
            candidate is not None
            and binary == "attack"
            and state.first_confirm is not None
            and self._type_confirmed(state.steps.get(second - 1), candidate)
        ):
            close_reason = "type_confirmed"
        elif second == 3 and state.first_suspect is None:
            close_reason = "three_benign"
        elif second == 5:
            close_reason = "observation_limit"
        elif observation_ended:
            close_reason = "observation_cutoff"
        return self._record(state, second, binary, candidate, close_reason)

    def _type_confirmed(self, previous: Step | None, candidate: TypeCandidate) -> bool:
        threshold = self.type_score_threshold
        if threshold is None or candidate.score < threshold:
            return False
        if not self.require_type_repeat:
            return True
        return (
            previous is not None and previous.binary == "attack"
            and previous.type_candidate is not None
            and previous.type_candidate.label == candidate.label
            and previous.type_candidate.score >= threshold
        )

    @staticmethod
    def _record(
        state: DeviceState,
        second: int,
        binary: str | None = None,
        candidate: TypeCandidate | None = None,
        close_reason: str | None = None,
    ) -> Step:
        confirmed_type = None
        if close_reason == "type_confirmed" and candidate is not None:
            status = "TYPE_CONFIRMED"
            confirmed_type = candidate.label
        elif close_reason == "three_benign":
            status = "BENIGN"
        elif state.first_confirm is not None:
            status = "ATTACK_CONFIRMED"
        elif close_reason is not None:
            status = "UNDETERMINED"
        elif state.first_suspect is not None:
            status = "ATTACK_SUSPECTED"
        else:
            status = "BENIGN_CANDIDATE"

        state.closed = close_reason is not None
        step = Step(
            relative_second=second,
            status=status,
            binary=binary,
            attack_run=state.attack_run,
            first_suspect_second=state.first_suspect,
            first_confirm_second=state.first_confirm,
            type_candidate=candidate,
            confirmed_type=confirmed_type,
            closed=state.closed,
            close_reason=close_reason,
        )
        state.steps[second] = step
        return step


# The scripts are scenario inputs keyed by replay alias.
SCRIPTED_BINARY = {"device-a": ("benign",) * 5, "device-b": ("attack",) * 5}
SCRIPTED_DOS_SCORES = {2: 0.64, 3: 0.75, 4: 0.83, 5: 0.90}


def replay_sources(sources: dict[str, tuple[SourceKey, SourceSeries]]) -> dict:
    aliases = {key: alias for alias, (key, _) in sources.items()}
    calls = {alias: Counter({"binary": 0, "type": 0}) for alias in sources}

    def binary(key: SourceKey, second: int, features: Features) -> str:
        calls[aliases[key]]["binary"] += 1
        return SCRIPTED_BINARY[aliases[key]][second - 1]

    def attack_type(key: SourceKey, second: int, features: Features) -> TypeCandidate:
        calls[aliases[key]]["type"] += 1
        if aliases[key] != "device-b":
            raise RuntimeError("Unexpected type call for device-a")
        return TypeCandidate("dos", SCRIPTED_DOS_SCORES[second])

    engine = Replay(binary, attack_type)
    for second in SECONDS:
        for key, series in sources.values():
            engine.on_tick(key, second, series.windows[second].features)
    return {
        alias: {"states": list(engine.states[key].steps.values()), "calls": dict(calls[alias])}
        for alias, (key, _) in sources.items()
    }


def build_report(path: Path) -> dict:
    sources = select_sources(path)
    shared = replay_sources(sources)
    single_match = {
        alias: shared[alias] == replay_sources({alias: source})[alias]
        for alias, source in sources.items()
    }
    expected = {
        "device-a": (
            ["BENIGN_CANDIDATE", "BENIGN_CANDIDATE", "BENIGN"],
            {"binary": 3, "type": 0},
        ),
        "device-b": (
            [
                "ATTACK_SUSPECTED",
                "ATTACK_CONFIRMED",
                "ATTACK_CONFIRMED",
                "ATTACK_CONFIRMED",
                "TYPE_CONFIRMED",
            ],
            {"binary": 5, "type": 4},
        ),
    }
    expected_match = {
        alias: [step.status for step in outcome["states"]] == expected[alias][0]
        and outcome["calls"] == expected[alias][1]
        for alias, outcome in shared.items()
    }
    if not all(single_match.values()) or not all(expected_match.values()):
        raise RuntimeError("Replay outcomes differ from standalone or expected results")
    return {
        "mode": "preaggregated_offline",
        "timing": "shared_relative_seconds_from_each_source_start",
        "relative_seconds": list(SECONDS),
        "classifier": {
            "mode": "scripted",
            "consecutive_attack_for_confirmation": ATTACK_RUN_THRESHOLD,
            "type_score_threshold": TYPE_THRESHOLD,
        },
        "feature_mapping": {
            "packets": "network_packets_all_count",
            "mean_payload_bytes": "network_payload-length_avg",
            "log_messages": "log_messages_count",
        },
        "checks": {
            "standalone_matches_shared": single_match,
            "expected_path_and_call_counts": expected_match,
        },
        "devices": {
            alias: {
                "source": {
                    "csv": str(path),
                    "device_name": series.device_name,
                    "timestamp_start_utc": key.start.isoformat(),
                    "windows": {
                        second: asdict(window)
                        for second, window in sorted(series.windows.items())
                    },
                },
                "evaluation_labels": {"label1": series.label1, "label2": series.label2},
                "state_history": [asdict(step) for step in shared[alias]["states"]],
                "classifier_calls": shared[alias]["calls"],
            }
            for alias, (key, series) in sources.items()
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", type=Path, default=DEFAULT_CSV)
    parser.add_argument("--output", type=Path, default=DEFAULT_RESULT)
    args = parser.parse_args()
    try:
        report = build_report(args.csv)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
            encoding="utf-8",
        )
    except (csv.Error, OSError, ValueError, RuntimeError) as error:
        parser.exit(1, f"{error}\n")
    print(f"Replay checks passed. Wrote {args.output}")


if __name__ == "__main__":
    main()
