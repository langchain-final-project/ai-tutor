from pathlib import Path
import sys


def server():
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "experiments"))
    from qwen_beta import server as result
    return result


def prepare(monkeypatch, loaded):
    monkeypatch.delenv("DIDGO_QWEN_CHECKPOINT", raising=False)
    def latest(name="qwen"):
        assert name == "qwen", "default OCR must not require OmniEdu"
        return Path("checkpoint-144")
    monkeypatch.setattr(loaded, "latest_checkpoint", latest)
    monkeypatch.setattr(loaded.data, "read_json", lambda p: {"manifest_sha256": "test"})
    monkeypatch.setattr(loaded.training, "checkpoint_info", lambda *a, **k: ({"adapter_sha256": "test"}, None))


def test_qwen_check_only_does_not_require_omniedu(monkeypatch, capsys):
    loaded = server(); prepare(monkeypatch, loaded)
    loaded.main(["--check-only"])
    assert '"omniedu": null' in capsys.readouterr().out


def test_explicit_r2_checkpoint_overrides_environment(monkeypatch, capsys, tmp_path):
    loaded = server(); prepare(monkeypatch, loaded)
    monkeypatch.setenv("DIDGO_QWEN_CHECKPOINT", "ignored-checkpoint")
    checkpoint = tmp_path / "checkpoint-144"
    loaded.main(["--checkpoint", str(checkpoint), "--check-only"])
    assert str(checkpoint).replace("\\", "\\\\") in capsys.readouterr().out
