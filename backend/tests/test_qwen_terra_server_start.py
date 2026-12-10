from pathlib import Path
import sys

def test_qwen_check_only_does_not_require_omniedu(monkeypatch, capsys):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "experiments"))
    from qwen_beta import server
    def active(name):
        assert name == "qwen", "must not inspect OmniEdu"
        return None
    monkeypatch.setattr(server, "active_checkpoint", active)
    monkeypatch.setattr(server, "latest_checkpoint", lambda: Path("checkpoint-144"))
    monkeypatch.setattr(server.data, "read_json", lambda p: {"manifest_sha256":"test"})
    monkeypatch.setattr(server.training, "checkpoint_info", lambda *a, **k: ({"adapter_sha256":"test"}, None))
    server.main(["--check-only"])
    assert '"omniedu": null' in capsys.readouterr().out
