"""Shared budgeted Terra transport for visual tutoring and legacy crop experiments."""

from dataclasses import dataclass, field
import json
import os
import re
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from dotenv import dotenv_values

from .terra_budget import TerraBudget, TerraBudgetExceeded
from .visual_preparation import draft_vision_request


ROOT = Path(__file__).resolve().parents[3]
MODEL = "gpt-6.1-terra"


class TerraVisionError(RuntimeError):
    pass


@dataclass(frozen=True)
class TerraVisionClient:
    api_key: str = field(default="", repr=False)
    enabled: bool = True
    timeout: float = 120
    budget_path: str = ""

    @classmethod
    def from_env(cls):
        local = dotenv_values(ROOT / ".env")

        def setting(name, default=""):
            return str(os.getenv(name, local.get(name) or default)).strip()

        try:
            timeout = float(setting("DIDGO_TERRA_TIMEOUT", "120"))
            if not 1 <= timeout <= 180:
                raise ValueError
        except ValueError:
            raise TerraVisionError("DIDGO_TERRA_TIMEOUT은 1~180초로 설정해 주세요.") from None
        config_path = ROOT / ".venv/terra-budget-config.json"
        try:
            shared = json.loads(config_path.read_text(encoding="utf-8")) if config_path.exists() else {}
            budget_path = setting("DIDGO_TERRA_BUDGET_PATH", shared.get("budget_path", ""))
        except (ValueError, TypeError, AttributeError, OSError):
            raise TerraVisionError("Terra 예산 장부 설정을 확인해 주세요.") from None
        return cls(setting("OPENAI_API_KEY"), setting("DIDGO_TERRA_ENABLED", "1") == "1", timeout, budget_path)

    def budget(self):
        return TerraBudget(ROOT / self.budget_path if self.budget_path else ROOT / ".venv/terra-vision-budget.sqlite3")

    def _request(self, endpoint, payload):
        request = Request("https://api.openai.com/v1" + endpoint,
                          data=json.dumps(payload, allow_nan=False).encode("utf-8"),
                          headers={"Authorization": "Bearer " + self.api_key, "Content-Type": "application/json"})
        try:
            with urlopen(request, timeout=self.timeout) as response:
                result = json.load(response)
        except HTTPError as error:
            # Keep only the machine error code. Provider prose may contain input or credentials.
            code = None
            try:
                detail = json.loads(error.read(8192)).get("error")
                candidate = detail.get("code") if isinstance(detail, dict) else None
                if isinstance(candidate, str) and re.fullmatch(r"[a-z][a-z0-9_]{0,79}", candidate):
                    code = candidate
            except (ValueError, AttributeError, OSError):
                pass
            suffix = f", code={code}" if code else ""
            raise TerraVisionError(f"Terra API 요청에 실패했습니다. (HTTP {error.code}{suffix})") from None
        except (URLError, OSError):
            raise TerraVisionError("Terra API에 연결하지 못했습니다.") from None
        except (ValueError, TypeError):
            raise TerraVisionError("Terra API 응답 형식을 확인하지 못했습니다.") from None
        if not isinstance(result, dict):
            raise TerraVisionError("Terra API 응답은 객체여야 합니다.")
        return result

    def analyze(self, bundle):
        return self.generate_response(draft_vision_request(bundle, "terra"))

    def generate_response(self, payload):
        """Shared budgeted transport for OCR experiments and visual tutor turns."""
        if not self.enabled:
            raise TerraVisionError("Terra 그림 판독이 비활성화되어 있습니다.")
        if not self.api_key:
            raise TerraVisionError("프로젝트 .env의 OPENAI_API_KEY를 설정해 주세요.")
        if payload.get("model") != MODEL or not 0 < payload.get("max_output_tokens", 0) <= 8192:
            raise TerraVisionError("시각 모델 또는 출력 토큰 설정을 확인해 주세요.")
        count_payload = {key: payload[key] for key in ("model", "input", "instructions", "text") if key in payload}
        count = self._request("/responses/input_tokens", count_payload).get("input_tokens")
        if type(count) is not int or not 0 < count <= 20_000:
            raise TerraVisionError("그림 입력 토큰을 확인하지 못했거나 20,000개를 초과했습니다.")
        budget = self.budget()
        try:
            ticket = budget.reserve()
        except TerraBudgetExceeded as error:
            raise TerraVisionError(str(error)) from None
        # A transport failure retains its reservation. Never retry automatically.
        response = self._request("/responses", payload)
        usage = response.get("usage")
        budget.settle(ticket, usage)
        text = "\n".join(part["text"] for item in (response.get("output") or [])
                         if isinstance(item, dict) and item.get("type") == "message"
                         for part in (item.get("content") or [])
                         if isinstance(part, dict) and part.get("type") == "output_text" and isinstance(part.get("text"), str))
        return {"model": response.get("model"), "response_id": response.get("id"),
                "status": response.get("status"), "text": text, "usage": usage,
                "incomplete_details": response.get("incomplete_details"),
                "content_accuracy_verified": False}
