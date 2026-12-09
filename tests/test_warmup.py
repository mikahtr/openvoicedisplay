"""LLM warm-up: one tiny request to the main agent's provider when a satellite starts listening."""

import sys
import time
from types import SimpleNamespace

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.openvoicedisplay.assistant import warmup
from custom_components.openvoicedisplay.assistant.warmup import Warmup
from custom_components.openvoicedisplay.const import EVENT_SATELLITE, EVENT_USAGE
from tests.assistant_data import fake_assistant_data

AGENT = "conversation.gpt"


class FakeClient:
    def __init__(self, fail=False):
        self.calls = []
        self.fail = fail
        self.responses = self

    async def create(self, **kwargs):
        self.calls.append(kwargs)
        if self.fail:
            raise RuntimeError("provider down")


def agent(hass: HomeAssistant, domain="openai_conversation", fail=False) -> FakeClient:
    entry = MockConfigEntry(domain=domain, options={"chat_model": "gpt-test"})
    entry.add_to_hass(hass)
    entry.runtime_data = client = FakeClient(fail)
    er.async_get(hass).async_get_or_create(
        "conversation", domain, "gpt", suggested_object_id="gpt", config_entry=entry
    )
    return client


async def listen(hass: HomeAssistant, kind="listening") -> None:
    hass.bus.async_fire(EVENT_SATELLITE, {"device_id": "d", "kind": kind})
    await hass.async_block_till_done()


@pytest.fixture
def started(hass: HomeAssistant):
    w = Warmup(hass, AGENT)
    hass.bus.async_listen(EVENT_SATELLITE, w.on_satellite)
    hass.bus.async_listen(EVENT_USAGE, w.on_usage)
    return w


async def test_listening_after_idle_sends_one_tiny_request(hass, started) -> None:
    client = agent(hass)
    await listen(hass, "speaking")
    assert client.calls == []
    await listen(hass)
    assert client.calls == [
        {
            "model": "gpt-test",
            "input": "Hi",
            "max_output_tokens": 16,
            "store": False,
            "timeout": warmup.TIMEOUT_SECONDS,
        }
    ]
    await listen(hass)  # within two minutes
    assert len(client.calls) == 1


async def test_a_recent_answer_of_the_agent_counts_as_request(hass, started) -> None:
    client = agent(hass)
    hass.bus.async_fire(EVENT_USAGE, {"agent_id": AGENT})
    await listen(hass)
    assert client.calls == []
    started._last = time.monotonic() - warmup.IDLE_SECONDS - 1
    await listen(hass)
    assert len(client.calls) == 1


async def test_other_providers_are_left_alone(hass, started) -> None:
    client = agent(hass, domain="google_generative_ai_conversation")
    await listen(hass)
    assert client.calls == []


async def test_no_warmup_while_braked(hass, started) -> None:
    client = agent(hass)
    fake_assistant_data(hass, brake=SimpleNamespace(active=True))
    await listen(hass)
    assert client.calls == []


async def test_provider_error_is_swallowed(hass, started) -> None:
    client = agent(hass, fail=True)
    await listen(hass)
    assert len(client.calls) == 1


async def test_option_off_registers_no_listener(hass: HomeAssistant) -> None:
    client = agent(hass)
    entry = MockConfigEntry(
        domain="openvoicedisplay",
        unique_id="assistant",
        options={"main_agent": AGENT, "llm_warmup": False},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    await listen(hass)
    assert client.calls == []


@pytest.mark.parametrize(("extra", "calls"), [({}, 0), ({"llm_warmup": True}, 1)])
async def test_option_off_by_default(hass: HomeAssistant, extra: dict, calls: int) -> None:
    client = agent(hass)
    entry = MockConfigEntry(
        domain="openvoicedisplay", unique_id="assistant", options={"main_agent": AGENT, **extra}
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    await listen(hass)
    assert len(client.calls) == calls


async def test_lazy_client_module_is_imported_off_the_loop(hass: HomeAssistant, monkeypatch):
    jobs = []
    real = hass.async_add_executor_job

    def track(func, *args):
        jobs.append(args)
        return real(func, *args)

    monkeypatch.setattr(hass, "async_add_executor_job", track)
    await warmup.async_preload(hass)
    assert (warmup.LAZY_MODULE,) in jobs
    assert warmup.LAZY_MODULE in sys.modules
