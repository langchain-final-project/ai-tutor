"""GPU를 쓰지 않고 모델 해제 순서와 서로 다른 모델 로딩을 검사한다."""

from pathlib import Path
from http.server import ThreadingHTTPServer
import sys
import threading
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen
import weakref

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "experiments"))
from qwen_beta.server import Handler, Inference, OMNI_MODEL, validate_listen_host, validate_request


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

    with patch.dict(sys.modules, {"torch": MagicMock()}), patch("qwen_beta.server.runtime.load_model", side_effect=load):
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
    with patch.dict(sys.modules, {"torch": MagicMock()}), patch("qwen_beta.server.runtime.load_model", side_effect=RuntimeError("OOM")):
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


def test_non_loopback_bind_requires_an_api_key():
    with pytest.raises(ValueError, match="DIDGO_MODEL_SERVER_API_KEY"):
        validate_listen_host("0.0.0.0", "")
    validate_listen_host("0.0.0.0", "shared-test-key")
    validate_listen_host("127.0.0.1", "")


def test_model_server_requires_bearer_key_for_remote_endpoints():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.api_key = "shared-test-key"
    server.inference = SimpleNamespace(identity={"status": "ready"}, model_names=[OMNI_MODEL])
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{server.server_port}/v1/models"
    try:
        with pytest.raises(HTTPError) as error:
            urlopen(url, timeout=2)
        assert error.value.code == 401

        request = Request(url, headers={"Authorization": "Bearer shared-test-key"})
        with urlopen(request, timeout=2) as response:
            assert response.status == 200
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
