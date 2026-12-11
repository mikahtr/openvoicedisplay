"""Price of one openvoicedisplay_usage event in US dollars."""

from collections.abc import Mapping, Sequence
from typing import Any

# Token prices come from the bundled data of the genai-prices library (no network access, its
# auto-update is never started); the price rows of the options override it. $ per 1M tokens.
DEFAULT_PRICE_MINUTE = 0.0045  # $ per minute of audio (speech recognition)
DEFAULT_PRICE_WEB_SEARCH = 0.01  # $ per web search call, on top of the tokens


# providers tried when the library cannot tell the provider from the model name alone
PROVIDERS = (None, "openai", "google", "anthropic")


def warm_up() -> None:
    """Load the library's bundled price data (about 0.1 s); call it in the executor."""
    from genai_prices import data_snapshot

    data_snapshot.get_snapshot()


def _library_usd(data: Mapping[str, Any], model: str) -> float | None:
    """Dollars of the tokens by the library's bundled prices; None for a model it does not know
    (local models). Cached tokens are part of the input tokens."""
    from genai_prices import Usage, calc_price

    tokens_in = int(data.get("input_tokens") or 0)
    usage = Usage(
        input_tokens=tokens_in,
        cache_read_tokens=min(int(data.get("cached_tokens") or 0), tokens_in),
        output_tokens=int(data.get("output_tokens") or 0),
    )
    for provider in PROVIDERS:
        try:
            return float(
                calc_price(usage, model.removeprefix("models/"), provider_id=provider).total_price
            )
        except LookupError:
            continue
    return None


def _row(prices: Sequence[Mapping[str, Any]], model: str) -> Mapping[str, Any] | None:
    hits = [r for r in prices if model.startswith(str(r.get("model") or "\0"))]
    return max(hits, key=lambda r: len(r["model"])) if hits else None


def checked_prices(rows: Any) -> list[dict[str, Any]] | None:
    """The price table from the options form, or None if a row is unusable (no model name or a
    price that is not a number >= 0). A missing cached price stays out of the row."""
    if not isinstance(rows, list):
        return None
    out: list[dict[str, Any]] = []
    for row in rows:
        model = str(row.get("model") or "").strip() if isinstance(row, dict) else ""
        try:
            cleaned: dict[str, Any] = {
                "model": model,
                "input": float(row["input"]),
                "output": float(row["output"]),
                **({"cached": float(row["cached"])} if row.get("cached") not in (None, "") else {}),
            }
        except KeyError, TypeError, ValueError:
            return None
        if not model or any(v < 0 for k, v in cleaned.items() if k != "model"):
            return None
        out.append(cleaned)
    return out


def event_usd(
    data: Mapping[str, Any], prices: Sequence[Mapping[str, Any]], per_minute: float
) -> float | None:
    """Dollars of one event (audio seconds or tokens, plus `extra_usd`); None if neither a price row
    nor the library knows the model. A row wins; without a cached price its input price applies."""
    extra = float(data.get("extra_usd") or 0)
    if data.get("seconds"):
        return float(data["seconds"]) / 60 * per_minute + extra
    model = str(data.get("model") or "")
    row = _row(prices, model)
    if row is None:
        if not model or (usd := _library_usd(data, model)) is None:
            return None
        return (usd / 2 if data.get("flex") else usd) + extra
    tokens_in = int(data.get("input_tokens") or 0)
    cached = min(int(data.get("cached_tokens") or 0), tokens_in)
    cached_price = row.get("cached")
    usd = (
        (tokens_in - cached) * row["input"]
        + cached * (row["input"] if cached_price is None else cached_price)
        + int(data.get("output_tokens") or 0) * row["output"]
    ) / 1e6
    return (usd / 2 if data.get("flex") else usd) + extra
