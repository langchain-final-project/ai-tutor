from concurrent.futures import ThreadPoolExecutor
from io import BytesIO

from PIL import Image
import pytest

from app.ocr.terra import MODEL, TerraVisionClient, TerraVisionError
from app.ocr.terra_budget import RESERVATION_NANOS, TerraBudget, TerraBudgetExceeded
from app.ocr.visual_preparation import prepare_image_visual


def bundle():
    out = BytesIO()
    Image.new("RGB", (100, 80), "red").save(out, "PNG")
    return prepare_image_visual(out.getvalue())


def test_budget_import_idempotent_cache_writes_and_unknown_failures(tmp_path):
    budget = TerraBudget(tmp_path / "budget.sqlite")
    budget.import_prior_usage("0.28700125", reference="old-success")
    budget.import_prior_usage("0.28700125", reference="old-success")
    budget.import_prior_usage("0.15", reference="old-503", reserved=True)
    ticket = budget.reserve()
    budget.settle(ticket, {"input_tokens": 2000, "output_tokens": 100,
                           "input_tokens_details": {"cached_tokens": 100, "cache_write_tokens": 1000,
                             "cache_write_tokens_details": {"ttl_30m_tokens": 600, "ttl_12h_tokens": 400}}})
    snapshot = budget.snapshot()
    assert snapshot["estimated_spent_usd"] == pytest.approx(.28700125 + .003155)
    assert snapshot["reserved_or_unknown_usd"] == .15
    ticket = budget.reserve()
    budget.settle(ticket, {"input_tokens": "unknown"})
    assert budget.snapshot()["reserved_or_unknown_usd"] == .3


def test_reservations_are_atomic_and_never_exceed_limit(tmp_path):
    budget = TerraBudget(tmp_path / "budget.sqlite", limit_nanos=2 * RESERVATION_NANOS)
    budget.snapshot()  # Initialize before concurrent workers.

    def reserve(_):
        try:
            return budget.reserve()
        except TerraBudgetExceeded:
            return None

    with ThreadPoolExecutor(max_workers=8) as pool:
        tickets = list(pool.map(reserve, range(8)))
    assert len([t for t in tickets if t]) == 2
    assert budget.snapshot()["remaining_usd"] == 0


def test_client_only_sends_prepared_images_and_prompt_and_keeps_failed_reservation(monkeypatch, tmp_path):
    budget = TerraBudget(tmp_path / "budget.sqlite")
    monkeypatch.setattr(TerraVisionClient, "budget", lambda _: budget)
    calls = []

    def request(self, endpoint, payload):
        calls.append((endpoint, payload))
        if endpoint.endswith("input_tokens"):
            return {"input_tokens": 1000}
        raise TerraVisionError("HTTP 503")

    monkeypatch.setattr(TerraVisionClient, "_request", request)
    with pytest.raises(TerraVisionError, match="503"):
        TerraVisionClient("fake-key").analyze(bundle())
    assert [c[0] for c in calls] == ["/responses/input_tokens", "/responses"]
    payload = calls[1][1]
    assert payload["model"] == MODEL and payload["store"] is False
    assert "tools" not in payload
    assert len([p for p in payload["input"][0]["content"] if p["type"] == "input_image"]) == 1
    assert budget.snapshot()["reserved_or_unknown_usd"] == .15


def test_completed_reply_settles_cached_usage_and_keeps_raw_reading(monkeypatch, tmp_path):
    budget = TerraBudget(tmp_path / "budget.sqlite")
    monkeypatch.setattr(TerraVisionClient, "budget", lambda _: budget)
    raw_text = '{"visual_facts":[]}'

    def request(self, endpoint, payload):
        if endpoint.endswith("input_tokens"):
            return {"input_tokens": 2247}
        return {"id": "test-response", "model": MODEL, "status": "completed",
                "usage": {"input_tokens": 2247, "output_tokens": 1141,
                          "input_tokens_details": {"cached_tokens": 0, "cache_write_tokens": 2244,
                            "cache_write_tokens_details": {"ttl_30m_tokens": 2244, "ttl_12h_tokens": 0}}},
                "output": [{"type": "message", "content": [{"type": "output_text", "text": raw_text}]}]}

    monkeypatch.setattr(TerraVisionClient, "_request", request)
    response = TerraVisionClient("fake-key").analyze(bundle())
    assert response["text"] == raw_text and response["status"] == "completed"
    assert response["content_accuracy_verified"] is False
    assert budget.snapshot()["estimated_spent_usd"] == .008513
    assert budget.snapshot()["reserved_or_unknown_usd"] == 0


@pytest.mark.parametrize("count", [None, True, -1, 20_001])
def test_invalid_preflight_never_generates(monkeypatch, tmp_path, count):
    endpoints, samples = [], []
    monkeypatch.setenv('DIDGO_PERF_LOG', '1')
    monkeypatch.setattr('app.performance.emit', samples.append)

    def request(self, endpoint, payload):
        endpoints.append(endpoint)
        return {"input_tokens": count}

    monkeypatch.setattr(TerraVisionClient, "_request", request)
    monkeypatch.setattr(TerraVisionClient, "budget", lambda _: pytest.fail("must not reserve"))
    with pytest.raises(TerraVisionError):
        TerraVisionClient("fake-key").analyze(bundle())
    assert endpoints == ["/responses/input_tokens"]
    event, = samples
    counts = event['counts']
    assert event['flow'] == 'ocr-model'
    assert counts['input_token_calls'] == counts['model_attempts'] == counts['preflight_rejections'] == 1
    assert counts['generation_calls'] == counts['terra_calls'] == counts['unreported_calls'] == 0


@pytest.mark.parametrize("client", [TerraVisionClient("", True), TerraVisionClient("fake-key", False)])
def test_missing_key_or_disabled_never_calls_network(monkeypatch, client):
    monkeypatch.setattr(TerraVisionClient, "_request", lambda *a: pytest.fail("network call"))
    with pytest.raises(TerraVisionError):
        client.analyze(bundle())


def test_http_error_retains_machine_code_without_provider_message_or_key(monkeypatch):
    from urllib.error import HTTPError
    payload = b'{"error":{"code":"insufficient_quota","message":"private student text and secret-key"}}'

    def failed(*args, **kwargs):
        raise HTTPError("https://api.openai.com/v1/responses", 429, "private", {}, BytesIO(payload))

    monkeypatch.setattr("app.ocr.terra.urlopen", failed)
    with pytest.raises(TerraVisionError) as captured:
        TerraVisionClient("secret-key")._request("/responses", {})
    assert "429" in str(captured.value) and "insufficient_quota" in str(captured.value)
    assert "private" not in str(captured.value) and "secret-key" not in str(captured.value)
