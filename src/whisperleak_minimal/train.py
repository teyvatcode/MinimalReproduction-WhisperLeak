from __future__ import annotations

import csv
import json
import os
from pathlib import Path
from typing import Any

import joblib

os.environ.setdefault("MPLCONFIGDIR", str(Path(__file__).resolve().parents[2] / ".matplotlib"))
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import (
    accuracy_score,
    average_precision_score,
    confusion_matrix,
    f1_score,
    precision_recall_curve,
    precision_score,
    recall_score,
)

from .config import load_config, project_path
from .features import FEATURE_SETS, SequenceVectorizer, validate_metadata_rows
from .io_utils import read_jsonl


def _select_threshold(labels: np.ndarray, probabilities: np.ndarray) -> float:
    candidates = np.linspace(0.05, 0.95, 91)
    scores = [f1_score(labels, probabilities >= threshold, zero_division=0) for threshold in candidates]
    best_score = max(scores)
    best = [threshold for threshold, score in zip(candidates, scores) if score == best_score]
    return float(min(best, key=lambda value: abs(value - 0.5)))


def _build_classifier(config: dict[str, Any], random_state: int | None = None) -> RandomForestClassifier:
    settings = config["classifier"]
    return RandomForestClassifier(
        n_estimators=int(settings["n_estimators"]),
        max_depth=settings["max_depth"],
        min_samples_leaf=int(settings["min_samples_leaf"]),
        class_weight=settings["class_weight"],
        random_state=int(settings["random_state"] if random_state is None else random_state),
        n_jobs=-1,
    )


def _split(rows: list[dict[str, Any]], name: str) -> list[dict[str, Any]]:
    return [row for row in rows if row.get("status") == "ok" and row["split"] == name]


def _labels(rows: list[dict[str, Any]]) -> np.ndarray:
    return np.asarray([int(row["label"]) for row in rows], dtype=np.int64)


