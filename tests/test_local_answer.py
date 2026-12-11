"""Text or list view for commands HA answered locally."""

from datetime import timedelta
from types import SimpleNamespace

import pytest
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.openvoicedisplay.const import CONF_BROWSER_ID, CONF_SATELLITE, DOMAIN
from custom_components.openvoicedisplay.display.controller import Mode
from custom_components.openvoicedisplay.display.text import font_size

VIEWS = [{"name": n, "card": {"type": f"custom:{n}"}} for n in ("clock", "info", "list")]


KEY_ASSIST_PIPELINE = "assist_pipeline"  # PipelineData.pipeline_debug[pipeline][run].events


def PipelineEvent(type_, data, timestamp):
    return SimpleNamespace(type=type_, data=data, timestamp=timestamp)


class Store:
    """Stands in for HA's pipeline debug store."""

    def __init__(self, hass) -> None:
        self.debug: dict = {}
        hass.data[KEY_ASSIST_PIPELINE] = type("D", (), {"pipeline_debug": self.debug})()
        self.count = 0

    def run(
        self,
        device_id,
        speech="Es ist zehn Uhr.",  # german-ok
        *,
        age=1.0,
        local=True,
        success=(),  # german-ok
    ):  # german-ok
        """One finished run whose intent ended `age` seconds ago."""
        self.count += 1
        now = dt_util.utcnow()
        run = SimpleNamespace(events=[], timestamp="")
        run.timestamp = (now - timedelta(seconds=age + 1)).isoformat()
        run.events.append(
            PipelineEvent(
                "intent-start",
                {"device_id": device_id, "intent_input": "wie spät ist es"},  # german-ok
                (now - timedelta(seconds=age + 1)).isoformat(),
            )
        )
        response = {
            "speech": {"plain": {"speech": speech}},
            "data": {"success": [{"id": i, "type": "entity", "name": i} for i in success]},
        }
        run.events.append(
            PipelineEvent(
                "intent-end",
                {"processed_locally": local, "intent_output": {"response": response}},
                (now - timedelta(seconds=age)).isoformat(),
            )
        )
        self.debug.setdefault("p1", {})[f"r{self.count}"] = run


@pytest.fixture
async def setup(hass, satellite):
    store = Store(hass)

    async def make(local_answers=True, **options):
        entry = MockConfigEntry(
            domain=DOMAIN,
            unique_id=satellite.device_id,
            data={CONF_SATELLITE: satellite.satellite},
            options={CONF_BROWSER_ID: "dev-1", "views": VIEWS, **options},
        )
        entry.add_to_hass(hass)
        assert await hass.config_entries.async_setup(entry.entry_id)
        entry.runtime_data.settings.local_answers = local_answers
        await hass.async_block_till_done()
        return entry

    return store, make


async def respond(hass, satellite) -> None:
    hass.states.async_set(satellite.satellite, "responding")
    await hass.async_block_till_done()


def test_font_size() -> None:
    assert font_size("Zwei Worte") == "10vw"  # german-ok
    assert font_size(" ".join(["w"] * 6)) == "8vw"
    assert font_size(" ".join(["w"] * 12)) == "6vw"
    assert font_size(" ".join(["w"] * 30)) == "4vw"


async def test_local_text_answer(hass, satellite, setup) -> None:
    store, make = setup
    entry = await make()
    store.run(satellite.device_id, " Es ist zehn Uhr. ")  # german-ok
    await respond(hass, satellite)
    d = entry.runtime_data.display
    assert d.view == "info"
    assert d.data["info"] == {
        "message": "Es ist zehn Uhr.",  # german-ok
        "font_size": "10vw",
        "question": "wie spät ist es",  # german-ok
    }


async def test_only_on_transition_to_responding(hass, satellite, setup) -> None:
    store, make = setup
    entry = await make()
    store.run(satellite.device_id)
    hass.states.async_set(satellite.satellite, "processing")
    await hass.async_block_till_done()
    assert entry.runtime_data.display.view == "clock"


@pytest.mark.parametrize(
    "kwargs",
    [{"local": False}, {"age": 16.0}, {"speech": ""}, {"speech": "*"}, {"speech": "  "}],
)
async def test_skipped(hass, satellite, setup, kwargs) -> None:
    store, make = setup
    entry = await make()
    store.run(satellite.device_id, **({"speech": "x"} | kwargs))
    await respond(hass, satellite)
    assert entry.runtime_data.display.view == "clock"


async def test_other_device_and_newest_run(hass, satellite, setup) -> None:
    store, make = setup
    entry = await make()
    store.run("other", "Fremd", age=0.5)
    await respond(hass, satellite)
    assert entry.runtime_data.display.view == "clock"
    store.run(satellite.device_id, "Alt", age=5)
    store.run(satellite.device_id, "Neu", age=1)  # german-ok
    store.run("other", "Fremd", age=0.5)
    hass.states.async_set(satellite.satellite, "idle")
    await respond(hass, satellite)
    assert entry.runtime_data.display.data["info"]["message"] == "Neu"  # german-ok


async def test_older_non_local_run_is_not_used(hass, satellite, setup) -> None:
    store, make = setup
    entry = await make()
    store.run(satellite.device_id, "Lokal", age=5)
    store.run(satellite.device_id, "KI", age=1, local=False)
    await respond(hass, satellite)
    assert entry.runtime_data.display.view == "clock"


async def test_todo_target_shows_list_even_in_hold(hass, satellite, setup) -> None:
    store, make = setup
    entry = await make()
    entry.runtime_data.display.set_mode(Mode.HOLD)
    store.run(satellite.device_id, "Ok.", success=("light.x", "todo.einkauf", "todo.b"))
    await respond(hass, satellite)
    assert entry.runtime_data.display.view == "list"
    assert entry.runtime_data.display.data["list"] == {"entity": "todo.einkauf"}


async def test_hold_blocks_text(hass, satellite, setup) -> None:
    store, make = setup
    entry = await make()
    entry.runtime_data.display.set_mode(Mode.HOLD)
    store.run(satellite.device_id)
    await respond(hass, satellite)
    assert "info" not in entry.runtime_data.display.data


async def test_options(hass, satellite, setup) -> None:
    store, make = setup
    entry = await make(local_answer_view="clock", list_view="info")
    store.run(satellite.device_id, success=("todo.a",))
    await respond(hass, satellite)
    assert entry.runtime_data.display.data["info"] == {"entity": "todo.a"}
    store.run(satellite.device_id)
    hass.states.async_set(satellite.satellite, "idle")
    await respond(hass, satellite)
    assert entry.runtime_data.display.data["clock"]["message"] == "Es ist zehn Uhr."  # german-ok


async def test_disabled(hass, satellite, setup) -> None:
    store, make = setup
    entry = await make(local_answers=False)
    store.run(satellite.device_id)
    await respond(hass, satellite)
    assert entry.runtime_data.display.view == "clock"


async def test_no_display_no_listener(hass, satellite, setup) -> None:
    store, make = setup
    entry = await make(**{CONF_BROWSER_ID: ""})
    assert entry.runtime_data.display is None
    store.run(satellite.device_id)
    await respond(hass, satellite)


async def test_no_store_is_harmless(hass, satellite, setup) -> None:
    _store, make = setup
    entry = await make()
    hass.data.pop(KEY_ASSIST_PIPELINE)
    await respond(hass, satellite)
    assert entry.runtime_data.display.view == "clock"
