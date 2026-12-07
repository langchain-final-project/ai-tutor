"""모델을 실행하지 않고 서버 모델 선택·기존 SSE 전사 계약을 검사한다."""

from io import BytesIO
import importlib.util
import json
from pathlib import Path

import pytest
from PIL import Image

from app.ocr import Backend
from app.ocr import llama
from app.ocr import quality
from app.ocr_jobs import OCRJobManager, build_qwen_pipeline


MODEL = "qwen3-vl:4b-instruct-q4_K_M"


@pytest.mark.parametrize("model_name", [None, MODEL])
def test_remote_model_selection_keeps_image_text_and_stream_contract(monkeypatch, model_name):
    requests = []
    text = r"식 \(3(x-2)=12\)을 푸시오."

    def respond(request, *, timeout):
        requests.append(request)
        assert timeout == 17
        frames = [
            {"choices": [{"delta": {"content": text}, "finish_reason": None}]},
            {"choices": [{"delta": {}, "finish_reason": "stop"}],
             "usage": {"prompt_tokens": 12, "completion_tokens": 9}},
        ]
        return BytesIO(("".join(f"data: {json.dumps(frame)}\n\n" for frame in frames)
                        + "data: [DONE]\n\n").encode())

    monkeypatch.setattr(llama, "urlopen", respond)
    with Backend(url="http://127.0.0.1:11434", timeout=17, model_name=model_name).connect() as client:
        events = list(client.stream(b"synthetic image", "그대로 전사", 128))
    assert len(requests) == 1
    assert requests[0].full_url == "http://127.0.0.1:11434/v1/chat/completions"
    payload = json.loads(requests[0].data)
    if model_name is None:
        assert "model" not in payload
    else:
        assert payload["model"] == model_name
    content = payload["messages"][0]["content"]
    assert content[0]["image_url"]["url"] == "data:image/png;base64,c3ludGhldGljIGltYWdl"
    assert content[1]["text"] == "그대로 전사"
    assert payload["stream"] is True
    assert payload["max_tokens"] == 128
    assert events[0] == {"type": "delta", "text": text}
    assert events[-1]["text"] == text
    assert events[-1]["finish_reason"] == "stop"
    assert events[-1]["usage"]["completion_tokens"] == 9


def test_remote_model_client_sends_bearer_key(monkeypatch):
    requests = []

    def respond(request, *, timeout):
        requests.append(request)
        return BytesIO(b'data: {"choices":[{"delta":{"content":"ok"},"finish_reason":"stop"}]}\n\n'
                        b'data: [DONE]\n\n')

    monkeypatch.setattr(llama, "urlopen", respond)
    with Backend(
        url="http://127.0.0.1:11434/v1",
        model_name=MODEL,
        api_key="shared-test-key",
    ).connect() as client:
        list(client.stream(b"synthetic image", "OCR", 16))
    assert requests[0].get_header("Authorization") == "Bearer shared-test-key"


@pytest.mark.parametrize("model_name", ["", "   ", 42])
def test_invalid_remote_model_names_are_rejected_without_connecting(model_name):
    with pytest.raises(ValueError, match="모델 이름"):
        Backend(url="http://127.0.0.1:11434/v1", model_name=model_name)


@pytest.mark.parametrize("configured", [None, "", "   ", MODEL])
def test_pipeline_and_metadata_use_same_configured_model(monkeypatch, tmp_path, configured):
    if configured is None:
        monkeypatch.delenv("DIDGO_QWEN_MODEL", raising=False)
    else:
        monkeypatch.setenv("DIDGO_QWEN_MODEL", configured)
    monkeypatch.setenv("DIDGO_QWEN_URL", "http://127.0.0.1:11434/v1")
    monkeypatch.setenv("DIDGO_MODEL_SERVER_API_KEY", "shared-test-key")
    monkeypatch.delenv("DIDGO_OMNIEDU_URL", raising=False)
    monkeypatch.setenv("DIDGO_OMNIEDU_MODEL", "omniedu-4b-ocr-lora")
    pipeline = build_qwen_pipeline()
    manager = OCRJobManager(tmp_path / "unused.sqlite3")
    expected = MODEL if configured == MODEL else "qwen3vl-4b-ocr-lora"
    assert pipeline.paddle.model_name == expected
    assert pipeline.paddle.url == "http://127.0.0.1:11434/v1"
    assert pipeline.paddle.api_key == pipeline.omni_backend.api_key == "shared-test-key"
    assert pipeline.condition_extractor is None
    assert pipeline.omni_backend.model_name == "omniedu-4b-ocr-lora"
    assert pipeline.omni_backend.url == pipeline.paddle.url
    assert manager.model_name == expected + "+omniedu-4b-ocr-lora"
    assert pipeline.primary_engine == "qwen"
    assert pipeline.orientation_detector is not None
    assert pipeline.layout_detector is None


