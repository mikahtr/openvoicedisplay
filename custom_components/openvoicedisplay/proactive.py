"""Proactivity core: whether an unprompted output is worth it, learned from the user's reactions.

A module describes the moment as small discrete features (most important first) plus a prior: how
likely the output helps by its own rule. Each (kind, bucket) keeps counts of helpful and not helpful
outcomes. A bucket's estimate is smoothed towards the next coarser bucket (without its last
feature), the coarsest towards the prior, so few samples fall back to coarser evidence. Pure
functions on a plain dict
`{"counts": {kind: {bucket: [helpful, not_helpful]}}, "never": [kind, ...]}`."""

from typing import Any

from homeassistant.core import HomeAssistant

from .const import DOMAIN
from .store import LockedStore

STORE_VERSION = 1
STORE_KEY = f"{DOMAIN}.proactive"
DEFAULT: dict[str, Any] = {"counts": {}, "never": []}

STRENGTH = 3.0  # pseudo-samples a parent estimate (or the prior) is worth
SPEAK_FROM = 0.6  # expected helpfulness for speaking
SHOW_FROM = 0.3  # for a quiet, tappable hint; below it nothing happens
HELPFUL = {"acted"}
NOT_HELPFUL = {"declined", "ignored", "acted_unasked"}  # the last: the output was not needed


def _buckets(features: dict[str, str]) -> list[str]:
    """Bucket keys from the coarsest (all features dropped) to the finest."""
    items = [f"{k}={v}" for k, v in features.items()]
    return ["|".join(items[:n]) for n in range(len(items) + 1)]


def estimate(d: dict[str, Any], kind: str, features: dict[str, str], prior: float) -> float:
    """Each level adds only the samples its finer level does not contain, so none counts twice."""
    counts = d["counts"].get(kind, {})
    buckets = [counts.get(b, (0, 0)) for b in _buckets(features)]
    p = prior
    for i, (helpful, not_helpful) in enumerate(buckets):
        if i + 1 < len(buckets):
            helpful -= buckets[i + 1][0]
            not_helpful -= buckets[i + 1][1]
        p = (helpful + STRENGTH * p) / (helpful + not_helpful + STRENGTH)
    return p


def decide(d: dict[str, Any], kind: str, features: dict[str, str], prior: float) -> str:
    """Speak, show quietly or skip."""
    if kind in d["never"]:
        return "skip"
    p = estimate(d, kind, features, prior)
    return "speak" if p >= SPEAK_FROM else "show" if p >= SHOW_FROM else "skip"


def record(d: dict[str, Any], kind: str, features: dict[str, str], outcome: str) -> None:
    """Count an outcome: acted, declined, ignored or acted_unasked."""
    if outcome not in HELPFUL | NOT_HELPFUL:
        raise ValueError(f"unknown outcome: {outcome}")
    index = 0 if outcome in HELPFUL else 1
    kind_counts = d["counts"].setdefault(kind, {})
    for bucket in _buckets(features):
        kind_counts.setdefault(bucket, [0, 0])[index] += 1


def make_store(hass: HomeAssistant) -> LockedStore:
    """The one small, versioned store of everything learned (call `load` before use)."""
    return LockedStore(hass, STORE_VERSION, STORE_KEY, DEFAULT)
