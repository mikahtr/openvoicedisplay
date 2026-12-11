"""Display agent: what the asking
display shows after an answer of the main agent."""

import asyncio
import json
import re
from pathlib import Path

import pytest
from homeassistant.components.image import async_get_image
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import InvalidData
from homeassistant.helpers.dispatcher import async_dispatcher_send
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.openvoicedisplay.assistant.display_agent.logic import (
    build,
    decide,
    plausible,
)
from custom_components.openvoicedisplay.const import (
    CONF_BROWSER_ID,
    CONF_SATELLITE,
    DOMAIN,
    SIGNAL_ANSWER,
)
from custom_components.openvoicedisplay.data import entry_for_device
from tests.rows import tool_rows
from tests.settings_nav import open_page

CATALOG = {
    "_info": "test",
    "views": {
        "radar": "Regenradar",
        "weather": "Wettervorhersage",
        "calendar": "eigene Termine",  # german-ok
        "none": "nur Smalltalk",  # german-ok
    },
    "fields": {"photo": ["text", "Foto"], "current_photo": ["bool", "neues Foto"]},  # german-ok
    "patterns": {
        "figure": {
            "when": "genau EINE Zahl",  # german-ok
            "fields": {"value": ["number", "die Zahl"], "unit": ["text", "Einheit"]},
        },
        "trend": {
            "when": "Wert über die Zeit",  # german-ok
            "fields": {"points": ["list:{x:text,y:number}", "3-12"], "unit": ["text", "Einheit"]},
        },
        "profile": {
            "when": "Fakten",  # german-ok
            "fields": {"kind": ["choice:city|person", "Art"]},  # german-ok
        },
    },
}
PROMPTS = Path(__file__).parent.parent / "custom_components/openvoicedisplay/prompts"
SHIPPED = PROMPTS / "de" / "display_catalog.json"
SHIPPED_EN = PROMPTS / "en" / "display_catalog.json"
PATTERNS = {
    "profile": ["facts"],
    "map": ["places", "extent", "route"],
    "calculation": ["expression", "result", "unit", "steps"],
    "figure": ["value", "unit", "context"],
    "ranking": ["unit", "entries"],
    "trend": ["points", "unit"],
    "share": ["entries"],
    "comparison": ["columns", "rows"],
    "steps": ["steps"],
    "table": ["header", "rows"],
    "timeline": ["events"],
    "countdown": ["date", "occasion"],
    "term": ["term", "explanation", "synonyms"],
    "quote": ["text", "author"],
    "suggestion": ["suggestion", "reason", "extras"],
}


# ---------- prompt, schema, rules (pure) ----------


def test_build_prompt_and_schema() -> None:
    system, schema = build(CATALOG, language="de")
    assert system.startswith(
        "Wähle, was ein Smart-Display zur gesprochenen Antwort zeigt"  # german-ok
    )  # german-ok
    assert (
        "- weather: Wettervorhersage" in system
        and "  figure: genau EINE Zahl. value: die Zahl" in system  # german-ok
    )
    assert "\nphoto: Foto; current_photo: neues Foto\nnone nur ohne Inhalt" in system  # german-ok
    props = schema["properties"]
    assert schema["required"] == ["answer", "title", "subtitle", "photo", "current_photo"]
    assert props["photo"] == {"type": "string"} and props["current_photo"] == {"type": "boolean"}
    with_pattern, without = props["answer"]["anyOf"]
    assert with_pattern["properties"]["view"]["enum"] == ["pattern"]
    assert without["properties"]["view"]["enum"] == ["radar", "weather", "calendar", "none"]
    assert without["required"] == ["view"]
    variants = with_pattern["properties"]["pattern"]["anyOf"]
    assert {"type": "null"} not in variants
    trend = variants[1]["properties"]
    assert trend["type"] == {"type": "string", "enum": ["trend"]}
    assert trend["points"]["items"]["properties"]["y"] == {"type": "number"}
    assert variants[2]["properties"]["kind"] == {"type": "string", "enum": ["city", "person"]}
    assert variants[0]["required"] == ["type", "value", "unit"]


