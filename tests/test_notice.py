"""Licence notices travel with the integration package (HACS installs only custom_components/)."""

from pathlib import Path

ROOT = Path(__file__).parent.parent
PACKAGE = ROOT / "custom_components" / "openvoicedisplay"


def test_package_notice_equals_repo_notice() -> None:
    assert (PACKAGE / "NOTICE").read_text() == (ROOT / "NOTICE").read_text()


def test_notice_is_complete() -> None:
    text = (ROOT / "NOTICE").read_text()
    assert "To be merged" not in text
    assert "https://unsplash.com/photos/WS5yjFjycNY" in text
    assert "https://unsplash.com/license" in text
    assert "Deutscher Wetterdienst (CC BY 4.0)" in text
    apache = PACKAGE / "LICENSES" / "Apache-2.0.txt"
    assert "TERMS AND CONDITIONS FOR USE, REPRODUCTION, AND DISTRIBUTION" in apache.read_text()
    assert text.count("full text: custom_components/openvoicedisplay/LICENSES/Apache-2.0.txt") == 4
    for path in [
        p.relative_to(ROOT).as_posix()
        for p in (PACKAGE / "frontend" / "cards").rglob("*")
        if p.suffix in (".woff2", ".jpg") or p.parent.name == "vendor"
    ]:
        assert path in text, path


def test_package_carries_agpl_text() -> None:
    assert (PACKAGE / "LICENSES" / "AGPL-3.0.txt").read_bytes() == (ROOT / "LICENSE").read_bytes()
    assert "LICENSES/AGPL-3.0.txt" in (ROOT / "NOTICE").read_text()
    assert "Copyright (c) 2013-2022 Cole Bemis" in (ROOT / "NOTICE").read_text()


def test_shipped_frontend_js_has_spdx_header() -> None:
    missing = [
        p.relative_to(ROOT).as_posix()
        for p in (PACKAGE / "frontend").rglob("*.js")
        if "vendor" not in p.parts
        and not p.read_text().startswith("// SPDX-License-Identifier: AGPL-3.0-only\n")
    ]
    assert not missing, missing


def test_alarm_sound_length_matches_the_loop() -> None:
    """The ringer repeats the built-in sound every ALARM_SOUND_SECONDS: the file must not be longer
    (constant bit rate 128 kbit/s, so the length follows from the size)."""
    from pathlib import Path

    from custom_components.openvoicedisplay.const import ALARM_SOUND_SECONDS

    sound = (
        Path(__file__).parents[1] / "custom_components/openvoicedisplay/frontend/sounds/alarm.mp3"
    )
    seconds = sound.stat().st_size * 8 / 128_000
    assert seconds <= ALARM_SOUND_SECONDS < seconds + 2
