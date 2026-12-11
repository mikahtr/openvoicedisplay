"""Pure parts of the web search (Tavily result text, OpenAI text cleanup."""

import re
from typing import Any

from ...texts import text

TAVILY_RESULTS = 5
TAVILY_SNIPPET = 350
# first sentence of a Tavily answer that says nothing (then the sources are listed instead)
NON_ANSWER = re.compile(
    r"do(es)? not (provide|specify|contain|mention)|no (specific |relevant )?information"
    r"|not (available|found)|keine (angaben|informationen)|conflicting|discrepanc"  # german-ok
    r"|no clear consensus",
    re.I,
)


def tavily_text(r: dict[str, Any], language: str | None = None) -> str:
    """Short answer plus sources; raises ValueError when there is nothing."""
    answer = r.get("answer") or ""
    first_sentence = re.split(r"(?<=[.!?])\s", answer, maxsplit=1)[0]
    if NON_ANSWER.search(first_sentence):
        answer = ""
    parts = (
        [text(language, "web_search.short_answer", answer=answer)]
        if answer
        else [text(language, "web_search.sources_only")]
    )
    parts += [
        "- "
        + (x["published_date"][5:16] + ", " if x.get("published_date") else "")
        + x["title"]
        + ": "
        + " ".join(x["content"].split())[:TAVILY_SNIPPET]
        for x in r.get("results", [])
    ]
    if len(parts) == 1:
        raise ValueError("Tavily returned no result")
    return "\n".join(parts)


def clean_openai(raw: str, language: str | None = None) -> str:
    """Remove link citations and bold markers; one line."""
    t = re.sub(r"\s*\(\[[^\]]*\]\([^)]*\)\)", "", raw)
    t = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", t).replace("**", "")
    return " ".join(t.split()) or text(language, "web_search.no_results")