def test_shipped_catalog_is_english() -> None:
    """The default catalog with the English patterns and fields;
    the prompt names only the new names."""
    catalog = json.loads(SHIPPED.read_text())
    assert list(catalog["views"]) == ["radar", "weather", "calendar", "none"]
    assert {n: list(p["fields"]) for n, p in catalog["patterns"].items()} == PATTERNS
    system, schema = build(catalog, language="de")
    old = re.compile(
        r"\b(ansicht|muster|titel|unter|typ|steckbrief|karte|kennzahl|rechnung"  # german-ok
        r"|rangliste|verlauf|anteil|zitat|vorschlag|aktuellesfoto|thema|wert"  # german-ok
        r"|wahl|liste|zahl|Alex)\b"  # german-ok
    )
    assert old.findall(system + json.dumps(schema)) == []
    assert "oder none.\nview:\n" in system and "\nnone nur ohne Inhalt" in system  # german-ok
    assert "  map: Lage" in system
    assert "extent: wie viel Umgebung (Wo-liegt-Frage meist country)" in system  # german-ok
    pattern = schema["properties"]["answer"]["anyOf"][0]["properties"]["pattern"]
    extent = pattern["anyOf"][1]["properties"]["extent"]
    assert extent["enum"] == ["city", "region", "country", "world"]
    # the photo is pattern-independent: top-level fields, no pattern carries photo fields
    assert list(catalog["fields"]) == ["photo", "current_photo"]
    assert schema["required"][-2:] == ["photo", "current_photo"]
    assert "topic" not in system + json.dumps(schema)


def test_catalog_without_fields() -> None:
    """An own display_catalog without `fields` (written before the top-level photo): no photo."""
    system, schema = build({k: v for k, v in CATALOG.items() if k != "fields"}, language="de")
    assert schema["required"] == ["answer", "title", "subtitle"]
    assert "photo" not in system


def _trend(*ys):
    return {
        "view": "pattern",
        "pattern": {"type": "trend", "points": [{"x": "a", "y": y} for y in ys]},
    }


def test_plausible() -> None:
    answer = "Die Bevölkerung wuchs von 1,2 Mrd. über 1,3 Milliarden auf 1440 Mio."  # german-ok
    assert plausible(_trend(1.2e9, 1.3e9, 1.44e9), answer)
    assert plausible(_trend(1200, 1300, 1440), answer)  # same values in millions
    assert not plausible(_trend(5, 6, 7), answer)  # invented
    assert not plausible(_trend(7, 7, 7), "7, 7 und 7")  # all equal  # german-ok
    assert not plausible(_trend(113, 125000), "113 % und 125.000 $")  # % next to $  # german-ok
    assert plausible({"view": "pattern", "pattern": {"type": "figure", "value": 3}}, "")
    ranking = {"type": "ranking", "entries": [{"value": 8849}, {"value": 8611}]}
    assert plausible({"view": "pattern", "pattern": ranking}, "8849 m und 8611 m")  # german-ok
    share = {"type": "share", "entries": [{"value": 1}, {"value": 2}]}
    assert not plausible({"view": "pattern", "pattern": share}, "78 und 21 Prozent")  # german-ok


def test_plausible_reads_english_number_notation() -> None:
    answer = "It rose from 1,440.5 to 2,250 and then to 3.5 (1,2 later)."
    assert plausible(_trend(1440.5, 2250, 3.5), answer)
    assert plausible(_trend(1.44, 2.25), "From 1.440 to 2.250.")  # 1.440 as 1.44 or 1440
    assert not plausible(_trend(5, 6, 7), answer)


# ---------- the agent in the assistant entry ----------

AGENT = "conversation.openai_conversation"
VIEWS = [
    {"name": n, "card": {"type": f"builtin:{n}" if n in ("info", "visual") else f"custom:{n}"}}
    for n in ("clock", "weather", "calendar", "info", "visual", "music")
]


class FakeClient:
    def __init__(self, answer=None, fail=False):
        self.answer = answer or {"view": "none", "title": "", "subtitle": "", "pattern": None}
        self.calls = []
        self.fail = fail
        self.gate: asyncio.Event | None = None

    async def choose(self, system, schema, user, model):
        self.calls.append({"system": system, "user": user, "model": model})
        if self.gate:
            await self.gate.wait()
        if self.fail:
            raise TimeoutError("slow")
        return json.loads(json.dumps(self.answer))


# (question, headline, photo, shown): spoken German, as the check sees it
ON_TOPIC = json.loads((Path(__file__).parent / "fixtures" / "display_on_topic.json").read_text())


@pytest.mark.parametrize(("question", "headline", "photo", "shown"), ON_TOPIC)
async def test_photo_only_on_topic(question, headline, photo, shown) -> None:
    answer = {"view": "pattern", "title": headline, "subtitle": ""}
    pattern = {"type": "figure", "value": "1", "unit": "", "context": []}
    client = FakeClient({**answer, "pattern": pattern, "photo": photo, "current_photo": False})
    a = await decide(client, CATALOG, question, "", "17.10.2026")
    assert bool(a["photo"]) is shown


