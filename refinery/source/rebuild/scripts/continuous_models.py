"""Train and score DataSense models on reconstructed sliding windows."""

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import gzip
from importlib.metadata import version
import json
from pathlib import Path
import platform
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd
from sklearn.impute import SimpleImputer
from sklearn.metrics import f1_score
from sklearn.pipeline import Pipeline
from sklearn.tree import DecisionTreeClassifier
from threadpoolctl import threadpool_limits

from scripts import continuous_inputs
from scripts.build_splits import EXTENDED_WINDOWS, PARTITIONS, sha256
from scripts.datasense_models import (
    ATTACK_CLASSES,
    MIN_SAMPLES_LEAF,
    NON_FEATURES,
    RANDOM_STATE,
    SCORE_SEMANTICS,
    _metrics,
    _partition_frames,
    _save_verified,
)
from scripts.train_models import DEPENDENCIES


DEFAULT_INPUT = continuous_inputs.DEFAULT_OUTPUT
DEFAULT_OUTPUT = Path("results/continuous")
WINDOW_KEYS = continuous_inputs.META_COLUMNS
PREDICTION_COLUMNS = (*WINDOW_KEYS, "binary", "type_candidate", "type_score")
CONFIGURATIONS = (
    {"max_depth": 6, "class_weight": None},
    {"max_depth": 6, "class_weight": "balanced"},
    {"max_depth": 14, "class_weight": None},
    {"max_depth": 14, "class_weight": "balanced"},
)


def checked_input_lineage(input_dir: Path) -> dict:
    audit_path = input_dir / "audit.json"
    audit = json.loads(audit_path.read_text(encoding="utf-8"))
    expected = set(continuous_inputs.INPUT_FILES)
    artifacts = audit["artifacts_sha256"]
    if not expected.issubset(artifacts):
        raise ValueError(f"Input audit is missing hashes for {sorted(expected - artifacts.keys())}")
    for filename, digest in artifacts.items():
        if Path(filename).name != filename or sha256(input_dir / filename) != digest:
            raise ValueError(f"Input artifact checksum mismatch: {filename}")
    return {
        "source": audit["source"],
        "input_audit_sha256": sha256(audit_path),
        "input_artifacts_sha256": artifacts,
    }


def _check_windows(windows: pd.DataFrame, width: int, features: list[str]) -> None:
    if not features or len(set(features)) != len(features) or (NON_FEATURES | set(WINDOW_KEYS)).intersection(features):
        raise ValueError("Invalid feature columns for continuous training")
    if list(windows.columns) != [*WINDOW_KEYS, *features]:
        raise ValueError(f"Unexpected columns for {width}-second windows")
    keys = pd.MultiIndex.from_frame(windows[["stream_id", "tick"]])
    if not keys.is_unique or not keys.is_monotonic_increasing:
        raise ValueError(f"Unordered or duplicate {width}-second window keys")
    if set(windows["partition"]) != set(PARTITIONS) or windows[list(WINDOW_KEYS)].isna().any().any():
        raise ValueError(f"Invalid keys or missing partitions for {width}-second windows")
    first_ticks = windows.groupby("stream_id", sort=False)["tick"].first()
    tick_steps = windows.groupby("stream_id", sort=False)["tick"].diff().dropna()
    if not first_ticks.eq(width).all() or not tick_steps.eq(1).all():
        raise ValueError(f"Non-contiguous {width}-second window ticks")
    for column in ("stream_id", "group_id"):
        if windows.groupby(column, sort=False)["partition"].nunique().gt(1).any():
            raise ValueError(f"{column} spans multiple partitions")
    benign = windows["label1"].eq("benign") & windows["label2"].eq("benign")
    attack = windows["label1"].eq("attack") & windows["label2"].isin(ATTACK_CLASSES)
    if not (benign | attack).all():
        raise ValueError(f"Inconsistent labels for {width}-second windows")