def test_explicit_metadata_model_overrides_environment(monkeypatch, tmp_path):
    monkeypatch.setenv("DIDGO_QWEN_MODEL", MODEL)
    manager = OCRJobManager(tmp_path / "unused.sqlite3", model_name="explicit-model")
    assert manager.model_name == "explicit-model"


def test_photo_quality_uses_configured_remote_model(monkeypatch):
    requested = []
    monkeypatch.setenv("DIDGO_MODEL_SERVER_API_KEY", "shared-test-key")

    class Client:
        def __init__(self, url, **options):
            requested.append((url, options))

        def stream(self, *_args, **_options):
            yield {"type": "complete", "finish_reason": "stop", "text": json.dumps({
                "content_occluded": False, "content_cut_off": False,
            })}

    monkeypatch.setenv("DIDGO_QWEN_URL", "http://127.0.0.1:11434/v1")
    monkeypatch.setenv("DIDGO_QWEN_MODEL", MODEL)
    monkeypatch.setattr(quality, "LlamaClient", Client)
    monkeypatch.setattr(quality, "inspect_photo_quality", lambda _content: {
        "image_size": [640, 640], "analysis_size": [640, 640],
        "brightness_mean": 180, "bright_pixel_ratio": 0.1, "laplacian_variance": 100,
    })
    output = BytesIO()
    with Image.new("RGB", (8, 8), "white") as picture:
        picture.save(output, format="PNG")
    result = quality.check_photo_quality(output.getvalue())
    assert result["content_check"]["status"] == "checked"
    assert requested == [("http://127.0.0.1:11434/v1", {
        "timeout": 15, "model_name": MODEL, "api_key": "shared-test-key",
    })]


def test_live_check_cli_selects_hybrid_endpoints_without_running_models(monkeypatch):
    path = Path(__file__).resolve().parents[1] / "scripts/check_live_ocr_stream.py"
    spec = importlib.util.spec_from_file_location("remote_model_live_check", path)
    command = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(command)
    captured = []

    class StopBeforeRequests(Exception):
        pass

    def capture_app(_database, *, pipeline_factory, **_options):
        captured.append(pipeline_factory())
        raise StopBeforeRequests

    monkeypatch.setenv("DIDGO_QWEN_MODEL", "environment-model")
    monkeypatch.setattr(command, "create_submission_app", capture_app)
    monkeypatch.setattr(command, "load_dotenv", lambda *_args: None)
    monkeypatch.setattr("sys.argv", [
        "check_live_ocr_stream.py", "--qwen-url", "http://127.0.0.1:11434/v1",
        "--omniedu-url", "http://127.0.0.1:8091/v1",
    ])
    with pytest.raises(StopBeforeRequests):
        command.main()
    assert captured[0].paddle.model_name == "environment-model"
    assert captured[0].paddle.url == "http://127.0.0.1:11434/v1"
    assert captured[0].omni_backend.url == "http://127.0.0.1:8091/v1"


def test_live_check_rejects_retired_local_gguf_flags(monkeypatch):
    path = Path(__file__).resolve().parents[1] / "scripts/check_live_ocr_stream.py"
    spec = importlib.util.spec_from_file_location("remote_model_conflict_check", path)
    command = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(command)
    monkeypatch.setattr("sys.argv", [
        "check_live_ocr_stream.py", "--qwen-model", "unused.gguf",
        "--qwen-mmproj", "unused-mmproj.gguf", "--qwen-model-name", MODEL,
    ])
    with pytest.raises(SystemExit) as error:
        command.main()
    assert error.value.code == 2


@pytest.mark.parametrize('lines', [
    ['3/10-1/2*x<=12/10+1/3*x', '9/30-15x/30<=36/30+10x/30', '-27/30<=25x/30', 'x>=-27/25'],
    ['x=1'] * 6,
])
def test_work_photo_preserves_all_lines_in_a_completed_json_response(monkeypatch, lines):
    from app.tutor.work_photo import read_student_work

    text = json.dumps({'lines': [{'text': line, 'state': 'active'} for line in lines]}, indent=2)
    assert any(llama._repeating(text[:index]) for index in range(250, len(text) + 1))

    def respond(request, *, timeout):
        frames = [{'choices': [{'delta': {'content': character}, 'finish_reason': None}]} for character in text]
        frames.append({'choices': [{'delta': {}, 'finish_reason': 'stop'}]})
        return BytesIO(''.join('data: ' + json.dumps(frame) + '\n\n' for frame in frames).encode())

    monkeypatch.setattr(llama, 'urlopen', respond)
    image = BytesIO()
    Image.new('RGB', (8, 8), 'white').save(image, format='PNG')
    backend = Backend(url='http://localhost:11434', model_name=MODEL)
    assert [line.text for line in read_student_work(backend, image.getvalue())] == lines