async def test_decide_drops_fields_the_catalog_does_not_define() -> None:
    pattern = {"type": "figure", "value": 3, "unit": "", "image": "camera.bedroom"}
    client = FakeClient(
        {
            "view": "pattern",
            "title": "T",
            "subtitle": "",
            "pattern": pattern,
            "photo": "",
            "image": "camera.bedroom",
            "image_source": "x",
            "extra": 1,
        }
    )
    a = await decide(client, CATALOG, "q", "3", "17.10.2026")
    assert a == {
        "view": "pattern",
        "title": "T",
        "subtitle": "",
        "pattern": {"type": "figure", "value": 3, "unit": ""},
        "photo": "",
    }


@pytest.fixture
async def setup(hass: HomeAssistant, satellite, monkeypatch, tmp_path):
    hass.config.config_dir = str(tmp_path)
    hass.config.language = "de"
    (tmp_path / "catalog.json").write_text(json.dumps(CATALOG))
    client = FakeClient()
    photos = []

    async def fresh_photo(hass, key, query):
        photos.append((key, query))
        return b"\xff\xd8jpeg", "image/jpeg", "ign.com"

    base = "custom_components.openvoicedisplay.assistant.display_agent.setup"
    monkeypatch.setattr(f"{base}.make_client", lambda hass: client)
    monkeypatch.setattr(f"{base}.fresh_photo", fresh_photo)
    hass.states.async_set("binary_sensor.ki_pause", "off")
    display = MockConfigEntry(
        domain=DOMAIN,
        unique_id=satellite.device_id,
        data={CONF_SATELLITE: satellite.satellite},
        options={CONF_BROWSER_ID: "dev-1"},
        version=2,
    )
    display.add_to_hass(hass)
    assert await hass.config_entries.async_setup(display.entry_id)
    assistant = MockConfigEntry(
        domain=DOMAIN,
        unique_id="assistant",
        version=2,
        options={
            "views": VIEWS,  # the views live in the main entry
            "assistant_tools": tool_rows(
                [
                    {
                        "name": "music",
                        "description": "m",
                        "script": "script.music",
                        "trivial": True,
                    },
                    {
                        "name": "execute_services",
                        "description": "e",
                        "script": "script.exec",
                        "trivial": True,
                    },
                ],
                [{"tool": "music", "actions": ["play", "radio"], "view": "music"}],
            ),
            "debug": True,
            "main_agent": AGENT,
            "pause_entity": "binary_sensor.ki_pause",
            "display_agent": True,
            "display_catalog": "catalog.json",
            "display_views": {
                "weather": "weather",
                "calendar": "calendar",
                "radar": "visual",
                "pattern": "visual",
            },
            "answer_view": "info",
            "search_tool": "search_google",
            "tavily_api_key": "tv-key",
        },
    )
    assistant.add_to_hass(hass)
    assert await hass.config_entries.async_setup(assistant.entry_id)
    await hass.async_block_till_done()
    yield display.runtime_data.display, client, photos, satellite
    await hass.config_entries.async_unload(assistant.entry_id)
    await hass.config_entries.async_unload(display.entry_id)


async def answer(
    hass,
    device_id,
    text="Morgen wird es sonnig bei 19 Grad und wenig Wind.",  # german-ok
    wait=True,
    **kw,  # german-ok
):
    async_dispatcher_send(
        hass,
        SIGNAL_ANSWER,
        {
            "agent_id": AGENT,
            "conversation_id": "c",
            "device_id": device_id,
            "question": kw.get("question", "Wie wird das Wetter morgen?"),  # german-ok
            "answer": text,
            "tool_calls": kw.get("tools", []),
        },
    )
    await hass.async_block_till_done(wait_background_tasks=wait)


async def test_weather_view(hass, setup) -> None:
    display, client, _, sat = setup
    client.answer = {"view": "weather", "title": "", "subtitle": "", "pattern": None}
    await answer(hass, sat.device_id)
    assert display.view == "weather"
    (call,) = client.calls
    assert call["model"] is None  # HA's preferred AI task entity
    assert (
        "\nFrage: Wie wird das Wetter morgen?\nAntwort: Morgen wird es sonnig"  # german-ok
        in call["user"]  # german-ok
    )  # german-ok
    assert call["user"].startswith("Heute: ")  # german-ok


async def test_pattern_shown_with_data(hass, setup) -> None:
    display, client, _, sat = setup
    client.answer = {
        "view": "pattern",
        "title": "Einwohner",
        "subtitle": "",
        "pattern": {"type": "figure", "value": 84, "unit": "Mio."},
    }
    await answer(hass, sat.device_id, "Deutschland hat etwa 84 Millionen Einwohner.")
    assert display.view == "visual"  # german-ok
    assert display.data["visual"]["pattern"]["value"] == 84  # german-ok


async def test_radar_gets_data_too(hass, setup) -> None:
    display, client, _, sat = setup
    client.answer = {"view": "radar", "title": "", "subtitle": "", "pattern": None}
    await answer(hass, sat.device_id)
    assert display.view == "visual" and display.data["visual"]["view"] == "radar"  # german-ok


