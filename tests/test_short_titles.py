"""Short chip titles for the clock card: only with the setting "ai", cached per title."""

from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.openvoicedisplay import settings
from custom_components.openvoicedisplay.const import (
    ASSISTANT_ID,
    CONF_CHIP_TASK,
    CONF_CHIP_TITLES,
    CONF_PAUSE_ENTITY,
    DOMAIN,
)
from custom_components.openvoicedisplay.display import short_titles

LONG = "Call with the landlord about the heating in the basement"
OTHER = "Handing in the term paper for the seminar"


def answer(*items):
    return {"items": [{"n": n, "title": t, "side": s} for n, t, s in items]}


@pytest.fixture
async def ws(hass, hass_ws_client, paired_display):
    assert await async_setup_component(hass, DOMAIN, {})
    client = await hass_ws_client(hass)

    async def ask(*titles: str, browser_id: str = "dev-1", **extra):
        await client.send_json_auto_id(
            {
                "type": f"{DOMAIN}/short_titles",
                "browser_id": browser_id,
                "titles": list(titles),
                **extra,
            }
        )
        return await client.receive_json()

    return ask


def main_entry(hass, mode: str, task: str | None = None) -> None:
    options = {CONF_CHIP_TITLES: mode, **({CONF_CHIP_TASK: task} if task else {})}
    MockConfigEntry(domain=DOMAIN, unique_id=ASSISTANT_ID, options=options).add_to_hass(hass)


async def test_off_without_the_setting(hass, ws) -> None:
    model = AsyncMock()
    with patch.object(short_titles, "json_request", model):
        msg = await ws(LONG, language="en")
    assert msg["success"] and msg["result"] == {}
    model.assert_not_called()


async def test_one_call_for_new_titles_then_cached(hass, ws) -> None:
    main_entry(hass, "ai", "ai_task.small")
    model = AsyncMock(return_value=answer((1, "landlord", "call · heating"), (2, "Term paper", "")))
    with patch.object(short_titles, "json_request", model):
        msg = await ws(LONG, OTHER, language="en")
        again = await ws(OTHER, language="en")
    assert msg["result"] == {
        LONG: {"title": "landlord", "side": "call · heating"},
        OTHER: {"title": "Term paper", "side": ""},
    }
    assert again["result"] == {OTHER: {"title": "Term paper", "side": ""}}
    model.assert_called_once()
    _, source, entity, _, user, schema, _ = model.call_args.args
    assert (source, entity) == ("chips", "ai_task.small")
    assert "1. " + LONG in user and "2. " + OTHER in user
    assert schema["required"] == ["items"]


async def test_no_model_call_while_paused(hass, ws) -> None:
    main_entry(hass, "ai")
    hass.config_entries.async_update_entry(
        settings.main_entry(hass),
        options={CONF_CHIP_TITLES: "ai", CONF_PAUSE_ENTITY: "input_boolean.p"},
    )
    hass.states.async_set("input_boolean.p", "on")
    model = AsyncMock(return_value=answer((1, "landlord", "")))
    with patch.object(short_titles, "json_request", model):
        msg = await ws(LONG, language="en")
        hass.states.async_set("input_boolean.p", "off")
        msg_off = await ws(LONG, language="en")
    assert msg["success"] and msg["result"] == {}
    assert msg_off["result"] == {LONG: {"title": "landlord", "side": ""}}
    model.assert_called_once()


async def test_unusable_answers_are_dropped(hass, ws) -> None:
    main_entry(hass, "ai")
    model = AsyncMock(return_value=answer((1, "", "x"), (5, "Ghost", ""), (2, "x" * 80, "")))
    with patch.object(short_titles, "json_request", model):
        msg = await ws(LONG, OTHER, language="en")
    assert msg["result"] == {}  # empty title, unknown number, longer than the original


async def test_model_error_is_reported(hass, ws) -> None:
    main_entry(hass, "ai")
    with patch.object(short_titles, "json_request", AsyncMock(side_effect=TimeoutError)):
        msg = await ws(LONG, language="en")
    assert not msg["success"] and msg["error"]["code"] == "short_titles_failed"


@pytest.mark.parametrize("titles", [[], ["x"] * 9, ["x" * 201]])
async def test_bad_requests(hass, ws, titles) -> None:
    msg = await ws(*titles)
    assert not msg["success"]


async def test_unpaired_browser_is_refused(hass, ws) -> None:
    main_entry(hass, "ai")
    model = AsyncMock()
    with patch.object(short_titles, "json_request", model):
        msg = await ws(LONG, browser_id="stranger")
    assert not msg["success"] and msg["error"]["code"] == "unknown_browser"
    model.assert_not_called()


async def test_identical_requests_share_one_model_call(hass) -> None:
    import asyncio

    main_entry(hass, "ai")
    gate = asyncio.Event()

    async def model(*args):
        await gate.wait()
        return answer((1, "landlord", ""))

    calls = AsyncMock(side_effect=model)
    shortener = short_titles.ShortTitles(hass)
    with patch.object(short_titles, "json_request", calls):
        both = asyncio.gather(*(shortener.lookup([LONG], "en") for _ in range(3)))
        for _ in range(5):
            await asyncio.sleep(0)
        gate.set()
        results = await both
    calls.assert_called_once()
    assert all(r == results[0] for r in results)