def train_and_evaluate(
    *,
    metadata_path: str | Path,
    output_directory: str | Path,
    config_path: str | Path | None = None,
) -> tuple[Path, dict[str, Any]]:
    config = load_config(config_path)
    rows = [row for row in read_jsonl(metadata_path) if row.get("status") == "ok"]
    validate_metadata_rows(rows)
    train_rows = _split(rows, "train")
    validation_rows = _split(rows, "validation")
    test_rows = _split(rows, "test")
    y_train = _labels(train_rows)
    y_validation = _labels(validation_rows)
    y_test = _labels(test_rows)

    vectorizer = SequenceVectorizer(float(config["features"]["sequence_length_percentile"]))
    vectorizer.fit(train_rows)
    output = Path(output_directory)
    output.mkdir(parents=True, exist_ok=True)
    model_directory = project_path("models")
    model_directory.mkdir(parents=True, exist_ok=True)

    results: dict[str, Any] = {
        "metadata_path": Path(metadata_path).as_posix(),
        "source": sorted({row.get("source", "unknown") for row in rows}),
        "sample_counts": {
            "train": len(train_rows),
            "validation": len(validation_rows),
            "test": len(test_rows),
        },
        "unique_prompt_counts": {
            "train": len({row["prompt_id"] for row in train_rows}),
            "validation": len({row["prompt_id"] for row in validation_rows}),
            "test": len({row["prompt_id"] for row in test_rows}),
        },
        "positive_class": 1,
        "positive_topic": sorted({row["topic"] for row in rows if int(row["label"]) == 1}),
        "test_positive_prevalence": float(y_test.mean()),
        "sequence_lengths_fitted_on_train": {
            "size": vectorizer.size_length,
            "timing": vectorizer.timing_length,
        },
        "feature_sets": {},
    }

    prediction_rows: list[dict[str, Any]] = []
    curves: dict[str, tuple[np.ndarray, np.ndarray]] = {}
    both_predictions: np.ndarray | None = None
    for feature_set in FEATURE_SETS:
        x_train = vectorizer.transform(train_rows, feature_set)
        x_validation = vectorizer.transform(validation_rows, feature_set)
        x_test = vectorizer.transform(test_rows, feature_set)
        classifier = _build_classifier(config)
        classifier.fit(x_train, y_train)
        validation_probabilities = classifier.predict_proba(x_validation)[:, 1]
        validation_threshold = _select_threshold(y_validation, validation_probabilities)
        threshold = 0.5
        probabilities = classifier.predict_proba(x_test)[:, 1]
        predictions = (probabilities >= threshold).astype(int)
        validation_threshold_predictions = (probabilities >= validation_threshold).astype(int)
        if feature_set == "both":
            both_predictions = predictions
        precision, recall, _ = precision_recall_curve(y_test, probabilities)
        curves[feature_set] = (recall, precision)
        metrics = {
            "primary_threshold": threshold,
            "accuracy": float(accuracy_score(y_test, predictions)),
            "precision": float(precision_score(y_test, predictions, zero_division=0)),
            "recall": float(recall_score(y_test, predictions, zero_division=0)),
            "auprc": float(average_precision_score(y_test, probabilities)),
            "confusion_matrix": confusion_matrix(y_test, predictions, labels=[0, 1]).tolist(),
            "validation_selected_threshold": validation_threshold,
            "validation_threshold_metrics": {
                "accuracy": float(accuracy_score(y_test, validation_threshold_predictions)),
                "precision": float(
                    precision_score(y_test, validation_threshold_predictions, zero_division=0)
                ),
                "recall": float(recall_score(y_test, validation_threshold_predictions, zero_division=0)),
                "confusion_matrix": confusion_matrix(
                    y_test, validation_threshold_predictions, labels=[0, 1]
                ).tolist(),
            },
            "feature_count": int(x_train.shape[1]),
        }
        results["feature_sets"][feature_set] = metrics
        joblib.dump(
            {"classifier": classifier, "vectorizer": vectorizer, "feature_set": feature_set},
            model_directory / f"{output.name}_{feature_set}.joblib",
        )
        for row, probability, prediction in zip(test_rows, probabilities, predictions):
            prediction_rows.append(
                {
                    "feature_set": feature_set,
                    "request_id": row["request_id"],
                    "prompt_id": row["prompt_id"],
                    "topic": row["topic"],
                    "label": int(row["label"]),
                    "probability_label_1": float(probability),
                    "prediction": int(prediction),
                    "threshold": threshold,
                }
            )

    rng = np.random.default_rng(int(config["classifier"]["random_state"]))
    shuffled_labels = rng.permutation(y_train)
    x_train_both = vectorizer.transform(train_rows, "both")
    x_test_both = vectorizer.transform(test_rows, "both")
    shuffled_model = _build_classifier(config, random_state=int(config["classifier"]["random_state"]) + 1)
    shuffled_model.fit(x_train_both, shuffled_labels)
    shuffled_probabilities = shuffled_model.predict_proba(x_test_both)[:, 1]
    results["label_permutation_sanity_check_auprc"] = float(
        average_precision_score(y_test, shuffled_probabilities)
    )

    metrics_path = output / "metrics.json"
    metrics_path.write_text(json.dumps(results, indent=2, ensure_ascii=False), encoding="utf-8")
    with (output / "metrics.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=["feature_set", "accuracy", "precision", "recall", "auprc", "threshold"],
        )
        writer.writeheader()
        for feature_set, metrics in results["feature_sets"].items():
            writer.writerow(
                {
                    "feature_set": feature_set,
                    "accuracy": metrics["accuracy"],
                    "precision": metrics["precision"],
                    "recall": metrics["recall"],
                    "auprc": metrics["auprc"],
                    "threshold": metrics["primary_threshold"],
                }
            )
    with (output / "predictions.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(prediction_rows[0]))
        writer.writeheader()
        writer.writerows(prediction_rows)

    figure, axis = plt.subplots(figsize=(7, 5))
    for feature_set, (recall, precision) in curves.items():
        auprc = results["feature_sets"][feature_set]["auprc"]
        axis.plot(recall, precision, label=f"{feature_set} (AUPRC={auprc:.3f})")
    axis.axhline(y=float(y_test.mean()), color="gray", linestyle="--", label="random baseline")
    axis.set_xlabel("Recall")
    axis.set_ylabel("Precision")
    axis.set_title("Precision-Recall curves on unseen prompts")
    axis.set_xlim(0, 1)
    axis.set_ylim(0, 1.03)
    axis.legend(loc="lower left")
    figure.tight_layout()
    figure.savefig(output / "pr_curve.png", dpi=160)
    plt.close(figure)

    if both_predictions is not None:
        matrix = confusion_matrix(y_test, both_predictions, labels=[0, 1])
        figure, axis = plt.subplots(figsize=(5, 4))
        image = axis.imshow(matrix, cmap="Blues")
        for row_index in range(2):
            for column_index in range(2):
                axis.text(column_index, row_index, str(matrix[row_index, column_index]), ha="center", va="center")
        axis.set_xticks([0, 1], labels=["astronomy", "gardening"])
        axis.set_yticks([0, 1], labels=["astronomy", "gardening"])
        axis.set_xlabel("Predicted")
        axis.set_ylabel("Actual")
        axis.set_title("Confusion matrix: size + timing")
        figure.colorbar(image, ax=axis)
        figure.tight_layout()
        figure.savefig(output / "confusion_matrix.png", dpi=160)
        plt.close(figure)

    figure, axes = plt.subplots(1, 3, figsize=(12, 4))
    topic_names = ["astronomy", "gardening"]
    for axis, key, title in zip(
        axes,
        ("event_count", "total_observed_bytes", "elapsed_s"),
        ("Event count", "Total observed bytes", "Observed duration (s)"),
    ):
        values = []
        for label in (0, 1):
            selected = [row for row in rows if int(row["label"]) == label]
            if key == "event_count":
                values.append([len(row["sizes"]) for row in selected])
            elif key == "total_observed_bytes":
                values.append([sum(row["sizes"]) for row in selected])
            else:
                values.append([sum(row["iats_s"]) for row in selected])
        axis.boxplot(values, tick_labels=topic_names)
        axis.set_title(title)
        axis.tick_params(axis="x", rotation=20)
    figure.suptitle("Simple metadata distributions (all splits, descriptive only)")
    figure.tight_layout()
    figure.savefig(output / "metadata_distributions.png", dpi=160)
    plt.close(figure)
    return metrics_path, results