async def test_no_pattern_shows_text(hass, setup) -> None:
    display, _, _, sat = setup
    await answer(hass, sat.device_id, "Gern geschehen, viel Spaß dabei heute!")  # german-ok
    assert display.view == "info"
    assert display.data["info"] == {
        "message": "Gern geschehen, viel Spaß dabei heute!",  # german-ok
        "font_size": "8vw",
        "question": "Wie wird das Wetter morgen?",  # typed questions skip STT  # german-ok
    }


async def test_trivial_text_without_model(hass, setup) -> None:
    display, client, _, sat = setup
    tools = [{"name": "execute_services", "args": {}, "result": {}}]
    await answer(hass, sat.device_id, "Das Licht ist jetzt an.", tools=tools)  # german-ok
    assert display.view == "info" and client.calls == []


async def test_music_rule(hass, setup) -> None:
    display, client, _, sat = setup
    play = [{"name": "music", "args": {"action": "play"}, "result": {}}]
    louder = [{"name": "music", "args": {"action": "volume"}, "result": {}}]
    await answer(
        hass,
        sat.device_id,
        "Ich spiele jetzt Queen für dich, viel Spaß dabei.",  # german-ok
        tools=louder,  # german-ok
    )
    assert display.view == "clock"
    await answer(
        hass,
        sat.device_id,
        "Ich spiele jetzt Queen für dich, viel Spaß dabei.",  # german-ok
        tools=play,  # german-ok
    )
    assert display.view == "music" and client.calls == []


async def test_paused_or_failed_shows_text(hass, setup) -> None:
    display, client, _, sat = setup
    hass.states.async_set("binary_sensor.ki_pause", "on")
    await answer(hass, sat.device_id)
    assert display.view == "info" and client.calls == []
    hass.states.async_set("binary_sensor.ki_pause", "off")
    display.navigate("clock")
    client.fail = True
    await answer(hass, sat.device_id)
    assert display.view == "info"


async def test_implausible_numbers_show_text(hass, setup) -> None:
    display, client, _, sat = setup
    client.answer = {
        "view": "pattern",
        "title": "",
        "subtitle": "",
        "pattern": {"type": "trend", "points": [{"x": "a", "y": 5}, {"x": "b", "y": 6}]},
    }
    await answer(hass, sat.device_id, "Der Kurs stieg deutlich an in diesem Jahr.")  # german-ok
    assert display.view == "info"


async def test_guards(hass, setup) -> None:
    from custom_components.openvoicedisplay.display.controller import Mode

    display, client, _, sat = setup
    await answer(hass, None)  # typed in the app: no display
    await answer(hass, sat.device_id, "*")
    assert client.calls == [] and display.view == "clock"
    display.set_mode(Mode.HOLD)  # e.g. a ringing alarm
    await answer(hass, sat.device_id)
    assert display.view == "clock" and "info" not in display.data


async def test_newer_question_wins(hass, setup) -> None:
    display, client, _, sat = setup
    client.answer = {"view": "weather", "title": "", "subtitle": "", "pattern": None}
    client.gate = asyncio.Event()
    await answer(hass, sat.device_id, wait=False)  # model call pending
    hass.states.async_set(sat.satellite, "processing")  # the next question started
    await hass.async_block_till_done()
    client.gate.set()
    await hass.async_block_till_done(wait_background_tasks=True)
    assert display.view == "clock"


async def test_fresh_photo_only_when_needed(hass, setup, hass_storage) -> None:
    display, client, photos, sat = setup
    client.answer = {
        "view": "pattern",
        "title": "GTA 6",
        "subtitle": "",
        "pattern": {"type": "figure", "value": 2026, "unit": ""},
        "photo": "",
        "current_photo": True,
    }
    search = [{"name": "search_google", "args": {"query": "GTA 6 Release"}, "result": {}}]
    await answer(hass, sat.device_id, "GTA 6 erscheint im November 2026.", tools=search)
    assert photos == [("tv-key", "GTA 6 Release")]  # any pattern, not only profile
    shown = display.data["visual"]  # german-ok
    assert shown["image"].startswith("image.") and shown["image_source"] == "ign.com"
    state = hass.states.get(shown["image"])
    assert state and state.attributes["entity_picture"].startswith("/api/image_proxy/image.")
    image = await async_get_image(hass, shown["image"])
    assert image.content == b"\xff\xd8jpeg" and image.content_type == "image/jpeg"
    assert b"jpeg" not in repr(hass_storage).encode()  # the photo is kept in memory only
    assert "image" not in shown["pattern"]
    await answer(hass, sat.device_id, "GTA 6 erscheint im November 2026.")  # no search
    client.answer = {**client.answer, "current_photo": False}
    await answer(hass, sat.device_id, "GTA 6 erscheint im November 2026.", tools=search)
    client.answer = {**client.answer, "view": "weather", "current_photo": True}
    await answer(hass, sat.device_id, "GTA 6 erscheint im November 2026.", tools=search)
    assert len(photos) == 1  # no search, not asked for, or no pattern shown


