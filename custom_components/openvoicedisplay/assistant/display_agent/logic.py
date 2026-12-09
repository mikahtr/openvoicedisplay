"""Prompt, schema and checks of the display agent.

The catalog (prompts/<language>/display_catalog.json or the option display_catalog) is the
only description of the patterns: prompt and strict JSON schema are built from it. The prompt
texts live in prompts/<language>/display_agent_*.txt.
"""

import contextlib
import re
from collections.abc import Mapping
from typing import Any, Protocol

from ... import resources
from ...prompts import prompt, with_notes
from ...texts import text


class Client(Protocol):
    async def choose(
        self, system: str, schema: dict[str, Any], user: str, entity_id: str | None
    ) -> dict[str, Any]: ...


def _typ(t: str) -> dict[str, Any]:
    if t in ("text", "number", "bool"):
        return {"type": {"text": "string", "number": "number", "bool": "boolean"}[t]}
    if t.startswith("choice:"):
        return {"type": "string", "enum": t[7:].split("|")}
    if t.startswith("list:"):
        return {"type": "array", "items": _typ(t[5:])}
    parts, depth, cur = [], 0, ""
    for ch in t[1:-1]:
        depth += (ch == "{") - (ch == "}")
        if ch == "," and depth == 0:
            parts.append(cur)
            cur = ""
        else:
            cur += ch
    props = {k: _typ(v) for k, v in (x.split(":", 1) for x in [*parts, cur])}
    return {
        "type": "object",
        "additionalProperties": False,
        "required": list(props),
        "properties": props,
    }


def _filled(value: Any, values: Mapping[str, str]) -> Any:
    """`{name}`, `{wiki_language}` replaced in every string of the parsed catalog."""
    if isinstance(value, str):
        for key, filling in values.items():
            value = value.replace("{" + key + "}", filling)
        return value
    if isinstance(value, dict):
        return {k: _filled(v, values) for k, v in value.items()}
    if isinstance(value, list):
        return [_filled(v, values) for v in value]
    return value


def _branch(view: dict[str, Any], pattern: dict[str, Any] | None = None) -> dict[str, Any]:
    props = {"view": view, **({"pattern": pattern} if pattern else {})}
    return {
        "type": "object",
        "additionalProperties": False,
        "required": list(props),
        "properties": props,
    }


def flat(a: dict[str, Any]) -> dict[str, Any]:
    """The model's answer as {view, pattern?, title, ...}: `answer` merged into the top level.
    Also accepts view and pattern at the top level (pattern possibly null)."""
    inner = a.get("answer")
    if not isinstance(inner, dict):
        return a
    return {**{k: v for k, v in a.items() if k != "answer"}, **inner}


def restrict(a: dict[str, Any], catalog: dict[str, Any]) -> dict[str, Any]:
    """Only what the catalog defines survives: a backend that does not enforce the schema must not
    inject fields such as `image` (the card reads it as an entity id) into the display data."""
    keep = {"view", "pattern", "title", "subtitle", *catalog.get("fields", {})}
    a = {k: v for k, v in a.items() if k in keep}
    pattern = a.get("pattern")
    if isinstance(pattern, dict):
        defined = catalog["patterns"].get(pattern.get("type"), {}).get("fields", {})
        a["pattern"] = {k: v for k, v in pattern.items() if k == "type" or k in defined}
    return a


def build(
    m: dict[str, Any],
    name: str | None = None,
    language: str | None = None,
    overrides: Mapping[str, str] | None = None,
    notes: str = "",
) -> tuple[str, dict[str, Any]]:
    """System prompt and answer schema from the catalog; `{name}` in its texts = the user's name,
    `{wiki_language}` = the Wikipedia language (the display's language, as the card looks it up).
    notes: the user's own instructions, at the very end of the prompt."""
    m = _filled(
        m,
        {
            "name": name or text(language, "user.default_name"),
            "wiki_language": resources.normalize(language) or "en",
        },
    )
    z = [prompt(language, "display_agent_intro", overrides), "view:"] + [
        f"- {k}: {v}" for k, v in m["views"].items()
    ]
    z.append(prompt(language, "display_agent_pattern", overrides))
    variants = []
    for name, d in m["patterns"].items():
        z.append(
            f"  {name}: {d['when']}. " + "; ".join(f"{f}: {b}" for f, (_, b) in d["fields"].items())
        )
        props: dict[str, Any] = {"type": {"type": "string", "enum": [name]}}
        props.update({f: _typ(t) for f, (t, _) in d["fields"].items()})
        variants.append(
            {
                "type": "object",
                "additionalProperties": False,
                "required": list(props),
                "properties": props,
            }
        )
    fields = m.get("fields", {})  # answer fields for every pattern (photo)
    if fields:
        z.append("; ".join(f"{f}: {b}" for f, (_, b) in fields.items()))
    z.append(prompt(language, "display_agent_outro", overrides))
    schema = {
        "type": "object",
        "additionalProperties": False,
        "required": ["answer", "title", "subtitle", *fields],
        "properties": {
            # view and pattern in one anyOf: view "pattern" always comes with a pattern, any other
            # view without (strict structured outputs need an object root, so the choice is nested)
            "answer": {
                "anyOf": [
                    _branch({"type": "string", "enum": ["pattern"]}, {"anyOf": variants}),
                    _branch({"type": "string", "enum": list(m["views"])}),
                ]
            },
            "title": {"type": "string"},
            "subtitle": {"type": "string"},
            **{f: _typ(t) for f, (t, _) in fields.items()},
        },
    }
    return with_notes("\n".join(z), notes), schema


