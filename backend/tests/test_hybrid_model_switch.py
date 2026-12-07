"""GPU를 쓰지 않고 모델 해제 순서와 서로 다른 모델 로딩을 검사한다."""

from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
import weakref

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "experiments"))
from qwen_beta.hybrid_server import Inference, OMNI_MODEL, validate_request


class Model:
    def eval(self):
        pass

    def gradient_checkpointing_disable(self):
        pass


def test_old_weights_are_released_before_loading_next_model_and_same_model_reused():
    inference = object.__new__(Inference)
    old = Model()
    reference = weakref.ref(old)
    inference.model = old
    del old
    inference.processor = None
    inference.active_name = "qwen"
    inference.configs = {"omniedu": {"options": {"max_pixels": 1048576}}}
    inference.checkpoints = {"omniedu": Path("checkpoint")}
    inference.identity = {}
    calls = []

    def load(name, options, checkpoint, trainable):
        assert reference() is None
        calls.append(name)
        return Model(), SimpleNamespace(), {}

    with patch.dict(sys.modules, {"torch": MagicMock()}), patch("qwen_beta.hybrid_server.runtime.load_model", side_effect=load):
        inference.activate("omniedu")
        inference.activate("omniedu")
    assert calls == ["omniedu"]
    assert inference.identity["active_model"] == "omniedu"


def test_failed_loading_does_not_leave_previous_model_resident():
    inference = object.__new__(Inference)
    inference.model, inference.processor, inference.active_name = Model(), object(), "qwen"
    inference.configs = {"omniedu": {"options": {"max_pixels": 1048576}}}
    inference.checkpoints = {"omniedu": Path("checkpoint")}
    inference.identity = {}
    with patch.dict(sys.modules, {"torch": MagicMock()}), patch("qwen_beta.hybrid_server.runtime.load_model", side_effect=RuntimeError("OOM")):
        with pytest.raises(RuntimeError, match="OOM"):
            inference.activate("omniedu")
    assert inference.model is inference.processor is None
    assert inference.active_name is None
    assert inference.identity["status"] == "load_failed"


def test_omniedu_alias_is_valid_and_missing_weights_are_reported():
    assert validate_request({"model": OMNI_MODEL})[0] == OMNI_MODEL
    inference = object.__new__(Inference)
    inference.active_name, inference.model, inference.checkpoints = None, None, {}
    with pytest.raises(ValueError, match="OmniEdu"):
        inference.activate("omniedu")