async def test_eval_service(hass, setup) -> None:
    _display, client, _, _sat = setup
    client.answer = {"view": "weather", "title": "", "subtitle": "", "pattern": None}
    with open(hass.config.path("katalog.json"), "w") as f:
        json.dump(
            [
                ["Does it rain?", "No.", "weather"],
                ["Who is Einstein?", "A physicist.", "profile"],
                ["Does it rain tomorrow?", "No.", "weather"],
            ],
            f,
        )
    result = await hass.services.async_call(
        DOMAIN, "display_eval", {"catalog": "katalog.json"}, blocking=True, return_response=True
    )
    assert result["ok"] == 2 and result["total"] == 3
    first = result["results"][0]
    assert set(first) == {"question", "expected", "actual", "ok", "seconds", "display"}
    assert first["question"] == "Does it rain?" and first["display"]["view"] == "weather"
    assert [(r["expected"], r["actual"]) for r in result["results"]] == [
        ("weather", "weather"),
        ("profile", "weather"),
        ("weather", "weather"),
    ]


async def test_empty_option_uses_the_shipped_catalog(hass, setup) -> None:
    _, client, _, sat = setup
    (assistant,) = [
        e for e in hass.config_entries.async_entries(DOMAIN) if e.unique_id == "assistant"
    ]
    hass.config_entries.async_update_entry(
        assistant, options={**assistant.options, "display_catalog": ""}
    )
    await hass.async_block_till_done()
    device = hass.config_entries.async_entry_for_domain_unique_id(DOMAIN, sat.device_id)
    display = device.runtime_data.display  # reloaded: the main entry's views differ from its own
    client.answer = {"view": "weather", "title": "", "subtitle": "", "pattern": None}
    await answer(hass, sat.device_id)
    assert display.view == "weather"
    assert "  suggestion: nur Empfehlung" in client.calls[-1]["system"]  # german-ok


async def test_old_catalog_format_is_rejected(hass, setup, tmp_path) -> None:
    display, client, _, sat = setup
    (tmp_path / "catalog.json").write_text(json.dumps({"ansichten": {}, "muster": {}}))
    await answer(hass, sat.device_id)
    assert display.view == "info" and client.calls == []  # text answer, no paid call


# ---------- review fixes ----------


async def test_music_call_without_action_is_not_a_music_rule(hass, setup) -> None:
    display, _, _, sat = setup
    status = [{"name": "music", "args": {}, "result": {}}]
    await answer(hass, sat.device_id, "Gerade läuft nichts.", tools=status)  # german-ok
    assert display.view == "info"  # like before: on to the trivial check → text


async def test_music_rule_navigates_in_hold_like_the_old_automation(hass, setup) -> None:
    """Music navigation runs before the guards that protect the text and agent answers."""
    from custom_components.openvoicedisplay.display.controller import Mode

    display, _, _, sat = setup
    display.set_mode(Mode.HOLD)
    play = [{"name": "music", "args": {"action": "play"}, "result": {}}]
    await answer(hass, sat.device_id, "Ich spiele jetzt Queen.", tools=play)  # german-ok
    assert display.view == "music" and display.mode is Mode.HOLD


async def test_search_term_is_stripped(hass, setup) -> None:
    _, client, photos, sat = setup
    client.answer = {
        "view": "pattern",
        "title": "",
        "subtitle": "",
        "pattern": {"type": "profile", "kind": "city"},
        "photo": "X",
        "current_photo": True,
    }
    blank = [{"name": "search_google", "args": {"query": "  "}, "result": {}}]
    await answer(hass, sat.device_id, "GTA 6 erscheint im November 2026.", tools=blank)
    assert photos == []


async def test_missing_catalog_skips_paid_call(hass, setup, tmp_path) -> None:
    display, client, _, sat = setup
    (tmp_path / "catalog.json").unlink()
    await answer(hass, sat.device_id)
    assert display.view == "info"
    client.calls.clear()


async def test_display_reloaded_while_agent_runs(hass, setup) -> None:
    _display, client, _, sat = setup
    client.answer = {"view": "weather", "title": "", "subtitle": "", "pattern": None}
    client.gate = asyncio.Event()
    await answer(hass, sat.device_id, wait=False)
    entry = hass.config_entries.async_entry_for_domain_unique_id(DOMAIN, sat.device_id)
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    client.gate.set()
    await hass.async_block_till_done(wait_background_tasks=True)
    assert entry.runtime_data.display.view == "weather"  # the new controller got it


