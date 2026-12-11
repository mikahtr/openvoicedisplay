"""Opening a page of the OpenVoiceDisplay settings (main entry) like a user: main menu, submenu,
page.
A saved page leads back to its menu (FlowResultType.MENU)."""

from homeassistant.core import HomeAssistant

from custom_components.openvoicedisplay.assistant.bundled import BUNDLED
from custom_components.openvoicedisplay.assistant.options_flow import modules_menu


async def open_page(hass, entry, page):
    menu = await hass.config_entries.options.async_init(entry.entry_id)
    if page in modules_menu(BUNDLED):
        menu = await hass.config_entries.options.async_configure(
            menu["flow_id"], {"next_step_id": "modules"}
        )
    return await hass.config_entries.options.async_configure(
        menu["flow_id"], {"next_step_id": page}
    )


async def install(hass, agent=None):
    """Set OpenVoiceDisplay up like a user: the agent step, then the summary (the check is skipped
    when the
    agent needs no fix)."""
    from homeassistant import config_entries

    result = await hass.config_entries.flow.async_init(
        "openvoicedisplay", context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"main_agent": agent} if agent else {}
    )
    return await hass.config_entries.flow.async_configure(result["flow_id"], {})


def add_agent(hass: HomeAssistant, llm_apis) -> str:
    """A conversation agent (config subentry) whose `llm_hass_api` is `llm_apis` (None: unset)."""
    from homeassistant.config_entries import ConfigSubentry
    from homeassistant.helpers import entity_registry as er
    from pytest_homeassistant_custom_component.common import MockConfigEntry

    entry = MockConfigEntry(domain="openai_conversation")
    entry.add_to_hass(hass)
    data = {} if llm_apis is None else {"llm_hass_api": llm_apis}
    sub = ConfigSubentry(data=data, subentry_type="conversation", title="a", unique_id="a")
    hass.config_entries.async_add_subentry(entry, sub)
    entity_id = (
        er.async_get(hass)
        .async_get_or_create(
            "conversation",
            "openai_conversation",
            "agent1",
            config_entry=entry,
            config_subentry_id=sub.subentry_id,
        )
        .entity_id
    )
    hass.states.async_set(entity_id, "unknown", {"friendly_name": "Agent"})
    return entity_id
