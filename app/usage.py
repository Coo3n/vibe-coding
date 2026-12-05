"""Учёт фактических токенов API и публичная оценка стоимости."""

from decimal import Decimal

PRICING_SOURCE = "https://docs.z.ai/guides/overview/pricing"
# Публичный ориентир GLM-5.3-Flash, проверен 05.12.2026; не тариф WB.
INPUT_RATE = Decimal("0.15")
CACHED_RATE = Decimal("0.03")
OUTPUT_RATE = Decimal("0.50")
MILLION = Decimal(1_000_000)


class UsageLedger:
    def __init__(self, model):
        self.estimate_enabled = model == "coder"
        self.entries = []

    def record(self, phase, usage):
        usage = usage if isinstance(usage, dict) else {}
        entry = {"phase": phase}
        for field in ("prompt_tokens", "completion_tokens", "total_tokens"):
            value = usage.get(field)
            entry[field] = value if type(value) is int and value >= 0 else None
        details = usage.get("prompt_tokens_details")
        cached = details.get("cached_tokens", 0) if isinstance(details, dict) else 0
        prompt = entry["prompt_tokens"]
        entry["cached_tokens"] = (
            cached if type(cached) is int and cached >= 0
            and (prompt is None or cached <= prompt) else None
        )
        self.entries.append(entry)

    def compact(self, start=0):
        entries = self.entries[start:]

        def count(field):
            values = [entry[field] for entry in entries]
            return f"{sum(values):,}" if all(value is not None for value in values) else "н/д"

        cost = Decimal(0)
        for entry in entries:
            prompt, cached, output = (entry[key] for key in
                                      ("prompt_tokens", "cached_tokens", "completion_tokens"))
            if not self.estimate_enabled or None in (prompt, cached, output):
                cost = None
                break
            cost += ((prompt - cached) * INPUT_RATE + cached * CACHED_RATE
                     + output * OUTPUT_RATE) / MILLION
        price = f"≈${cost:.6f}" if cost is not None else "≈$ н/д"
        return f"↑ {count('prompt_tokens')} · ↓ {count('completion_tokens')} · {price}"
