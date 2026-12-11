"""Memory logic (commands remember, forget, consolidate, state).

Data lives in HA's storage (a Store for the facts, a second one for the backups) instead of
files; commands run one at a time.
"""

import datetime as dt
import math
import uuid
from collections.abc import Callable
from typing import Any, Protocol

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from ...const import DOMAIN
from ...store import VersionedStore
from ...texts import text
from .embeddings import OPENAI_SOURCE, Embedder

FORGET_MAX = 5
# below the source's forget threshold (umbrella term): offer the closest facts for a second call
SUGGESTIONS = 3
BACKUPS = 7
CONSOLIDATE_MIN_FACTS = 10
LIST_MAX_CHARS = 6000  # ~1,500 prompt tokens; beyond that the oldest facts leave the list
HISTORY_HOURS, HISTORY_MAX, HISTORY_ANSWER_CHARS = 48, 12, 200

STORE_VERSION = 2


class Client(Protocol):
    embedder: Embedder

    async def extract(self, question: str, answer: str, today: str) -> dict[str, Any]: ...
    async def consolidate(self, facts: list[dict[str, str]], today: str) -> dict[str, Any]: ...


def cos(a: list[float], b: list[float]) -> float:
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(x * x for x in b))
    if not na or not nb:
        return 0.0
    return sum(x * y for x, y in zip(a, b, strict=False)) / (na * nb)


def new_id() -> str:
    return uuid.uuid4().hex[:8]


def _date(date: Any, old: dict[str, Any] | None, today: str) -> str:
    if date and str(date).strip():
        try:
            dt.date.fromisoformat(str(date))
            return str(date)
        except ValueError:
            pass
    return old["date"] if old else today