# Number words in the answers (German only so far; English ones would need a language table)
SCALES = {
    "mrd": 1e9,
    "milliarde": 1e9,
    "mio": 1e6,
    "million": 1e6,
    "tsd": 1e3,
    "tausend": 1e3,
}  # german-ok
_NUMBER = re.compile(
    r"(\d[\d.,]*)\s*(Mrd|Milliarde|Mio|Million|Tsd|tausend)?[^\W\d]*\.?\s*(%|Prozent)?",
    re.I,  # german-ok
)


def _numbers(answer: str) -> set[tuple[float, bool]]:
    """All numbers of an answer as (value, percent). Notation of any language: 126.000 / 2,5 /
    1.440,5 and 126,000 / 2.5 / 1,440.5; an ambiguous 1.440 or 1,440 counts both ways."""
    out = set()
    for num, word, percent in _NUMBER.findall(answer):
        num = num.rstrip(".,")
        readings = []
        if re.fullmatch(r"\d{1,3}(\.\d{3})+(,\d+)?", num):  # dot groups thousands
            readings.append(num.replace(".", "").replace(",", "."))
            if num.count(".") == 1 and "," not in num:
                readings.append(num)  # 1.440 as a decimal point
        elif re.fullmatch(r"\d{1,3}(,\d{3})+(\.\d+)?", num):  # comma groups thousands
            readings.append(num.replace(",", ""))
            if num.count(",") == 1 and "." not in num:
                readings.append(num.replace(",", "."))  # 1,440 as a decimal comma
        else:
            readings.append(num.replace(",", "."))
        for reading in readings:
            with contextlib.suppress(ValueError):
                out.add((float(reading) * SCALES.get(word.lower(), 1), bool(percent)))
    return out


def plausible(a: dict[str, Any], answer: str) -> bool:
    """Guard against invented values: for trend, ranking and share at least half (and at least
    two) of the values must be in the answer, all in the same magnitude (1,44 Mrd. → 1440 Mio. ok)
    and all percent or none (113 % next to 125.000 $ not). The values must not all be equal."""
    m = a.get("pattern") or {}
    values = {
        "trend": [p.get("y") for p in m.get("points") or []],
        "ranking": [e.get("value") for e in m.get("entries") or []],
        "share": [e.get("value") for e in m.get("entries") or []],
    }.get(str(m.get("type")))
    if values is None:
        return True
    values = [w for w in values if isinstance(w, (int, float))]
    if len(values) < 2 or len(set(values)) < 2:
        return False
    in_answer = _numbers(answer)
    for f in (1, 1e3, 1e6, 1e9, 1e-3, 1e-6, 1e-9):
        kinds = [
            {p for z, p in in_answer if abs(w - z * f) <= abs(w) * 0.02 + 1e-12} for w in values
        ]
        found = [x for x in kinds if x]
        if len(found) >= max(2, (len(values) + 1) // 2) and (
            all(True in x for x in found) or all(False in x for x in found)
        ):
            return True
    return False


_WORD = re.compile(r"\w{4,}")


def on_topic(photo: str, text: str) -> bool:
    """The photo's title shares a word with the question or the headline (inflections count:
    Eiffelturms ~ Eiffelturm, Katzen ~ Katze; a mere part does not: Eiffel !~ Eiffelturm)."""
    said = _WORD.findall(text.lower())
    for word in _WORD.findall(photo.lower()):
        for other in said:
            short, long = sorted((word, other), key=len)
            if long.startswith(short) and len(short) >= 0.75 * len(long):
                return True
    return False


async def decide(
    client: Client,
    catalog: dict[str, Any],
    question: str,
    answer: str,
    today: str,
    entity_id: str | None = None,
    name: str | None = None,
    language: str | None = None,
    overrides: Mapping[str, str] | None = None,
    notes: str = "",
) -> dict[str, Any]:
    system, schema = build(catalog, name, language, overrides, notes)
    user = prompt(language, "display_agent_user").format(
        today=today, question=question[:300], answer=answer[:1500]
    )
    a = restrict(flat(await client.choose(system, schema, user, entity_id)), catalog)
    if a.get("view") == "pattern" and not a.get("pattern"):
        a = {"view": "none", "discarded": "empty"}  # pattern view without a pattern → text
    elif a.get("view") == "pattern" and not plausible(a, answer):
        a = {"view": "none", "discarded": (a.get("pattern") or {}).get("type")}  # invented → text
    if a.get("photo") and not on_topic(a["photo"], question + " " + str(a.get("title") or "")):
        a["photo"] = ""  # only mentioned in the content (a joke's skeleton, a recipe's flour)
    return a