def _fit_model(
    model_id: str,
    width: int,
    features: list[str],
    partitions: dict[str, pd.DataFrame],
    held_out: pd.DataFrame,
    model_dir: Path,
    *,
    include_benign_type: bool = False,
) -> tuple[Pipeline, dict, dict]:
    target, classes, frames, partition_counts = _partition_frames(model_id, partitions, include_benign_type=include_benign_type)
    train, validation, test = (frames[partition] for partition in PARTITIONS)
    imputer = SimpleImputer(strategy="median")
    x_train = imputer.fit_transform(train[features])
    if not np.isfinite(imputer.statistics_).all():
        raise ValueError(f"No finite training observations for one or more {model_id} features")
    x_validation = imputer.transform(validation[features])

    candidates = []
    best_rank = None
    for option in CONFIGURATIONS:
        config = {**option, "min_samples_leaf": MIN_SAMPLES_LEAF, "random_state": RANDOM_STATE}
        tree = DecisionTreeClassifier(**config).fit(x_train, train[target])
        predictions = tree.predict(x_validation)
        macro_f1 = float(f1_score(
            validation[target], predictions, labels=classes, average="macro", zero_division=0,
        ))
        candidates.append({**config, "validation_macro_f1": macro_f1})
        rank = (-macro_f1, config["max_depth"], config["class_weight"] is not None)
        if best_rank is None or rank < best_rank:
            best_rank = rank
            best_config = config
            best_tree = tree
            best_validation_predictions = predictions

    pipeline = Pipeline([("imputer", imputer), ("tree", best_tree)])
    if tuple(pipeline.classes_) != classes:
        raise ValueError(f"Unexpected class order for {model_id}: {pipeline.classes_}")
    test_predictions = pipeline.predict(test[features])
    is_binary = target == "label1"
    evaluation = {
        "id": model_id,
        "width_seconds": width,
        "partitions": {
            partition: {
                **partition_counts[partition],
                "support": {label: int(frames[partition][target].eq(label).sum()) for label in classes},
            }
            for partition in PARTITIONS
        },
        "candidates": candidates,
        "validation": _metrics(
            validation[target], best_validation_predictions, classes,
            validation["label2"] if is_binary else None,
        ),
        "test": _metrics(test[target], test_predictions, classes, test["label2"] if is_binary else None),
    }
    path = model_dir / f"{model_id}.joblib"
    held_out_features = held_out[features]
    digest = _save_verified(pipeline, path, held_out_features, pipeline.predict(held_out_features))
    spec = {
        "id": model_id,
        "width_seconds": width,
        "target": target,
        "filename": path.name,
        "sha256": digest,
        "features": features,
        "classes": list(classes),
        "selected_config": best_config,
        "imputer_medians": dict(zip(features, map(float, imputer.statistics_), strict=True)),
        "tree": {"depth": int(best_tree.get_depth()), "leaves": int(best_tree.get_n_leaves())},
        "score_semantics": SCORE_SEMANTICS,
        "reload_verified_rows": len(held_out),
    }
    return pipeline, spec, evaluation


def _train_width(width: int, input_dir: Path, model_dir: Path, prediction_dir: Path) -> tuple:
    windows = continuous_inputs.load_width(width, directory=input_dir)
    features = list(continuous_inputs.FEATURES)
    _check_windows(windows, width, features)
    windows[features] = windows[features].astype(np.float32).replace([np.inf, -np.inf], np.nan)
    partitions = {name: part for name, part in windows.groupby("partition", sort=False)}
    held_out = windows.loc[windows["partition"].isin(("validation", "test"))]
    specs, evaluations = {}, {}
    binary, type_model = f"B{width}", f"M{width}"
    predictors = {}
    for model_id in (binary, type_model):
        predictors[model_id], specs[model_id], evaluations[model_id] = _fit_model(
            model_id, width, features, partitions, held_out, model_dir,
        )

    held_out_features = held_out[features]
    probabilities = predictors[type_model].predict_proba(held_out_features)
    candidates = probabilities.argmax(axis=1)
    predictions = held_out[list(WINDOW_KEYS)].assign(
        binary=predictors[binary].predict(held_out_features),
        type_candidate=predictors[type_model].classes_[candidates],
        type_score=probabilities[np.arange(len(candidates)), candidates],
    )
    cache_file = prediction_dir / f"h{width:02}.csv.gz"
    with cache_file.open("wb") as raw:
        with gzip.GzipFile(filename="", fileobj=raw, mode="wb", compresslevel=3, mtime=0) as compressed:
            predictions.to_csv(compressed, columns=PREDICTION_COLUMNS, index=False)
    restored = pd.read_csv(cache_file)
    keys_and_labels = list(PREDICTION_COLUMNS[:-1])
    if (
        not np.array_equal(restored[keys_and_labels], predictions[keys_and_labels])
        or not np.array_equal(restored["type_score"], predictions["type_score"])
    ):
        raise ValueError(f"Prediction cache round-trip mismatch: {cache_file.name}")
    cache = {
        "filename": cache_file.name,
        "sha256": sha256(cache_file),
        "rows_by_partition": {name: len(partitions[name]) for name in ("validation", "test")},
    }
    return specs, evaluations, cache


