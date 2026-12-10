import hashlib
import json
from base64 import b64decode

import pytest

from app.tutor import vision_model
from experiments import compare_math_models as compare


SAMPLE_PNG = b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVQIHWP4z8DwHwAFgAI/ScLbtAAAAABJRU5ErkJggg=="
)


@pytest.fixture
def dataset(tmp_path):
    directory = tmp_path / "images"
    directory.mkdir()
    photo = directory / "problem.png"
    photo.write_bytes(SAMPLE_PNG)
    handwriting = directory / "handwriting.png"
    handwriting.write_bytes(SAMPLE_PNG + b"different-file-bytes")
    manifest = tmp_path / "cases.json"
    manifest.write_text(
        json.dumps(
            {
                "cases": [
                    {
                        "id": "example",
                        "problem_png": "images/problem.png",
                        "problem_text": "일차방정식 2x = 8을 푸시오.",
                        "handwriting_png": "images/handwriting.png",
                        "handwriting_text": "1. 2x = 8\n2. x = 16",
                        "gold": {"private_rubric": "HOLDOUT"},
                    }
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return manifest, photo.read_bytes(), handwriting.read_bytes()


def test_default_run_is_offline(dataset, tmp_path, monkeypatch, capsys):
    manifest, _, _ = dataset
    output = tmp_path / "result.jsonl"

    def should_not_run(**kwargs):
        pytest.fail("dry-run called a model")

    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setattr(vision_model, "generate_response", should_not_run)

    assert compare.main([str(manifest), "--output", str(output)]) == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["dry_run"]
    assert summary["model_calls"] == 18
    assert summary["cases_by_task"] == dict.fromkeys(compare.TASKS, 1)
    assert not output.exists()


def test_interpret_work_replays_literal_quotes_without_sending_problem(dataset, tmp_path, monkeypatch):
    manifest, _, _ = dataset
    original = json.loads(manifest.read_text())
    work = '계산해 보니 x=4입니다.'
    original['cases'][0]['problem_text'] = '2x=8'
    original['cases'][0]['handwriting_text'] = work
    manifest.write_text(json.dumps(original))
    output = tmp_path / 'interpretation.jsonl'

    def fake_model(**kwargs):
        assert kwargs['text'] == work
        return vision_model.ModelReply(json.dumps({
            'rows': [{'line': 1, 'source': work, 'equation': 'x=4', 'operation': None}],
            'uncertain': [],
        }), {})

    monkeypatch.setenv('OPENAI_API_KEY', 'test-only')
    monkeypatch.setattr(vision_model, 'generate_response', fake_model)
    assert compare.main([str(manifest), '--run', '--model', 'sol', '--task', 'interpret_work', '--output', str(output)]) == 0
    replay = json.loads(output.read_text())['verifier_replay']
    assert replay['accepted_lines'] == [1]
    assert replay['always']['judgement'] == 'correct'
    if replay['baseline']['reason_code'] == 'unsupported_observation':
        assert replay['selective'] == replay['always']
    else:
        assert replay['selective'] == replay['baseline']


def test_replay_does_not_drop_negation_or_substitute_the_correct_answer():
    work = 'x=4가 아니고 x=5입니다.'
    request = compare.Request('example', 'interpret_work', work, confirmed_problem='2x=8')
    replay = compare.replay_interpretation(request, json.dumps({
        'rows': [{'line': 1, 'source': work, 'equation': 'x=4', 'operation': None}],
        'uncertain': [],
    }))
    assert replay['accepted_lines'] == []
    assert replay['baseline'] == replay['always'] == replay['selective']


def test_runner_comparison_pairs_keep_bytes_and_holdout_separate(dataset, tmp_path, monkeypatch):
    manifest, photo, handwriting = dataset
    output = tmp_path / "result.jsonl"
    calls = []

    def fake_model(**kwargs):
        calls.append(kwargs)
        return vision_model.ModelReply("답변\n두 번째 줄", {"output_tokens": 7})

    monkeypatch.setenv("OPENAI_API_KEY", "fake-openai-key")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "fake-anthropic-key")
    monkeypatch.setattr(vision_model, "generate_response", fake_model)
    command = [
        str(manifest), "--run", "--model", "sol", "--model", "terra",
        "--model", "sonnet", "--output", str(output),
    ]

    assert compare.main(command) == 0

    output_text = output.read_text(encoding="utf-8")
    rows = [json.loads(line) for line in output_text.splitlines()]
    assert len(rows) == 18
    assert "HOLDOUT" not in str(calls) + output_text
    assert "fake-openai-key" not in output_text
    assert "fake-anthropic-key" not in output_text
    call_by_task = {}
    for row, call in zip(rows, calls, strict=True):
        task = row["task"]
        call_by_task[task] = call
        expected_png = {
            "photo_ocr": photo,
            "photo_solve": photo,
            "handwriting_read": handwriting,
            "handwriting_feedback": handwriting,
        }.get(task)
        assert call["images"] == ((expected_png,) if expected_png else ())
        assert row["image_sha256"] == (
            hashlib.sha256(expected_png).hexdigest() if expected_png else None
        )
        assert row["elapsed_ms"] >= 0
        assert row["usage"] == {"output_tokens": 7}
        assert row["raw_text"] == "답변\n두 번째 줄"

    assert call_by_task["photo_solve"]["instruction"] == call_by_task["gold_solve"]["instruction"]
    assert (
        call_by_task["handwriting_feedback"]["instruction"]
        == call_by_task["gold_feedback"]["instruction"]
    )
    assert "x = 16" not in call_by_task["handwriting_feedback"]["text"]

    with pytest.raises(SystemExit):
        compare.main(command)
    assert output.read_text(encoding="utf-8") == output_text
    assert len(calls) == 18


def test_failed_model_is_logged_and_remaining_requests_continue(dataset, tmp_path, monkeypatch):
    manifest, _, _ = dataset
    output = tmp_path / "result.jsonl"

    def fake_model(**kwargs):
        if kwargs["model"] == "gpt-6.2-sol":
            raise vision_model.TutorModelError("PRIVATE_DETAILS")
        return vision_model.ModelReply("ok", {})

    monkeypatch.setenv("OPENAI_API_KEY", "fake-key")
    monkeypatch.setattr(vision_model, "generate_response", fake_model)

    assert compare.main(
        [
            str(manifest), "--run", "--task", "photo_ocr",
            "--model", "sol", "--model", "local", "--local-model", "qwen-local",
            "--output", str(output),
        ]
    ) == 1

    output_text = output.read_text(encoding="utf-8")
    failed, succeeded = [json.loads(line) for line in output_text.splitlines()]
    assert failed["status"] == "error"
    assert failed["error_type"] == "TutorModelError"
    assert "PRIVATE_DETAILS" not in output_text
    assert succeeded["status"] == "ok"
    assert succeeded["model"] == "qwen-local"
    assert succeeded["effort"] is None