async def _options_step(hass, step, data):
    entry = MockConfigEntry(domain=DOMAIN, unique_id="assistant", options={"expert_mode": True})
    entry.add_to_hass(hass)
    menu = await hass.config_entries.options.async_init(entry.entry_id)
    flow = await hass.config_entries.options.async_configure(
        menu["flow_id"], {"next_step_id": step}
    )
    return await hass.config_entries.options.async_configure(flow["flow_id"], data)


async def test_options_reject_non_text_view_names(hass) -> None:
    with pytest.raises(InvalidData):
        await _options_step(hass, "display", {"display_views": {"weather": 3}})


async def test_bad_stored_views_do_not_break_the_assistant(hass, satellite) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="assistant",
        options={"display_agent": True, "display_views": ["x"], "tool_views": [{"tool": "a"}]},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)


@pytest.mark.parametrize(
    ("url", "ok"),
    [
        ("https://cdn.example.com/a.jpg", True),
        ("ftp://cdn.example.com/a.jpg", False),
        ("http://127.0.0.1/a.jpg", False),
        ("http://192.0.2.1/a.jpg", False),
        ("http://[::1]/a.jpg", False),
        ("http://[::ffff:10.0.0.1]/a.jpg", False),
        ("http://169.254.169.254/latest", False),
        ("http://93.184.216.34/a.jpg", True),
    ],
)
def test_photo_urls_only_public(url, ok) -> None:
    from custom_components.openvoicedisplay.assistant.display_agent import photos

    assert photos.fetchable(url) is ok


class FakeResolver:
    """Answers per lookup from a list (the name changes its answer)."""

    def __init__(self, *answers: str) -> None:
        self.answers = list(answers)

    async def resolve(self, host, port=0, family=0):
        return [{"hostname": host, "host": self.answers.pop(0), "port": port, "family": 2}]

    async def close(self) -> None:
        pass


async def test_resolver_checks_every_lookup() -> None:
    from custom_components.openvoicedisplay.assistant.display_agent import photos

    resolver = photos.GlobalOnlyResolver(FakeResolver("93.184.216.34", "10.0.0.5"))
    assert (await resolver.resolve("cdn.example.com", 443))[0]["host"] == "93.184.216.34"
    with pytest.raises(OSError, match="non-public"):  # the second answer is a private address
        await resolver.resolve("cdn.example.com", 443)


async def test_photo_of_a_name_that_resolves_locally_is_not_fetched(
    hass, monkeypatch, socket_enabled
) -> None:
    """The name passes the url check, then resolves to a local server: that is not contacted."""
    import aiohttp
    from aiohttp import web
    from aiohttp.test_utils import TestServer

    from custom_components.openvoicedisplay.assistant.display_agent import photos

    hits = []

    async def handler(request):
        hits.append(request.path)
        return web.Response(body=b"x" * 20_000, content_type="image/png")

    async def search(hass, key, body, timeout):
        return {"images": [f"http://photo.example:{server.port}/a.png"]}

    app = web.Application()
    app.router.add_get("/{tail:.*}", handler)
    async with TestServer(app) as server:
        monkeypatch.setattr(photos, "tavily_search", search)
        monkeypatch.setattr(aiohttp, "ThreadedResolver", lambda: FakeResolver("127.0.0.1"))
        assert await photos.fresh_photo(hass, "k", "q") is None
    assert hits == []


async def test_configured_display_task(hass, setup) -> None:
    """Option display_task; default None = HA's preferred AI task entity."""
    _, client, _, satellite = setup
    await answer(hass, satellite.device_id)
    assert client.calls[-1]["model"] is None
    (assistant,) = [
        e for e in hass.config_entries.async_entries(DOMAIN) if e.unique_id == "assistant"
    ]
    hass.config_entries.async_update_entry(
        assistant, options={**assistant.options, "display_task": "ai_task.display"}
    )
    await hass.async_block_till_done()
    await answer(hass, satellite.device_id)
    assert client.calls[-1]["model"] == "ai_task.display"


def test_catalog_uses_the_user_name() -> None:
    import json

    catalog = json.loads(SHIPPED.read_text())
    system, _ = build(catalog, name="Alex", language="de")
    assert "was Alex tun" in system and "{name}" not in system
    assert "was die Person tun" in build(catalog, language="de")[0]  # german-ok
    assert "what the user could do" not in system
    english = json.loads(SHIPPED_EN.read_text())
    assert "what the user could do" in build(english, language="en")[0]
    system, _ = build(catalog, name='Mi\\ka "M"', language="de")  # replaced in the texts
    assert 'was Mi\\ka "M" tun' in system