class Memory:
    def __init__(
        self, hass: HomeAssistant, key: str, now: Callable[[], dt.datetime] = dt_util.now
    ) -> None:
        self._store = VersionedStore(
            hass,
            STORE_VERSION,
            f"{DOMAIN}.memory.{key}",
            {1: lambda data: data},  # v2 keys are read in load
        )
        # apart from the facts (a damaged main file must not take the backups with it) and
        # written only when consolidating (keeps every remembered turn a small write)
        self._backups = VersionedStore(hass, 1, f"{DOMAIN}.memory.{key}.backups")
        self._now = now
        self.facts: list[dict[str, Any]] = []
        self.history: list[dict[str, str]] = []
        self.backups: list[list[dict[str, Any]]] = []
        self.changed = ""  # facts changed (ISO time)
        self.consolidated = ""  # last consolidation (ISO time)
        self.embeddings = OPENAI_SOURCE  # source of the stored vectors (embeddings.py)

    # --- storage ------------------------------------------------------------------------------

    async def async_load(self) -> None:
        data = await self._store.async_load() or {}
        self.facts = data.get("facts", [])
        self.history = data.get("history", [])
        self.changed = data.get("changed", "")
        self.consolidated = data.get("consolidated", "")
        self.embeddings = data.get("embeddings", OPENAI_SOURCE)
        backups = await self._backups.async_load()
        self.backups = (backups or {}).get("backups", [])
        if "deleted" in data:  # older versions kept forgotten facts with their text
            await self.async_save_now()

    def _data(self) -> dict[str, Any]:
        return {
            "facts": self.facts,
            "history": self.history,
            "changed": self.changed,
            "consolidated": self.consolidated,
            "embeddings": self.embeddings,
        }

    async def async_save_now(self) -> None:
        """Written at once, like mem.py (the server has had power losses)."""
        await self._store.async_save(self._data())

    async def _embedder(self, client: Client) -> Embedder:
        """The client's embedder; facts embedded by another source are embedded again first."""
        e = client.embedder
        if e.source != self.embeddings:
            if self.facts:
                vectors = await e.embed([f["text"] for f in self.facts])
                self.facts = [{**f, "emb": v} for f, v in zip(self.facts, vectors, strict=True)]
            self.embeddings = e.source
            await self.async_save_now()
        return e

    def _stamp(self) -> str:
        return dt_util.as_utc(self._now()).isoformat()  # UTC: compared as strings

    def _facts_changed(self, facts: list[dict[str, Any]]) -> None:
        self.facts = facts
        self.changed = self._stamp()

    # --- commands -----------------------------------------------------------------------------

    async def forget(
        self, client: Client, topic: str, today: str, language: str | None = None
    ) -> str:
        topic = topic.strip()
        if not topic:
            raise ValueError("topic is empty")
        if not self.facts:
            return text(language, "memory.nothing_found")
        e = await self._embedder(client)
        q = (await e.embed([topic]))[0]
        ranked = sorted(((cos(q, f["emb"]), f) for f in self.facts), key=lambda x: -x[0])
        gone = [f for s, f in ranked if s >= e.forget_min][:FORGET_MAX]
        if not gone:
            near = [f for s, f in ranked if s >= e.suggest_min][:SUGGESTIONS]
            if not near:
                return text(language, "memory.nothing_found")
            suggestions = "; ".join(f'"{f["text"]}"' for f in near)
            return text(language, "memory.suggest", suggestions=suggestions)
        gone_ids = {f["id"] for f in gone}
        self._facts_changed([f for f in self.facts if f["id"] not in gone_ids])
        self.history = []  # otherwise the forgotten would stay in the prompt for up to 48 h
        await self.async_save_now()
        # forgotten means gone: also from the copies taken before each consolidation
        backups = [[f for f in b if cos(q, f["emb"]) < e.forget_min] for b in self.backups]
        if backups != self.backups:
            self.backups = backups
            await self._backups.async_save({"backups": self.backups})
        return text(language, "memory.deleted", facts="; ".join(f["text"] for f in gone))

    async def clear(self) -> None:
        """Everything remembered, the conversation history and the backups."""
        self._facts_changed([])
        self.history, self.backups = [], []
        await self.async_save_now()
        await self._backups.async_save({"backups": []})

    async def remember(self, client: Client, question: str, answer: str, today: str) -> int:
        out = await client.extract(question, answer, today)
        if out["sensitive"]:
            return 0
        self._append_history(question, answer)
        new = [" ".join(t.split()) for t in out["facts"] if t.strip()]
        if not new:
            await self.async_save_now()
            return 0
        e = await self._embedder(client)
        embs = await e.embed(new)
        facts = list(self.facts)
        stored = 0
        for fact, emb in zip(new, embs, strict=False):
            if any(cos(emb, f["emb"]) >= e.duplicate for f in facts):
                continue
            facts.append({"id": new_id(), "text": fact, "date": today, "emb": emb, "new": True})
            stored += 1
        if stored:
            self._facts_changed(facts)
        await self.async_save_now()
        return stored

    def _append_history(self, question: str, answer: str) -> None:
        answer = " ".join(answer.split())
        if len(answer) > HISTORY_ANSWER_CHARS:
            answer = answer[:HISTORY_ANSWER_CHARS].rsplit(" ", 1)[0] + " …"
        self.history.append(
            {
                "time": self._now().isoformat(timespec="minutes"),
                "question": " ".join(question.split()),
                "answer": answer,
            }
        )
        self.history = self.history[-HISTORY_MAX:]

    async def consolidate(self, client: Client, today: str, cleanup: bool = False) -> int:
        embed = (await self._embedder(client)).embed  # first: kept facts keep their vectors
        before = list(self.facts)
        if not before:
            return 0
        if self.consolidated and self.changed and self.changed <= self.consolidated:
            return len(before)  # nothing remembered or forgotten since: no model call
        out = await client.consolidate(
            [{"text": f["text"], "date": f["date"]} for f in before], today
        )
        merged: list[dict[str, str]] = []
        seen: set[str] = set()
        for n in out["facts"]:
            fact = " ".join(n["text"].split())
            if fact and fact not in seen:
                merged.append({"text": fact, "date": n["date"]})
                seen.add(fact)
        if len(before) >= CONSOLIDATE_MIN_FACTS and len(merged) < len(before) * 0.5 and not cleanup:
            raise RuntimeError(
                f"Consolidation rejected: {len(merged)} instead of {len(before)} facts"
            )
        known = {" ".join(f["text"].split()): f for f in before}
        missing = [n["text"] for n in merged if n["text"] not in known]
        embs = dict(zip(missing, await embed(missing), strict=False)) if missing else {}
        before_ids = {f["id"] for f in before}
        if not before_ids <= {f["id"] for f in self.facts}:
            raise RuntimeError(
                "Something was forgotten during consolidation, the next run catches up"
            )
        since = [f for f in self.facts if f["id"] not in before_ids]
        result = []
        for n in merged:
            old = known.get(n["text"])
            result.append(
                {
                    "id": old["id"] if old else new_id(),
                    "text": n["text"],
                    "date": _date(n.get("date"), old, today),
                    "emb": old["emb"] if old else embs[n["text"]],
                }
            )
        self.backups = [before, *self.backups][:BACKUPS]
        await self._backups.async_save({"backups": self.backups})
        self._facts_changed(result + since)
        self.consolidated = self._stamp()
        await self.async_save_now()
        return len(result)

    def state(self, language: str | None = None, max_chars: int = LIST_MAX_CHARS) -> dict[str, str]:
        """For the prompt: facts = up to last night (changes only at night → prompt cache),
        new = remembered since, history = conversations of the last 48 h. No model call."""
        old = [f for f in self.facts if not f.get("new")]
        while len("\n".join("- " + f["text"] for f in old)) > max_chars:
            old.remove(min(old, key=lambda f: f["date"]))
        limit = self._now() - dt.timedelta(hours=HISTORY_HOURS)
        weekdays = text(language, "memory.weekdays").split(",")
        lines = []
        for v in self.history:
            t = dt.datetime.fromisoformat(v["time"])
            if t >= limit:
                lines.append(
                    f"- {weekdays[t.weekday()]} {t:%H:%M}: {v['question']} → {v['answer'] or '…'}"
                )
        return {
            "facts": "\n".join("- " + f["text"] for f in old),
            "new": "\n".join("- " + f["text"] for f in self.facts if f.get("new")),
            "history": "\n".join(lines),
        }
