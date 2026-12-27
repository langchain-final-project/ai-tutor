from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path


def module():
    path = Path(__file__).resolve().parents[1] / "scripts/check_ocr_setup.py"
    spec = spec_from_file_location("check_ocr_setup", path)
    loaded = module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


def clear(monkeypatch):
    for name in ("OPENAI_API_KEY", "DIDGO_TERRA_ENABLED", "DIDGO_QWEN_MODEL_DIR", "DIDGO_QWEN_CHECKPOINT",
                 "DIDGO_LAYOUT_MODEL_DIR", "DIDGO_ORIENTATION_MODEL_DIR"):
        monkeypatch.delenv(name, raising=False)


def test_missing_runtime_is_reported_without_exposing_key_or_starting_models(monkeypatch, tmp_path):
    clear(monkeypatch)
    script = module()
    monkeypatch.setattr(script, "find_spec", lambda _: object())
    (tmp_path / ".env").write_text("OPENAI_API_KEY=private-test-key\n", encoding="utf-8")
    result = script.report(root=tmp_path)
    assert result["status"] == "needs_setup"
    assert result["checks"]["terra_key_present"] is True
    assert "private-test-key" not in str(result)
    assert result["external_requests"] is False and result["models_loaded"] is False


def test_existing_models_and_r2_adapter_paths_are_accepted(monkeypatch, tmp_path):
    clear(monkeypatch)
    script = module()
    monkeypatch.setattr(script, "find_spec", lambda _: object())
    for name in ("layout", "orientation"):
        directory = tmp_path / name; directory.mkdir()
        for filename in script.MODEL_FILES:
            (directory / filename).write_text("fixture", encoding="utf-8")
        monkeypatch.setenv("DIDGO_" + name.upper() + "_MODEL_DIR", name)
    base = tmp_path / "base"; base.mkdir(); (base / "config.json").write_text("{}")
    adapter = tmp_path / "run/checkpoint-144"; adapter.mkdir(parents=True)
    for filename in ("adapter_config.json", "adapter_model.safetensors"):
        (adapter / filename).write_text("fixture")
    (adapter.parent / "run_config.json").write_text("{}")
    monkeypatch.setenv("DIDGO_QWEN_MODEL_DIR", "base")
    monkeypatch.setenv("DIDGO_QWEN_CHECKPOINT", "run/checkpoint-144")
    monkeypatch.setenv("OPENAI_API_KEY", "private-test-key")
    result = script.report(root=tmp_path, local_qwen=True)
    assert result["status"] == "configuration_ok"
    assert all(result["checks"].values())