def train_all(input_dir: Path, output_dir: Path, jobs: int) -> None:
    lineage = checked_input_lineage(input_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    model_dir = output_dir / "models"
    prediction_dir = output_dir / "predictions"
    ids = [f"{prefix}{width}" for width in EXTENDED_WINDOWS for prefix in ("B", "M")]
    specs, evaluations, caches = {}, {}, {}

    with TemporaryDirectory(prefix=".continuous-models-", dir=output_dir) as temp_dir:
        staging = Path(temp_dir)
        with threadpool_limits(limits=1), ThreadPoolExecutor(max_workers=jobs) as pool:
            futures = {
                pool.submit(_train_width, width, input_dir, staging, staging): width
                for width in EXTENDED_WINDOWS
            }
            for future in as_completed(futures):
                width = futures[future]
                models, scores, caches[width] = future.result()
                specs.update(models)
                evaluations.update(scores)
                metrics = " ".join(f"{name}={score['test']['macro_f1']:.4f}" for name, score in scores.items())
                print(f"{width:2}s fitted, reloaded and cached. Test macro-F1 {metrics}", flush=True)

        if checked_input_lineage(input_dir) != lineage:
            raise ValueError("The frozen input changed during training")
        manifest = {
            **lineage,
            "environment": {
                "architecture": platform.machine(),
                "python": platform.python_version(),
                "processor": "CPU",
                "workers": jobs,
                "packages": {name: version(name) for name in DEPENDENCIES},
            },
            "window_seconds": list(EXTENDED_WINDOWS),
            "input_contract": {
                "feature_source": "sliding_aggregation_of_frozen_team_csv_1s_bins",
                "numeric_type": "float32",
                "nonfinite_input": "convert to missing before preprocessing",
                "missing_input": "replace with per-model training medians",
                "zero_input": "retain observed values",
            },
            "model_selection": "validation macro-F1, then lower max depth, then unweighted",
            "models": {name: specs[name] for name in ids},
            "predictions": {
                "columns": list(PREDICTION_COLUMNS),
                "scope": "offline candidates on every validation and test window",
                "type_score_semantics": SCORE_SEMANTICS,
                "files": {str(width): caches[width] for width in EXTENDED_WINDOWS},
            },
        }
        evaluation = {
            "input_audit_sha256": lineage["input_audit_sha256"],
            "evaluation_unit": "individual sliding window",
            "binary_scope": "all eligible labeled windows",
            "type_scope": "attack windows using true binary labels for selection and evaluation",
            "prediction_policy_scope": "separate continuous replay",
            "models": {name: evaluations[name] for name in ids},
        }
        json_files = {"evaluation.json": evaluation, "model_manifest.json": manifest}
        for filename, content in json_files.items():
            (staging / filename).write_text(
                json.dumps(content, indent=2, allow_nan=False) + "\n", encoding="utf-8",
            )
        for directory, filenames in (
            (prediction_dir, [cache["filename"] for cache in caches.values()]),
            (model_dir, [specs[name]["filename"] for name in ids] + list(json_files)),
        ):
            directory.mkdir(exist_ok=True)
            for filename in filenames:
                (staging / filename).replace(directory / filename)
    print(f"Saved {len(specs)} verified models and {len(caches)} prediction caches to {output_dir}", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--jobs", type=int, choices=range(1, 5), default=3)
    args = parser.parse_args()
    train_all(args.input, args.output, args.jobs)


if __name__ == "__main__":
    main()
