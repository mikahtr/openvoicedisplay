"""Device entities (package 2): settings as switches and numbers, data points, alarm volume."""

from datetime import UTC, datetime, timedelta

from freezegun.api import FrozenDateTimeFactory
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
    async_mock_service,
    mock_restore_cache_with_extra_data,
)

from custom_components.openvoicedisplay.const import (
    CONF_BROWSER_ID,
    CONF_SATELLITE,
    CONF_VIEWS,
    DOMAIN,
)
from custom_components.openvoicedisplay.data import household
from custom_components.openvoicedisplay.timers.engine import ENGINE
from custom_components.openvoicedisplay.timers.models import Kind

T0 = datetime(2026, 10, 15, 5, 0, tzinfo=UTC)
P = "vaca_0a1b2c3d4"
VIEWS = [{"name": n, "card": {"type": f"custom:{n}"}} for n in ("clock", "info")]
NIGHT_AUTO = f"switch.{P}_automatic_night_mode"
ANNOUNCE = f"switch.{P}_announce_reminders"
ANSWERS = f"switch.{P}_show_answers_on_the_display"
AUTO_BRIGHTNESS = f"switch.{P}_automatic_brightness"
EXTEND = "number.openvoicedisplay_extend_timer_by"
ALARM_VOLUME = f"number.{P}_alarm_volume"


