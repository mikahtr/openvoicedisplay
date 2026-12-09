"""Spoken texts of the stop command (texts/<lang>.json, keys `timers.*`)."""

from .. import texts


def text(language: str | None, key: str, **values: object) -> str:
    lang = texts.normalize(language)
    out = texts.text(lang, f"timers.{key}", **values)
    # en sentences may start with a label ("timer set …"); de keeps the spoken name as is
    return out[:1].upper() + out[1:] if lang == "en" else out
