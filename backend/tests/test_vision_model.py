from io import BytesIO
import json

import pytest

from app.tutor import vision_model
from app.tutor.session_model import TutorModelError


PNG = b"\x89PNG\r\n\x1a\nsample"


@pytest.mark.parametrize(("provider", "url", "response", "content_key", "image_type"), [
    ("openai", "https://api.openai.com/v1/responses",
     {"status": "completed", "output": [{"type": "message", "content": [
         {"type": "output_text", "text": "<think>private</think>그림을 확인해요."}]}], "usage": {"input_tokens": 20}},
     "input", "input_image"),
    ("anthropic", "https://api.anthropic.com/v1/messages",
     {"stop_reason": "end_turn", "content": [{"type": "thinking", "thinking": "private"},
        {"type": "text", "text": "그림을 확인해요."}], "usage": {"input_tokens": 20}},
     "messages", "image"),
    ("openai-compatible", "http://127.0.0.1:18191/v1/chat/completions",
     {"choices": [{"finish_reason": "stop", "message": {"content": "그림을 확인해요.", "reasoning_content": "private"}}],
      "usage": {"input_tokens": 20}}, "messages", "image_url"),
])
def test_images_sent_as_provider_messages_and_only_visible_text_returned(
    monkeypatch, provider, url, response, content_key, image_type,
):
    sent = []
    def send(request, timeout):
        sent.append(request)
        return BytesIO(json.dumps(response).encode())

    monkeypatch.setattr(vision_model._HTTP, "open", send)
    reply = vision_model.generate_response(
        provider=provider, model="test-model", instruction="Do not expose work", text="Inspect this PNG",
        images=(PNG,), url="http://127.0.0.1:18191/v1" if provider == "openai-compatible" else None, api_key="test",
    )
    assert reply.text == "그림을 확인해요."
    assert reply.usage == {"input_tokens": 20}
    assert sent[0].full_url == url
    payload = json.loads(sent[0].data)
    assert payload[content_key][-1]["content"][1]["type"] == image_type
    if provider == "openai":
        assert payload["store"] is False


def test_incomplete_model_response_is_reported_as_failure(monkeypatch):
    monkeypatch.setattr(vision_model._HTTP, "open", lambda *_args, **_kwargs: BytesIO(
        b'{"status":"incomplete","output":[{"type":"message","content":[{"type":"output_text","text":"partial"}]}]}'
    ))
    with pytest.raises(TutorModelError, match="완료된 응답"):
        vision_model.generate_response(
            provider="openai", model="test-model", instruction="test", text="test", api_key="test",
        )


def test_reference_hint_replaces_a_model_answer(monkeypatch):
    monkeypatch.setenv("DIDGO_VISION_PROVIDER", "openai")
    monkeypatch.setattr(vision_model, "generate_response", lambda **_: vision_model.ModelReply("정답은 x=3이에요.", {}))
    hint = vision_model.generate_visual_help(PNG, "", mode="hint")
    assert "3" not in hint and hint.endswith("?")
    assert "x=3" in vision_model.generate_visual_help(PNG, "", mode="explain")


def test_remote_insecure_endpoint_rejected_before_request():
    with pytest.raises(TutorModelError, match="주소"):
        vision_model.generate_response(
            provider="openai-compatible", model="test", instruction="test", text="test",
            url="http://example.com/v1",
        )


@pytest.mark.parametrize('model,status', [('unexpected', 'completed'), ('gpt-6.2-sol', 'incomplete')])
def test_solver_reference_rejects_a_different_model_or_partial_answer(monkeypatch, model, status):
    monkeypatch.setenv('DIDGO_VISION_PROVIDER', 'solver')
    monkeypatch.setenv('DIDGO_SOLVER_MODEL', 'gpt-6.2-sol')
    monkeypatch.setattr('app.ocr.terra.TerraVisionClient.generate_response',
                        lambda *_: dict(model=model, status=status, text='unverified'))
    with pytest.raises(TutorModelError, match='완료된 응답'):
        vision_model.generate_visual_help(PNG, '', mode='explain')
