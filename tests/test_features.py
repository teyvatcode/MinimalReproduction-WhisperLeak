from __future__ import annotations

import numpy as np

from whisperleak_minimal.features import SequenceVectorizer, validate_metadata_rows


def _row(request_id, prompt_id, split, label, length):
    return {
        "request_id": request_id,
        "prompt_id": prompt_id,
        "topic": "astronomy" if label == 0 else "gardening",
        "label": label,
        "split": split,
        "status": "ok",
        "sizes": list(range(1, length + 1)),
        "iats_s": [0.0] + [0.01] * (length - 1),
    }


def test_vectorizer_is_fit_only_on_training_lengths():
    training = [_row("a", "a", "train", 0, 3), _row("b", "b", "train", 1, 5)]
    vectorizer = SequenceVectorizer(percentile=100).fit(training)
    assert vectorizer.size_length == 5
    test = [_row("c", "c", "test", 0, 100)]
    transformed = vectorizer.transform(test, "size")
    assert transformed.shape == (1, 5)
    np.testing.assert_array_equal(transformed[0], [1, 2, 3, 4, 5])


def test_metadata_validation_rejects_prompt_leakage():
    rows = [
        _row("a1", "same", "train", 0, 3),
        _row("a2", "same", "test", 0, 3),
        _row("b1", "b", "train", 1, 3),
        _row("b2", "b2", "validation", 1, 3),
        _row("a3", "a3", "validation", 0, 3),
        _row("b3", "b3", "test", 1, 3),
    ]
    try:
        validate_metadata_rows(rows)
    except ValueError as exc:
        assert "Prompt leakage" in str(exc)
    else:
        raise AssertionError("Expected prompt leakage to be rejected")
