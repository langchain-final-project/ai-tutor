"""Shared atomic spending cap for Terra and SOL, including uncertain/failed calls."""

from contextlib import closing
from decimal import Decimal, ROUND_CEILING
from pathlib import Path
import re
import sqlite3
from uuid import uuid4


NANOS_PER_USD = 1_000_000_000
LIMIT_NANOS = 4 * NANOS_PER_USD
MAX_LIMIT_NANOS = 8 * NANOS_PER_USD
# At most 20k input tokens (even all 12h cache writes) + 8192 output tokens.
RESERVATION_NANOS = 150_000_000
MODEL_RATE_FACTORS = {'gpt-6.1-terra': 1, 'gpt-6.2-sol': 2}


def parse_budget_limit(value: str) -> int:
    """An unset override retains the team default. Never round a cap up."""
    if not value:
        return LIMIT_NANOS
    if re.fullmatch(r"[0-9]+(?:\.[0-9]{1,9})?", value):
        amount = Decimal(value)
        if amount <= MAX_LIMIT_NANOS // NANOS_PER_USD:
            return int(amount * NANOS_PER_USD)
    raise ValueError("DIDGO_TERRA_BUDGET_LIMIT_USD는 0~8달러 범위로 설정해 주세요.")


def model_rate_factor(model):
    try:
        return MODEL_RATE_FACTORS[model]
    except (KeyError, TypeError):
        raise ValueError('지원하지 않는 모델의 비용은 추정하지 않습니다.') from None


class TerraBudgetExceeded(RuntimeError):
    pass


class TerraBudget:
    def __init__(self, path, *, limit_nanos=LIMIT_NANOS):
        if type(limit_nanos) is not int or not 0 <= limit_nanos <= MAX_LIMIT_NANOS:
            raise ValueError("모델 예산 한도가 올바르지 않습니다.")
        self.path, self.limit = Path(path), limit_nanos

    def connect(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.path, timeout=15, isolation_level=None)
        connection.execute("""CREATE TABLE IF NOT EXISTS terra_vision_spend (
            id TEXT PRIMARY KEY, amount_nanos INTEGER NOT NULL,
            state TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""")
        return connection

    def import_prior_usage(self, amount_usd, *, reference, reserved=False):
        """Import an audited cumulative total once, without issuing any API calls."""
        value = Decimal(str(amount_usd))
        if not value.is_finite() or value < 0:
            raise ValueError("기존 사용액이 올바르지 않습니다.")
        amount = int((value * 1_000_000_000).to_integral_value(rounding=ROUND_CEILING))
        with closing(self.connect()) as connection:
            connection.execute("INSERT OR IGNORE INTO terra_vision_spend VALUES (?, ?, ?, CURRENT_TIMESTAMP)",
                               ("prior:" + reference, amount, "reserved" if reserved else "imported"))

    def reserve(self, *, model='gpt-6.1-terra'):
        reservation = RESERVATION_NANOS * model_rate_factor(model)
        with closing(self.connect()) as connection:
            connection.execute("BEGIN IMMEDIATE")
            used = connection.execute("SELECT COALESCE(SUM(amount_nanos),0) FROM terra_vision_spend").fetchone()[0]
            if used + reservation > self.limit:
                connection.rollback()
                limit_usd = Decimal(self.limit) / NANOS_PER_USD
                raise TerraBudgetExceeded(f"모델 공유 ${limit_usd:f} 예산 한도에 도달해 요청을 중단했습니다.")
            ticket = uuid4().hex
            connection.execute("INSERT INTO terra_vision_spend(id,amount_nanos,state) VALUES (?,?,'reserved')",
                               (ticket, reservation))
            connection.commit()
            return ticket

    @staticmethod
    def estimate_nanos(usage, *, model):
        """Unknown billing retains the reservation. Rates: USD per million tokens.

        Input 1, cached .05, 30m write 1.25, 12h write 2.50, output 5.
        See https://developers.openai.com/api/docs/models/gpt-6.1-terra
        """
        factor = model_rate_factor(model)
        if not isinstance(usage, dict):
            return
        incoming, outgoing = usage.get("input_tokens"), usage.get("output_tokens")
        details = usage.get("input_tokens_details") or {}
        if not isinstance(details, dict):
            return
        cached, written = details.get("cached_tokens", 0), details.get("cache_write_tokens", 0)
        counts = (incoming, outgoing, cached, written)
        if any(type(v) is not int or v < 0 for v in counts):
            return
        if incoming > 20_000 or outgoing > 8192 or cached + written > incoming:
            return
        # Charge the highest supported write rate if TTL breakdown is unavailable.
        writes = details.get("cache_write_tokens_details") or {}
        if not isinstance(writes, dict):
            return
        short, long = writes.get("ttl_30m_tokens", 0), writes.get("ttl_12h_tokens", 0)
        if any(type(v) is not int or v < 0 for v in (short, long)) or short + long > written:
            return
        long += written - short - long
        amount = ((incoming - cached - written) * 1000 + cached * 50
                  + short * 1250 + long * 2500 + outgoing * 5000)
        # SOL Standard rates are twice Terra's, including cached input and writes.
        # https://developers.openai.com/api/docs/models/gpt-6.2-sol
        amount *= factor
        if amount > RESERVATION_NANOS * factor:
            return
        return amount

    def settle(self, ticket, usage, *, model='gpt-6.1-terra'):
        amount = self.estimate_nanos(usage, model=model)
        if amount is None:
            return
        with closing(self.connect()) as connection:
            connection.execute("UPDATE terra_vision_spend SET amount_nanos=?,state='settled' WHERE id=? AND state='reserved' AND amount_nanos>=?",
                               (amount, ticket, amount))

    def snapshot(self):
        with closing(self.connect()) as connection:
            spent, reserved = connection.execute("""SELECT
                COALESCE(SUM(CASE WHEN state!='reserved' THEN amount_nanos ELSE 0 END),0),
                COALESCE(SUM(CASE WHEN state='reserved' THEN amount_nanos ELSE 0 END),0)
                FROM terra_vision_spend""").fetchone()
        return {"limit_usd": self.limit / 1e9, "estimated_spent_usd": spent / 1e9,
                "reserved_or_unknown_usd": reserved / 1e9,
                "remaining_usd": max(0, self.limit - spent - reserved) / 1e9}
