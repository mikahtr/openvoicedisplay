# ruff: noqa: RUF001  (German answers with typographic dashes, long expected strings)
"""Music module: speaker list
for cards and the tool, and the builtin tool `music` driving Music Assistant."""

from unittest.mock import patch

import pytest
from homeassistant.components.homeassistant.exposed_entities import async_expose_entity
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.exceptions import HomeAssistantError, ServiceNotFound
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import llm
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.openvoicedisplay.const import CONF_BROWSER_ID, CONF_SATELLITE, DOMAIN
from tests.subentry_data import tool_subentries

ECHO = "media_player.vaca_0a1b2c3d4_mediaplayer"
GUEST = "media_player.guest_room_2"
TOOL = {
    "name": "music",
    "description": "Music",
    "parameters": {"type": "object", "properties": {"action": {"type": "string"}}},
    "builtin": "music",
}


class World:
    """Music Assistant stand-in: records service calls and moves player states like MA would."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self.calls: list[tuple[str, dict]] = []
        self.search_result: dict = {}

    def player(self, entity_id, state="idle", **attrs):
        base = {"active_queue": "q", "volume_level": 0.3, "friendly_name": entity_id}
        self.hass.states.async_set(entity_id, state, {**base, **attrs})

    def attrs(self, entity_id):
        return dict(self.hass.states.get(entity_id).attributes)

    async def handle(self, call: ServiceCall):
        name = f"{call.domain}.{call.service}"
        self.calls.append((name, dict(call.data)))
        targets = call.data.get("entity_id") or []
        targets = [targets] if isinstance(targets, str) else targets
        if name == "music_assistant.search":
            return self.search_result
        for t in targets:
            a = self.attrs(t)
            if name == "music_assistant.play_media":
                self.player(t, "playing", **{**a, "media_title": "Bohemian Rhapsody"})
            elif name == "media_player.media_pause":
                self.player(t, "paused", **a)
            elif name == "media_player.media_play":
                self.player(t, "playing", **a)
            elif name == "media_player.media_next_track":
                self.player(t, "playing", **{**a, "media_title": "Next One"})
            elif name == "media_player.volume_set":
                self.player(
                    t,
                    self.hass.states.get(t).state,
                    **{**a, "volume_level": call.data["volume_level"]},
                )
            elif name == "media_player.join":
                self.player(
                    t, "playing", **{**a, "group_members": [t, *call.data["group_members"]]}
                )
            elif name == "music_assistant.transfer_queue":
                src = call.data["source_player"]
                self.player(
                    t, "playing", **{**a, "media_title": self.attrs(src).get("media_title")}
                )
                self.player(src, "idle", **{**self.attrs(src), "media_title": None})
        return None


@pytest.fixture
async def music(hass: HomeAssistant, satellite):
    assert await async_setup_component(hass, "homeassistant", {})
    world = World(hass)
    for domain, services in {
        "music_assistant": ["search", "play_media", "transfer_queue"],
        "media_player": [
            "media_pause",
            "media_play",
            "media_stop",
            "media_next_track",
            "media_previous_track",
            "volume_set",
            "join",
            "unjoin",
        ],
    }.items():
        for s in services:
            hass.services.async_register(
                domain,
                s,
                world.handle,
                supports_response=SupportsResponse.OPTIONAL
                if s == "search"
                else SupportsResponse.NONE,
            )
    ma = MockConfigEntry(domain="music_assistant", entry_id="ma1")
    ma.add_to_hass(hass)
    areas, ents = ar.async_get(hass), er.async_get(hass)
    bedroom = areas.async_create("Bedroom")
    bath = areas.async_create("Bath")
    for eid, area, name in ((ECHO, bedroom.id, "Echo"), (GUEST, bath.id, "Guest Room")):
        e = ents.async_get_or_create(
            "media_player",
            "music_assistant",
            eid,
            suggested_object_id=eid.split(".")[1],
            config_entry=ma,
        )
        ents.async_update_entity(
            e.entity_id,
            area_id=area,
            name=name,
            aliases=["Room"] if name == "Guest Room" else [],
        )
        async_expose_entity(hass, "conversation", e.entity_id, True)
        world.player(e.entity_id)
    # not exposed: never a speaker
    hidden = ents.async_get_or_create("media_player", "music_assistant", "x", config_entry=ma)
    world.player(hidden.entity_id, "playing", media_title="secret")
    async_expose_entity(hass, "conversation", hidden.entity_id, False)
    # never decided in the UI: not a speaker either (lautsprecher.py needed an explicit yes)
    undecided = ents.async_get_or_create("media_player", "music_assistant", "y", config_entry=ma)
    world.player(undecided.entity_id, "playing", media_title="new")
    from homeassistant.helpers import device_registry as dr

    dr.async_get(hass).async_update_device(satellite.device_id, area_id=bedroom.id)
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="assistant",
        options={"music": True},
        subentries_data=tool_subentries([TOOL]),
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    yield world, satellite
    await hass.config_entries.async_unload(entry.entry_id)


async def tool(hass, device_id, language="de", **args):
    ctx = llm.LLMContext(
        platform="t", context=None, language=language, assistant="conversation", device_id=device_id
    )
    api = await llm.async_get_api(hass, "openvoicedisplay", ctx)
    return (await api.async_call_tool(llm.ToolInput(tool_name="music", tool_args=args))).data["r"]


async def test_speaker_list(hass, music) -> None:
    state = hass.states.get("sensor.openvoicedisplay_speakers")
    assert state.state == "2"
    assert state.attributes["speakers"] == [
        {"id": ECHO, "name": "Echo", "aliases": [], "area": "Bedroom"},
        {"id": GUEST, "name": "Guest Room", "aliases": ["Room"], "area": "Bath"},
    ]
    assert "liste" not in state.attributes  # English attribute names only german-ok
    er.async_get(hass).async_update_entity(GUEST, name="Bose")
    await hass.async_block_till_done()
    assert "Bose" in [
        s["name"]
        for s in hass.states.get("sensor.openvoicedisplay_speakers").attributes["speakers"]
    ]


async def test_play_on_own_device_with_exact_match(hass, music) -> None:
    world, sat = music
    world.search_result = {
        "tracks": [{"name": "Queen Song", "uri": "t1", "artists": [{"name": "Queen"}]}],
        "artists": [{"name": "Queen", "uri": "a1"}],
    }
    r = await tool(hass, sat.device_id, action="play", query="Queen")
    search = next(d for n, d in world.calls if n == "music_assistant.search")
    assert search == {
        "config_entry_id": "ma1",
        "name": "Queen",
        "media_type": ["artist", "playlist", "album", "track"],
        "limit": 5,
    }
    play = next(d for n, d in world.calls if n == "music_assistant.play_media")
    assert play == {"entity_id": ECHO, "media_id": "a1"}  # exact artist before first track
    assert r == "Spielt: Queen auf Echo"  # german-ok


async def test_play_first_track_and_named_speaker(hass, music) -> None:
    world, sat = music
    world.search_result = {
        "tracks": [{"name": "Bohemian Rhapsody", "uri": "t1", "artists": [{"name": "Queen"}]}]
    }
    r = await tool(
        hass,
        sat.device_id,
        action="play",
        query="bohemian",
        type="track",
        speaker="Room",
    )
    assert next(d for n, d in world.calls if n == "music_assistant.search")["media_type"] == [
        "track"
    ]
    assert r == "Spielt: Bohemian Rhapsody – Queen auf Guest Room"  # german-ok


async def test_messages(hass, music) -> None:
    _, sat = music
    assert await tool(hass, sat.device_id, action="play", query="x", speaker="Cellar") == (
        "Lautsprecher „Cellar“ unbekannt. Verfügbar: Echo, Guest Room"  # german-ok
    )  # german-ok
    assert (
        await tool(hass, sat.device_id, action="pause") == "Gerade läuft keine Musik."  # german-ok
    )  # german-ok
    assert (
        await tool(hass, sat.device_id, action="now_playing")
        == "Gerade läuft keine Musik."  # german-ok
    )  # german-ok
    assert (
        await tool(hass, sat.device_id, action="play", query="nothing")
        == "Nichts gefunden zu „nothing“."  # german-ok
    )
    hass.states.async_set(ECHO, "unavailable")
    assert await tool(hass, sat.device_id, action="play", query="x") == (
        "Lautsprecher bzw. Music Assistant gerade nicht erreichbar."  # german-ok
    )


async def test_pause_volume_next(hass, music) -> None:
    world, sat = music
    world.player(GUEST, "playing", media_title="Song", media_artist="Band", volume_level=0.5)
    assert (
        await tool(hass, sat.device_id, action="volume", value="+")
        == "Lautstärke 65 % auf Guest Room"  # german-ok
    )
    assert (
        await tool(hass, sat.device_id, action="volume", value="30")
        == "Lautstärke 30 % auf Guest Room"  # german-ok
    )
    assert (
        await tool(hass, sat.device_id, action="next")
        == "Spielt: Next One – Band auf Guest Room"  # german-ok
    )
    assert (
        await tool(hass, sat.device_id, action="pause")
        == "Pausiert: Next One – Band auf Guest Room"  # german-ok
    )


async def test_move_and_group(hass, music) -> None:
    world, sat = music
    world.player(GUEST, "playing", media_title="Song")
    assert (
        await tool(hass, sat.device_id, action="add")
        == "Spielt: Song auf Guest Room + Echo"  # german-ok
    )
    join = next(d for n, d in world.calls if n == "media_player.join")
    assert join == {"entity_id": GUEST, "group_members": [ECHO]}
    world.player(GUEST, "playing", media_title="Song")  # group ended
    r = await tool(hass, sat.device_id, action="resume", speaker="hier")  # -> move  # german-ok
    assert (
        "music_assistant.transfer_queue",
        {"entity_id": ECHO, "source_player": GUEST, "auto_play": True},
    ) in world.calls
    assert r == "Spielt: Song auf Echo"  # german-ok


async def test_radio(hass, music) -> None:
    world, sat = music
    world.search_result = {"radio": [{"name": "1LIVE", "uri": "library://radio/1"}]}
    r = await tool(hass, sat.device_id, action="radio", query="1live")
    assert next(d for n, d in world.calls if n == "music_assistant.search")["media_type"] == [
        "radio"
    ]
    assert r == "Radio: 1LIVE auf Echo"  # german-ok


async def test_english_answers(hass, music) -> None:
    _, sat = music
    assert await tool(hass, sat.device_id, "en", action="pause") == "No music is playing right now."
    assert (
        await tool(hass, sat.device_id, "en", action="play", query="nothing")
        == 'Nothing found for "nothing".'
    )


def test_here_words_depend_on_the_language() -> None:
    from custom_components.openvoicedisplay.assistant.music.speakers import target

    speakers = [{"id": "media_player.guest", "name": "Guest", "aliases": [], "area": ""}]
    for word in ("here", "this speaker", "This Device"):
        assert target(word, "media_player.echo", speakers, "en") == "media_player.echo"
    assert target("hier", "media_player.echo", speakers, "de") == "media_player.echo"  # german-ok
    assert target("hier", "media_player.echo", speakers, "en") == ""  # german-ok


def unregister(hass, domain, *services) -> None:
    for service in services:
        hass.services.async_remove(domain, service)


async def test_resume_continues_a_paused_player(hass, music) -> None:
    world, sat = music
    world.player(GUEST, "paused", media_title="Song", media_artist="Band")
    r = await tool(hass, sat.device_id, "en", action="resume")
    assert ("media_player.media_play", {"entity_id": GUEST}) in world.calls
    assert r == "Playing: Song \u2013 Band on Guest Room"


async def test_stop_and_remove_from_group(hass, music) -> None:
    world, sat = music
    world.player(GUEST, "playing", media_title="Song")
    assert await tool(hass, sat.device_id, "en", action="stop") == "Stopped on Guest Room"
    assert ("media_player.media_stop", {"entity_id": GUEST}) in world.calls
    with patch("custom_components.openvoicedisplay.assistant.music.tool.SETTLE", 0):
        r = await tool(hass, sat.device_id, "en", action="remove", speaker="Echo")
    assert ("media_player.unjoin", {"entity_id": ECHO}) in world.calls
    assert r == "Echo is no longer playing along."


async def test_now_playing_on_a_named_idle_speaker_says_nothing_plays(hass, music) -> None:
    _, sat = music
    r = await tool(hass, sat.device_id, "en", action="now_playing", speaker="Echo")
    assert r == "No music is playing right now."


async def test_pausing_failure_reaches_the_caller_but_a_failed_start_is_tolerated(
    hass, music
) -> None:
    world, sat = music
    world.player(GUEST, "playing", media_title="Song")

    async def failing(call: ServiceCall):
        raise HomeAssistantError("player offline")

    hass.services.async_register("media_player", "media_pause", failing)
    with pytest.raises(HomeAssistantError, match="player offline"):
        await tool(hass, sat.device_id, action="pause")
    world.search_result = {"tracks": [{"name": "Song", "uri": "t1"}]}
    hass.services.async_register("music_assistant", "play_media", failing)
    r = await tool(hass, sat.device_id, "en", action="play", query="Song")
    assert r == "Playing: Song on Guest Room"  # the script's continue_on_error


async def test_missing_music_assistant_service_is_not_hidden(hass, music) -> None:
    world, sat = music
    world.search_result = {"tracks": [{"name": "Song", "uri": "t1"}]}
    unregister(hass, "music_assistant", "play_media")
    with pytest.raises(ServiceNotFound):
        await tool(hass, sat.device_id, action="play", query="Song")
    unregister(hass, "music_assistant", "search")
    with pytest.raises(ServiceNotFound):
        await tool(hass, sat.device_id, action="play", query="Song")


async def test_failing_search_answers_nothing_found(hass, music) -> None:
    _, sat = music

    async def failing(call: ServiceCall):
        raise HomeAssistantError("MA down")

    hass.services.async_remove("music_assistant", "search")
    hass.services.async_register(
        "music_assistant", "search", failing, supports_response=SupportsResponse.OPTIONAL
    )
    r = await tool(hass, sat.device_id, "en", action="play", query="Song")
    assert r == 'Nothing found for "Song".'


@pytest.mark.parametrize(
    ("current", "value", "percent"),
    [
        (0.5, "-", 35),
        (0.5, "\u2212", 35),  # typographic minus from speech-to-text
        (0.5, "loud", 50),  # not a number: unchanged
        (None, "+", 45),  # unknown volume counts as 30 %
        ("n/a", "-", 15),
        (0.95, "+", 100),
        (0.1, "-", 0),
    ],
)
async def test_volume_words_and_limits(hass, music, current, value, percent) -> None:
    world, sat = music
    world.player(GUEST, "playing", media_title="Song", volume_level=current)
    await tool(hass, sat.device_id, action="volume", value=value)
    assert world.attrs(GUEST)["volume_level"] == pytest.approx(percent / 100)


async def test_next_waits_until_the_title_changes(hass, music) -> None:
    world, sat = music
    world.player(GUEST, "playing", media_title="Song", media_artist="Band")

    async def slow_next(call: ServiceCall):  # the title changes a moment after the call returns
        hass.loop.call_later(
            0.05,
            hass.states.async_set,
            GUEST,
            "playing",
            {**world.attrs(GUEST), "media_title": "Later"},
        )

    hass.services.async_register("media_player", "media_next_track", slow_next)
    r = await tool(hass, sat.device_id, "en", action="next")
    assert r == "Playing: Later \u2013 Band on Guest Room"


async def test_typed_in_the_app_uses_the_first_display_device(hass, music) -> None:
    world, sat = music
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=sat.device_id,
        data={CONF_SATELLITE: sat.satellite},
        options={CONF_BROWSER_ID: "b1"},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    world.search_result = {"tracks": [{"name": "Song", "uri": "t1"}]}
    r = await tool(hass, None, "en", action="play", query="Song")
    assert r == "Playing: Song on Echo"  # the display's own speaker (bedroom)


async def test_typed_in_the_app_without_a_display_controls_the_running_player(hass, music) -> None:
    world, _ = music
    world.player(GUEST, "playing", media_title="Song")
    r = await tool(hass, None, "en", action="pause")
    assert r == "Paused: Song on Guest Room"


async def test_configured_music_player_of_the_device_wins_over_the_area_guess(hass, music) -> None:
    world, sat = music
    device = MockConfigEntry(
        domain=DOMAIN,
        unique_id=sat.device_id,
        data={CONF_SATELLITE: sat.satellite},
        options={"music_player": GUEST},
    )
    device.add_to_hass(hass)
    assert await hass.config_entries.async_setup(device.entry_id)
    await hass.async_block_till_done()
    world.search_result = {"tracks": [{"name": "Song", "uri": "t1", "artists": []}]}
    await tool(hass, sat.device_id, action="play", query="Song")
    play = next(d for n, d in world.calls if n == "music_assistant.play_media")
    assert play["entity_id"] == GUEST
