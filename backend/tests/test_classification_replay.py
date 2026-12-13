"""Metrics require reviewed labels; portable reports preserve input evidence."""

import hashlib
import json
import sqlite3

from PIL import Image
import pytest

from experiments.replay_hybrid_classification import accuracy_metrics, evaluate, load_gold


def test_no_reviewed_gold_means_unknown_accuracy_not_perfect_accuracy():
    metrics = accuracy_metrics([], {})
    assert metrics["top1_accuracy"] is None
    assert metrics["wrong_automatic_selection_rate"] is None


def test_wrong_automatic_selection_and_top3_have_different_denominators():
    cases = [
        {"image_sha256": "a", "after": {"candidates": [{"source_topic_code": "bad"}, {"source_topic_code": "good"}],
                                        "selected_type": {"source_topic_code": "bad"}}},
        {"image_sha256": "b", "after": {"candidates": [{"source_topic_code": "good"}], "selected_type": None}},
        {"image_sha256": "c", "after": {"candidates": [], "selected_type": None}},
    ]
    metrics = accuracy_metrics(cases, {key: {"good"} for key in "abc"})
    assert metrics["top1_accuracy"] == 1 / 3
    assert metrics["top3_recall"] == 2 / 3
    assert metrics["wrong_automatic_selection_rate"] == 1
    assert metrics["automatically_selected_verified_cases"] == 1


def test_unreviewed_or_unknown_gold_codes_cannot_silently_score_results(tmp_path):
    path = tmp_path / "gold.json"
    path.write_text(json.dumps([{"verified": False, "image_sha256": "a" * 64, "expected_topic_codes": ["wrong"]}]))
    assert not load_gold(path, {"known": "name"})
    path.write_text(json.dumps([{"verified": True, "image_sha256": "a" * 64, "expected_topic_codes": ["wrong"]}]))
    with pytest.raises(ValueError):
        load_gold(path, {"known": "name"})


def test_replay_embeds_photos_and_does_not_edit_bank_or_original_input(tmp_path):
    image = tmp_path / "photo.png"
    Image.new("RGB", (5, 5), "white").save(image)
    bank = tmp_path / "bank.sqlite3"
    with sqlite3.connect(bank) as c:
        c.executescript("""
        CREATE TABLE topics(source_topic_code TEXT,source_topic_name TEXT);
        CREATE TABLE units(grade INTEGER,semester INTEGER,unit_code TEXT,unit_name TEXT);
        CREATE TABLE questions(id TEXT,question_text TEXT,figure_text TEXT,source_topic_code TEXT,grade INTEGER,semester INTEGER,unit_code TEXT);
        INSERT INTO topics VALUES('7103047','간단한 일차방정식의 풀이');
        INSERT INTO units VALUES(1,1,'03','문자와 식');
        INSERT INTO questions VALUES('q','일차방정식 3x-2=7을 풀어라.',NULL,'7103047',1,1,'03');
        """)
    original = tmp_path / "input.json"
    original.write_text(json.dumps({"cases": [{"grade": 3, "file": "example.png", "path": str(image),
        "image_sha256": hashlib.sha256(image.read_bytes()).hexdigest(), "ocr_text": "일차방정식 3x-2=7을 풀어라.",
        "ocr_status": "needs_review", "classification_status": "candidates", "candidates": []}]}), encoding="utf-8")
    before = {p: p.read_bytes() for p in (bank, original, image)}
    output = tmp_path / "result"
    summary = evaluate(original, bank, output)
    assert summary["metrics"]["top1_accuracy"] is None
    report = (output / "review.html").read_text(encoding="utf-8")
    assert 'src="data:image/png;base64,' in report and "file://" not in report
    result = json.loads((output / "results.json").read_text(encoding="utf-8"))["cases"][0]
    assert result["after"]["scope"]["grade"] == 1  # reporting folder grade is not classifier input
    assert all(p.read_bytes() == value for p, value in before.items())
    assert not json.loads((output / "gold_review_template.json").read_text())["cases"][0]["verified"]
    with pytest.raises(ValueError):
        evaluate(original, bank, output)