async def test_default_display_views(hass, satellite) -> None:
    """Empty option: the agent and the options form use the shipped view mapping."""
    from custom_components.openvoicedisplay.assistant.display_agent.setup import DisplayAgent
    from custom_components.openvoicedisplay.const import DEFAULT_DISPLAY_VIEWS

    assert DEFAULT_DISPLAY_VIEWS == {
        "pattern": "visual",
        "radar": "visual",
        "weather": "weather",
        "calendar": "calendar",
    }
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id="assistant", options={"display_views": {}, "expert_mode": True}
    )
    entry.add_to_hass(hass)
    assert DisplayAgent(hass, entry)._views == DEFAULT_DISPLAY_VIEWS
    form = await open_page(hass, entry, "advanced")
    (picks,) = (v for k, v in form["data_schema"].schema.items() if k == "display_views")
    assert {str(k): k.default() for k in picks.schema.schema} == DEFAULT_DISPLAY_VIEWS


def test_null_instruction_is_unambiguous() -> None:
    import json

    catalog = json.loads(SHIPPED.read_text())
    system, _ = build(catalog, language="de")
    assert "Bei view pattern gehört immer ein pattern dazu" in system  # german-ok
    assert (
        "Bei anderer view als pattern: title und subtitle leer, kein pattern."  # german-ok
        in system  # german-ok
    )  # german-ok


async def test_pattern_view_without_pattern_shows_text(hass, setup) -> None:
    display, client, _, sat = setup
    client.answer = {"view": "pattern", "title": "Bis Heiligabend", "subtitle": "", "pattern": None}
    await answer(
        hass,
        sat.device_id,
        "Bis Heiligabend sind es noch 70 Tage, also gut zehn Wochen.",  # german-ok
    )  # german-ok
    assert display.view == "info"


async def test_fresh_photo_fetch_rules(hass, aioclient_mock, monkeypatch) -> None:
    """First usable image wins; redirects, wrong types, sizes and non-public hosts are skipped."""
    from custom_components.openvoicedisplay.assistant.display_agent import photos
    from custom_components.openvoicedisplay.const import PROJECT_URL

    urls = ["redirect", "html", "tiny", "huge"]

    async def search(hass, key, body, timeout):
        return {"images": [{"url": f"https://{u}.example.com/a"} for u in urls]}

    monkeypatch.setattr(photos, "tavily_search", search)
    monkeypatch.setattr(photos, "fetchable", lambda url: "private" not in url)
    monkeypatch.setattr(photos, "photo_session", lambda: aioclient_mock.create_session(hass.loop))
    jpeg = {"Content-Type": "image/jpeg"}
    aioclient_mock.get(
        "https://redirect.example.com/a", status=302, headers={"Location": "http://10.0.0.1/x"}
    )
    aioclient_mock.get(
        "https://html.example.com/a", content=b"x" * 20_000, headers={"Content-Type": "text/html"}
    )
    aioclient_mock.get("https://tiny.example.com/a", content=b"x" * 100, headers=jpeg)
    aioclient_mock.get("https://huge.example.com/a", content=b"x" * 4_100_000, headers=jpeg)
    aioclient_mock.get("https://private.example.com/a", content=b"x" * 20_000, headers=jpeg)
    aioclient_mock.get(
        "https://good.example.com/a", content=b"x" * 20_000, headers={"Content-Type": "image/png"}
    )
    assert await photos.fresh_photo(hass, "k", "q") is None  # every candidate is rejected
    urls[:] = ["private", "good"]
    assert await photos.fresh_photo(hass, "k", "q") == (b"x" * 20_000, "image/png", "example.com")
    assert not [c for c in aioclient_mock.mock_calls if "private" in str(c[1])]  # never fetched
    assert aioclient_mock.mock_calls[-1][3]["User-Agent"].endswith(f"(+{PROJECT_URL})")
    aioclient_mock.clear_requests()
    monkeypatch.setattr(photos, "fetchable", lambda url: False)
    assert await photos.fresh_photo(hass, "k", "q") is None


async def test_photo_entity_serves_latest_bytes(hass, setup) -> None:
    _, _, _, sat = setup
    entry = entry_for_device(hass, sat.device_id)
    photo = entry.runtime_data.photo
    assert photo and photo.unique_id.endswith("_photo")
    assert hass.states.get(photo.entity_id).state == "unknown"
    photo.set_photo(b"one", "image/png")
    photo.set_photo(b"two", "image/jpeg")  # replaces: only the latest is kept
    image = await async_get_image(hass, photo.entity_id)
    assert (image.content, image.content_type) == (b"two", "image/jpeg")
    old = hass.states.get(photo.entity_id).attributes["entity_picture"]
    photo.async_update_token()
    photo.async_write_ha_state()
    assert (
        hass.states.get(photo.entity_id).attributes["entity_picture"] != old
    )  # the card re-reads it


