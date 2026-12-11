"""Train and score time-specific DataSense decision-tree pipelines."""

from __future__ import annotations

import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory

import joblib
import numpy as np
import pandas as pd
from sklearn.impute import SimpleImputer
from sklearn.metrics import confusion_matrix, f1_score, precision_recall_fscore_support
from sklearn.pipeline import Pipeline
from sklearn.tree import DecisionTreeClassifier

from scripts.audit_team_csv import ATTACK_TYPES, WINDOWS
from scripts.build_splits import EXTENDED_WINDOWS, PARTITIONS


BINARY_CLASSES = ("attack", "benign")
ATTACK_CLASSES = tuple(sorted(ATTACK_TYPES))
NON_FEATURES = {
    "csv_record", "device_mac", "device_name", "group_id", "label1", "label2", "label3", "label4",
    "label_full", "partition", "timestamp", "timestamp_end", "timestamp_start", "window_seconds",
}
MAX_DEPTHS = (6, 10, 14)
CLASS_WEIGHTS = (None, "balanced")
MIN_SAMPLES_LEAF = 5
RANDOM_STATE = 42
SCORE_SEMANTICS = (
    "Uncalibrated class proportions in the reached decision-tree leaf, "
    "using training class weights when enabled."
)


def _divide(numerator: int, denominator: int) -> float | None:
    return numerator / denominator if denominator else None


def _metrics(
    actual: pd.Series,
    predicted: np.ndarray,
    classes: tuple[str, ...],
    attack_types: pd.Series | None,
) -> dict:
    precision, recall, f1, support = precision_recall_fscore_support(
        actual, predicted, labels=classes, zero_division=0,
    )
    counts = confusion_matrix(actual, predicted, labels=classes)
    metrics = {
        "accuracy": float(np.trace(counts) / counts.sum()),
        "macro_f1": float(f1.mean()),
        "per_class": {
            label: {
                "support": int(support[index]),
                "precision": float(precision[index]),
                "recall": float(recall[index]),
                "f1": float(f1[index]),
            }
            for index, label in enumerate(classes)
        },
        "confusion_matrix": {"labels": list(classes), "counts": counts.tolist()},
    }
    if attack_types is not None:
        true_positives, false_negatives = map(int, counts[0])
        false_positives, true_negatives = map(int, counts[1])
        recall_by_type = {}
        actual_types = attack_types.to_numpy()
        for label in ATTACK_CLASSES:
            matching = actual_types == label
            total = int(matching.sum())
            detected = int((predicted[matching] == "attack").sum())
            recall_by_type[label] = {"support": total, "recall": _divide(detected, total)}
        metrics["binary"] = {
            "false_positives": false_positives,
            "false_negatives": false_negatives,
            "false_positive_rate": _divide(false_positives, false_positives + true_negatives),
            "attack_recall": _divide(true_positives, true_positives + false_negatives),
            "attack_recall_by_type": recall_by_type,
        }
    return metrics


def _save_verified(
    pipeline: Pipeline,
    path: Path,
    test_features: pd.DataFrame,
    predictions: np.ndarray,
) -> str:
    probabilities = pipeline.predict_proba(test_features)
    with TemporaryDirectory(prefix=f".{path.stem}-", dir=path.parent) as directory:
        temporary_path = Path(directory) / path.name
        joblib.dump(pipeline, temporary_path, compress=3)
        # Reload only the artifact written by this call in its private temporary directory.
        restored = joblib.load(temporary_path)
        if (
            not np.array_equal(pipeline.classes_, restored.classes_)
            or not np.array_equal(predictions, restored.predict(test_features))
            or not np.array_equal(probabilities, restored.predict_proba(test_features))
        ):
            raise ValueError(f"Prediction mismatch after reloading {path.name}")
        with temporary_path.open("rb") as artifact:
            digest = hashlib.file_digest(artifact, "sha256").hexdigest()
        temporary_path.replace(path)
    return digest


def _partition_frames(model_id, partitions, *, include_benign_type=False):
    binary = model_id.startswith("B")
    target = "label1" if binary else "label2"
    classes = BINARY_CLASSES if binary else ATTACK_CLASSES
    if include_benign_type:
        if binary:
            raise ValueError("Eight-class labels require a type model")
        classes = tuple(sorted((*ATTACK_CLASSES, "benign")))
    frames = {}
    partition_counts = {}
    for partition in PARTITIONS:
        frame = partitions[partition]
        if not binary and not include_benign_type:
            frame = frame.loc[frame["label1"] == "attack"]
        observed = set(frame[target])
        if not observed or not observed.issubset(classes) or (partition == "train" and observed != set(classes)):
            raise ValueError(f"Invalid class coverage for {model_id} in {partition}: {sorted(map(str, observed))}")
        frames[partition] = frame
        partition_counts[partition] = {"rows": len(frame), "groups": int(frame["group_id"].nunique())}
    return target, classes, frames, partition_counts