async def setup_entry(hass, satellite, display=False, data=None, options=None):
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=satellite.device_id,
        data={CONF_SATELLITE: satellite.satellite, **(data or {})},
        options={
            **({CONF_BROWSER_ID: "dev-1", CONF_VIEWS: VIEWS} if display else {}),
            **(options or {}),
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def call(hass, entity_id, service, **data):
    domain = entity_id.split(".")[0]
    await hass.services.async_call(domain, service, {"entity_id": entity_id, **data}, blocking=True)


async def test_switches_default_and_config_category(
    hass: HomeAssistant, satellite, main_entry
) -> None:
    entry = await setup_entry(hass, satellite, display=True)
    assert hass.states.get(ANNOUNCE).state == "on"
    assert hass.states.get(ANSWERS).state == "on"
    assert hass.states.get(NIGHT_AUTO).state == "off"
    assert hass.states.get(AUTO_BRIGHTNESS).state == "off"
    registry = er.async_get(hass)
    for entity_id in (ANNOUNCE, ANSWERS, NIGHT_AUTO, AUTO_BRIGHTNESS, EXTEND, ALARM_VOLUME):
        assert registry.async_get(entity_id).entity_category == "config"
    await call(hass, NIGHT_AUTO, "turn_on")
    assert entry.runtime_data.settings.night_auto is True
    await call(hass, ANNOUNCE, "turn_off")
    assert entry.runtime_data.settings.announce_reminders is False


async def test_display_switches_only_with_a_display(hass: HomeAssistant, satellite) -> None:
    await setup_entry(hass, satellite)
    assert hass.states.get(ANNOUNCE) is not None
    for entity_id in (NIGHT_AUTO, ANSWERS, AUTO_BRIGHTNESS):
        assert hass.states.get(entity_id) is None


async def test_auto_brightness_switch_turns_the_app_switch_off(
    hass: HomeAssistant, satellite
) -> None:
    source = next(iter(hass.config_entries.async_entries("vaca")))
    app = (
        er.async_get(hass)
        .async_get_or_create(
            "switch",
            "vaca",
            "SAT1-ab",
            config_entry=source,
            device_id=satellite.device_id,
            suggested_object_id="vaca_0a1b2c3d4_app_brightness",
            translation_key="auto_brightness",
        )
        .entity_id
    )
    hass.states.async_set(app, "on")
    assert await async_setup_component(hass, "switch", {})  # else the setup replaces the mock
    off = async_mock_service(hass, "switch", "turn_off")
    entry = await setup_entry(hass, satellite, display=True)
    assert entry.runtime_data.links.auto_brightness == app
    await call(hass, AUTO_BRIGHTNESS, "turn_on")
    assert [c.data["entity_id"] for c in off] == [app]


async def test_extend_number_changes_the_timer_extension(
    hass: HomeAssistant, satellite, main_entry, freezer: FrozenDateTimeFactory
) -> None:
    freezer.move_to(T0)
    entry = await setup_entry(hass, satellite)
    await call(hass, EXTEND, "set_value", value=7)
    assert household(hass).extend_minutes == 7
    result = {"id": hass.data[ENGINE].start(satellite.device_id, Kind.TIMER, seconds=5).id}
    freezer.tick(timedelta(seconds=6))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    entry.runtime_data.ringer.stop_ringing([result["id"]], snooze=True)
    timer = hass.data[ENGINE].list(satellite.device_id)[0]
    assert timer.expires - datetime.now(UTC) == timedelta(minutes=7)


async def test_alarm_volume_is_set_while_ringing_and_restored(
    hass: HomeAssistant, satellite, freezer: FrozenDateTimeFactory
) -> None:
    freezer.move_to(T0)
    hass.states.async_set(satellite.media, "idle", {"volume_level": 0.3})
    volume = async_mock_service(hass, "media_player", "volume_set")
    async_mock_service(hass, "switch", "turn_on")
    async_mock_service(hass, "switch", "turn_off")
    entry = await setup_entry(hass, satellite)
    entry.runtime_data.settings.alarm_volume = 80
    household(hass).warning_seconds = 0
    result = {"id": hass.data[ENGINE].start(satellite.device_id, Kind.TIMER, seconds=5).id}
    freezer.tick(timedelta(seconds=6))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert [c.data["volume_level"] for c in volume] == [0.8]
    await hass.services.async_call(
        DOMAIN,
        "timer_stop",
        {"device_id": satellite.device_id},
        blocking=True,
        return_response=True,
    )
    await hass.async_block_till_done()
    assert [c.data["volume_level"] for c in volume] == [0.8, 0.3]
    assert result["id"]


async def test_alarm_volume_zero_leaves_the_player_alone(
    hass: HomeAssistant, satellite, freezer: FrozenDateTimeFactory
) -> None:
    freezer.move_to(T0)
    hass.states.async_set(satellite.media, "idle", {"volume_level": 0.3})
    volume = async_mock_service(hass, "media_player", "volume_set")
    async_mock_service(hass, "switch", "turn_on")
    async_mock_service(hass, "switch", "turn_off")
    await setup_entry(hass, satellite)
    household(hass).warning_seconds = 0
    hass.data[ENGINE].start(satellite.device_id, Kind.TIMER, seconds=5)
    freezer.tick(timedelta(seconds=6))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert volume == []


async def test_volume_is_restored_after_the_ring_timeout(
    hass: HomeAssistant, satellite, freezer: FrozenDateTimeFactory
) -> None:
    freezer.move_to(T0)
    hass.states.async_set(satellite.media, "idle", {"volume_level": 0.3})
    volume = async_mock_service(hass, "media_player", "volume_set")
    async_mock_service(hass, "switch", "turn_on")
    async_mock_service(hass, "switch", "turn_off")
    entry = await setup_entry(hass, satellite)
    entry.runtime_data.settings.alarm_volume = 80
    household(hass).warning_seconds = 0
    household(hass).ring_timeout_minutes = 1
    hass.data[ENGINE].start(satellite.device_id, Kind.TIMER, seconds=5)
    for seconds in (6, 61):
        freezer.tick(timedelta(seconds=seconds))
        async_fire_time_changed(hass)
        await hass.async_block_till_done()
    assert [c.data["volume_level"] for c in volume] == [0.8, 0.3]


DISPLAY_SIZE = f"number.{P}_display_size"


async def test_display_size_is_a_restored_config_number_of_display_devices(
    hass: HomeAssistant, satellite
) -> None:
    stored = {"native_max_value": 200, "native_min_value": 50, "native_step": 1}
    mock_restore_cache_with_extra_data(
        hass,
        [
            (
                State(DISPLAY_SIZE, "125"),
                {**stored, "native_unit_of_measurement": "%", "native_value": 125},
            )
        ],
    )
    entry = await setup_entry(hass, satellite, display=True)
    state = hass.states.get(DISPLAY_SIZE)
    assert (state.state, state.attributes["min"], state.attributes["max"]) == ("125", 50, 200)
    assert entry.runtime_data.settings.display_size == 125
    entity = er.async_get(hass).async_get(DISPLAY_SIZE)
    assert entity.entity_category is EntityCategory.CONFIG
    assert entity.unique_id == f"{satellite.device_id}_display_size"


async def test_display_size_defaults_to_100(hass: HomeAssistant, satellite) -> None:
    entry = await setup_entry(hass, satellite, display=True)
    assert entry.runtime_data.settings.display_size == 100
    assert hass.states.get(DISPLAY_SIZE).state == "100"


async def test_a_device_without_display_has_no_display_size(hass: HomeAssistant, satellite) -> None:
    await setup_entry(hass, satellite)
    assert hass.states.get(DISPLAY_SIZE) is None