async def test_client_asks_the_ai_task_entity_for_one_structured_answer(hass) -> None:
    from custom_components.openvoicedisplay.assistant.display_agent.client import DisplayClient

    from .fake_ai_task import add_fake_task

    answer = {"view": "weather", "title": "", "subtitle": "", "pattern": None}
    fake = await add_fake_task(hass, answer)
    schema = {"type": "object", "properties": {"view": {"type": "string"}}}
    result = await DisplayClient(hass).choose("system text", schema, "user text", fake.entity_id)
    assert result == answer
    (call,) = fake.calls
    assert call["model"] == fake.entity_id
    assert "system text" in call["instructions"]
    assert "user text" in call["instructions"]


async def test_photo_download_errors_fall_through_to_the_next_image(
    hass, aioclient_mock, monkeypatch
) -> None:
    from custom_components.openvoicedisplay.assistant.display_agent import photos

    async def search(hass, key, body, timeout):
        return {"images": ["https://broken.example.com/a", "https://good.example.com/a"]}

    monkeypatch.setattr(photos, "tavily_search", search)
    monkeypatch.setattr(photos, "fetchable", lambda url: True)
    monkeypatch.setattr(photos, "photo_session", lambda: aioclient_mock.create_session(hass.loop))
    aioclient_mock.get("https://broken.example.com/a", exc=TimeoutError())
    aioclient_mock.get(
        "https://good.example.com/a", content=b"x" * 20_000, headers={"Content-Type": "image/jpeg"}
    )
    assert await photos.fresh_photo(hass, "k", "q") == (b"x" * 20_000, "image/jpeg", "example.com")


async def test_unresolvable_photo_host_is_not_fetched() -> None:
    from custom_components.openvoicedisplay.assistant.display_agent import photos

    class Failing(FakeResolver):
        async def resolve(self, host, port=0, family=0):
            raise OSError("no such host")

    with pytest.raises(OSError, match="no such host"):
        await photos.GlobalOnlyResolver(Failing()).resolve("nowhere.test", 443)


async def test_expert_options_reject_incomplete_view_rules(hass) -> None:
    entry = MockConfigEntry(domain=DOMAIN, unique_id="assistant", options={"expert_mode": True})
    entry.add_to_hass(hass)
    form = await open_page(hass, entry, "display_agent")
    bad = await hass.config_entries.options.async_configure(
        form["flow_id"], {"tool_views": [{"tool": "music", "actions": [], "view": "info"}]}
    )
    assert bad["type"] == "form"
    assert bad["errors"] == {"tool_views": "invalid_view_rule"}
    good = await hass.config_entries.options.async_configure(
        form["flow_id"],
        {"tool_views": [{"tool": "music", "actions": ["play"], "view": "info"}]},
    )
    assert good["type"] != "form"


def test_radar_bounds_equal_the_cards():
    from custom_components.openvoicedisplay.assistant.display_agent.const import RADAR_COVERAGE

    source = (
        Path(__file__).parents[1]
        / "custom_components/openvoicedisplay/frontend/cards/visual/map.js"
    ).read_text()
    match = re.search(r"DWD_COVERAGE = \{([^}]*)\}", source)
    assert match
    bounds = {k: float(v) for k, v in re.findall(r"(\w+): ([\d.]+)", match.group(1))}
    assert bounds == RADAR_COVERAGE


@pytest.mark.parametrize(("lat", "lon", "offered"), [(52.5, 13.4, True), (40.7, -74.0, False)])
async def test_radar_view_only_where_the_radar_covers_the_home(
    hass, setup, lat, lon, offered
) -> None:
    from custom_components.openvoicedisplay.assistant.modules import running

    hass.config.latitude, hass.config.longitude = lat, lon
    module = running(hass, "display_agent")
    catalog = await module._catalog()
    assert ("radar" in catalog["views"]) is offered


async def test_english_install_gets_the_english_prompts_and_catalog(hass, setup) -> None:
    _, client, _, sat = setup
    hass.config.language = "en"
    (assistant,) = [
        e for e in hass.config_entries.async_entries(DOMAIN) if e.unique_id == "assistant"
    ]
    hass.config_entries.async_update_entry(
        assistant, options={**assistant.options, "display_catalog": ""}
    )
    await hass.async_block_till_done()
    client.answer = {"view": "weather", "title": "", "subtitle": "", "pattern": None}
    await answer(hass, sat.device_id)
    call = client.calls[-1]
    assert call["user"].startswith("Today: ")
    assert "  suggestion: only recommendation" in call["system"]
    assert "(en-language Wikipedia)" in call["system"] and "{" not in call["system"]


def test_prompt_date_is_iso_in_every_language() -> None:
    from custom_components.openvoicedisplay.assistant.display_agent.setup import today

    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", today())
