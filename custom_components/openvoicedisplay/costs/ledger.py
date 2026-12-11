"""The books of today plus the last days, and the level a cost amount is at."""

from collections.abc import Callable, Mapping
from typing import Any

HISTORY_DAYS = 60
LEVELS = ("ok", "notice", "save", "stop")


def level_for(usd: float, limit: float, percents: tuple[float, float, float]) -> str:
    """Highest level whose threshold (percent of the daily limit) the amount has reached."""
    reached = [usd >= limit * p / 100 for p in percents]
    return LEVELS[sum(reached)]


class Ledger:
    """Cost of one local day per source, persisted as a dict (`as_dict`)."""

    def __init__(self, data: Mapping[str, Any] | None = None) -> None:
        data = data or {}
        self.day: str = data.get("day", "")
        self.usd: float = data.get("usd", 0.0)
        self.sources: dict[str, dict[str, Any]] = data.get("sources", {})
        self.unpriced: dict[str, int] = data.get("unpriced", {})  # model -> calls without price
        self.history: list[dict[str, Any]] = data.get("history", [])
        self.braked: bool = data.get("braked", False)  # the brake was set by the cost level

    def roll(self, day: str, level_of: Callable[[float], str]) -> bool:
        """Start the new day; the finished one goes to the history. False if it is still `day`."""
        if day == self.day:
            return False
        if self.day:
            self.history.append(
                {
                    "day": self.day,
                    "usd": round(self.usd, 6),
                    "level": level_of(self.usd),
                    "sources": {n: round(s["usd"], 6) for n, s in self.sources.items()},
                }
            )
            del self.history[:-HISTORY_DAYS]
        self.day, self.usd, self.sources, self.unpriced = day, 0.0, {}, {}
        return True

    def book(self, source: str, model: str, usd: float | None, data: Mapping[str, Any]) -> None:
        s = self.sources.setdefault(
            source, {"calls": 0, "input": 0, "cached": 0, "output": 0, "seconds": 0.0, "usd": 0.0}
        )
        s["calls"] += 1
        s["input"] += int(data.get("input_tokens") or 0)
        s["cached"] += int(data.get("cached_tokens") or 0)
        s["output"] += int(data.get("output_tokens") or 0)
        s["seconds"] = round(s["seconds"] + float(data.get("seconds") or 0), 1)
        if usd is None:
            self.unpriced[model] = self.unpriced.get(model, 0) + 1
            return
        s["usd"] = round(s["usd"] + usd, 6)
        self.usd = round(self.usd + usd, 6)

    def as_dict(self) -> dict[str, Any]:
        return {
            "day": self.day,
            "usd": self.usd,
            "sources": self.sources,
            "unpriced": self.unpriced,
            "history": self.history,
            "braked": self.braked,
        }