def score_frozen_model(pipeline, spec, partitions):
    """Check a reused model's specification and score it on its original partitions."""
    model_id, features = spec["id"], spec["features"]
    target, classes, frames, partition_counts = _partition_frames(model_id, partitions)
    if (
        not features or len(set(features)) != len(features) or NON_FEATURES.intersection(features)
        or list(pipeline.feature_names_in_) != features or tuple(pipeline.classes_) != classes
        or spec["target"] != target or tuple(spec["classes"]) != classes
    ):
        raise ValueError(f"Frozen model disagrees with its specification: {model_id}")
    scores = {"partitions": partition_counts}
    for partition in ("validation", "test"):
        frame = frames[partition]
        predictions = pipeline.predict(frame.loc[:, features])
        scores[partition] = _metrics(
            frame[target], predictions, classes, frame["label2"] if target == "label1" else None,
        )
    return scores


def fit_time_model(
    model_id: str,
    seconds: int,
    partitions: dict[str, pd.DataFrame],
    feature_sets: dict[str, tuple[str, ...]],
    output_dir: Path,
    *,
    extended: bool = False,
) -> tuple[dict, dict]:
    """Fit candidates on train, select on validation, then evaluate the winner on test."""
    widths = EXTENDED_WINDOWS if extended else WINDOWS
    if seconds not in widths or model_id not in (f"B{seconds}", f"M{seconds}"):
        raise ValueError(f"Invalid model ID and window: {model_id}, {seconds}")
    binary = model_id.startswith("B")
    if not extended and not binary and seconds == 1:
        raise ValueError("The 1-second window has only a binary model in the original experiment")
    if not feature_sets:
        raise ValueError("At least one feature profile is required")
    for name, features in feature_sets.items():
        if not features or len(set(features)) != len(features) or NON_FEATURES.intersection(features):
            raise ValueError(f"Invalid feature columns in profile {name}")

    target, classes, frames, partition_counts = _partition_frames(model_id, partitions)
    train, validation, test = (frames[partition] for partition in PARTITIONS)
    candidates = []
    best_rank = None
    for profile, features in feature_sets.items():
        columns = list(features)
        train_features = train.loc[:, columns]
        validation_features = validation.loc[:, columns]
        empty_features = train_features.columns[train_features.isna().all()]
        if len(empty_features):
            raise ValueError(f"No training values for {model_id} features {list(empty_features)}")
        for max_depth in MAX_DEPTHS:
            for class_weight in CLASS_WEIGHTS:
                pipeline = Pipeline([
                    ("imputer", SimpleImputer(strategy="median")),
                    ("tree", DecisionTreeClassifier(
                        max_depth=max_depth,
                        class_weight=class_weight,
                        min_samples_leaf=MIN_SAMPLES_LEAF,
                        random_state=RANDOM_STATE,
                    )),
                ])
                pipeline.fit(train_features, train[target])
                validation_predictions = pipeline.predict(validation_features)
                score = float(f1_score(
                    validation[target], validation_predictions, labels=classes, average="macro", zero_division=0,
                ))
                config = {
                    "feature_profile": profile,
                    "max_depth": max_depth,
                    "class_weight": class_weight,
                    "min_samples_leaf": MIN_SAMPLES_LEAF,
                    "random_state": RANDOM_STATE,
                }
                candidates.append({**config, "validation_macro_f1": score})
                rank = (-score, len(columns), max_depth, class_weight is not None, profile)
                if best_rank is None or rank < best_rank:
                    best_rank = rank
                    best_pipeline = pipeline
                    best_columns = columns
                    best_config = config
                    best_validation_predictions = validation_predictions

    fitted_classes = tuple(best_pipeline.classes_.tolist())
    if fitted_classes != classes:
        raise ValueError(f"Unexpected class order for {model_id}: {fitted_classes}")
    test_features = test.loc[:, best_columns]
    test_predictions = best_pipeline.predict(test_features)
    evaluation = {
        "id": model_id,
        "partitions": partition_counts,
        "candidates": candidates,
        "validation": _metrics(
            validation[target], best_validation_predictions, fitted_classes, validation["label2"] if binary else None,
        ),
        "test": _metrics(test[target], test_predictions, fitted_classes, test["label2"] if binary else None),
    }

    output_dir.mkdir(parents=True, exist_ok=True)
    path = output_dir / f"{model_id}.joblib"
    digest = _save_verified(best_pipeline, path, test_features, test_predictions)
    tree = best_pipeline.named_steps["tree"]
    spec = {
        "id": model_id,
        "seconds": seconds,
        "target": target,
        "filename": path.name,
        "sha256": digest,
        "features": best_columns,
        "classes": list(fitted_classes),
        "selected_config": best_config,
        "imputer_medians": {
            feature: float(value)
            for feature, value in zip(best_columns, best_pipeline.named_steps["imputer"].statistics_, strict=True)
        },
        "tree": {"depth": int(tree.get_depth()), "leaves": int(tree.get_n_leaves())},
        "score_semantics": SCORE_SEMANTICS,
    }
    return spec, evaluation
