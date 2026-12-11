# ruff: noqa: RUF001, RUF002  (names keep typographic dashes)
"""Builtin tool music: play, radio, control, volume, move and group speakers via Music Assistant.
The answers come from texts/<lang>.json."""

import asyncio
from collections.abc import Callable
from typing import Any

from homeassistant.core import Context, Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError, ServiceNotFound
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_track_state_change_event

from ...texts import text
from .speakers import names, own_player, running, target

KINDS = {"track": "track", "artist": "artist", "album": "album", "playlist": "playlist"}
NEED_ACTIVE = ("pause", "stop", "next", "previous", "move", "add")
SETTLE = 1.0  # seconds after volume / leaving a group (the script's delay)


class MusicTool:
    def __init__(
        self, hass: HomeAssistant, speaker_list: Callable[[], list[dict[str, Any]]]
    ) -> None:
        self.hass = hass
        self._speaker_list = speaker_list

    def _state(self, entity_id: str) -> str:
        st = self.hass.states.get(entity_id)
        return st.state if st else "unknown"

    def _attr(self, entity_id: str, name: str) -> Any:
        st = self.hass.states.get(entity_id)
        return st.attributes.get(name) if st else None

    async def _call(
        self,
        domain: str,
        service: str,
        player: str,
        data: dict[str, Any] | None = None,
        context: Context | None = None,
        ignore_errors: bool = False,
    ) -> None:
        try:
            await self.hass.services.async_call(
                domain,
                service,
                data or {},
                blocking=True,
                target={"entity_id": player},
                context=context,
            )
        except ServiceNotFound:
            raise  # continue_on_error does not hide a missing integration
        except HomeAssistantError:
            if not ignore_errors:  # continue_on_error in the script
                raise

    async def _wait(self, entity_id: str, check: Callable[[], bool], timeout: float) -> None:
        if check():
            return
        done = asyncio.Event()

        @callback
        def changed(_event: Event[EventStateChangedData]) -> None:
            if check():
                done.set()

        unsub = async_track_state_change_event(self.hass, [entity_id], changed)
        try:
            await asyncio.wait_for(done.wait(), timeout)
        except TimeoutError:
            pass
        finally:
            unsub()

    async def run(
        self,
        args: dict[str, Any],
        device_id: str | None,
        context: Context | None,
        language: str | None = None,
    ) -> str:
        speaker_list = self._speaker_list()
        action = str(args.get("action") or "")
        own = own_player(self.hass, device_id, speaker_list) if device_id else ""
        wanted = str(args.get("speaker") or "").strip()
        query = str(args.get("query") or "").strip()
        named = (
            target(wanted, own, speaker_list, language or self.hass.config.language)
            if wanted
            else ""
        )
        playing = running(self.hass, speaker_list)
        active = running(self.hass, speaker_list, paused=True)
        named = named or (own if action == "add" else "")
        if (
            action == "resume"
            and named
            and playing
            and named not in (self._attr(playing, "group_members") or [playing])
        ):
            action = "move"
        dest = named or (playing if action in ("play", "radio") else active) or own
        if wanted and not named:
            available = ", ".join(s["name"] for s in speaker_list)
            return text(language, "music.speaker_unknown", speaker=wanted, available=available)
        if (action in NEED_ACTIVE and not active) or (
            action == "now_playing" and not named and not active
        ):
            return text(language, "music.nothing_playing")
        if not dest or self._state(dest) in ("unavailable", "unknown"):
            return text(language, "music.unreachable")

        hit_name = ""
        if action in ("play", "radio"):
            uri, hit_name = await self._find(
                dest, action, query, str(args.get("type") or ""), context
            )
            if not uri:
                return text(language, "music.not_found", query=query)
            await self._call(
                "music_assistant",
                "play_media",
                dest,
                {"media_id": uri},
                context,
                ignore_errors=True,
            )
        elif action == "pause":
            await self._call("media_player", "media_pause", dest, context=context)
        elif action == "resume":
            await self._call("media_player", "media_play", dest, context=context)
        elif action == "stop":
            await self._call("media_player", "media_stop", dest, context=context)
        elif action in ("next", "previous"):
            before = self._attr(dest, "media_title")
            service = "media_next_track" if action == "next" else "media_previous_track"
            await self._call("media_player", service, dest, context=context, ignore_errors=True)
            await self._wait(dest, lambda: self._attr(dest, "media_title") != before, 5)
        elif action == "volume":
            for player in self._attr(dest, "group_members") or [dest]:
                level = _volume(args.get("value"), self._attr(player, "volume_level"))
                await self._call(
                    "media_player", "volume_set", player, {"volume_level": level}, context, True
                )
            await asyncio.sleep(SETTLE)
        elif action == "move":
            await self._call(
                "music_assistant",
                "transfer_queue",
                dest,
                {"source_player": active, "auto_play": True},
                context,
                ignore_errors=True,
            )
            await self._wait(dest, lambda: self._state(dest) == "playing", 8)
        elif action == "add" and dest != active:
            await self._call(
                "media_player", "join", active, {"group_members": [dest]}, context, True
            )
            await self._wait(active, lambda: dest in (self._attr(active, "group_members") or []), 5)
        elif action == "remove":
            await self._call("media_player", "unjoin", dest, context=context, ignore_errors=True)
            await asyncio.sleep(SETTLE)
        return self._answer(action, dest, hit_name, language)

    async def _find(
        self, dest: str, action: str, query: str, kind: str, context: Context | None
    ) -> tuple[str, str]:
        if action == "radio":
            media_type = ["radio"]
        elif kind in KINDS:
            media_type = [KINDS[kind]]
        else:
            media_type = ["artist", "playlist", "album", "track"]
        entity = er.async_get(self.hass).async_get(dest)
        try:
            response: Any = await self.hass.services.async_call(
                "music_assistant",
                "search",
                {
                    "config_entry_id": entity.config_entry_id if entity else None,
                    "name": query,
                    "media_type": media_type,
                    "limit": 5,
                },
                blocking=True,
                return_response=True,
                context=context,
            )
        except ServiceNotFound:
            raise
        except HomeAssistantError:  # continue_on_error in the script
            response = None
        r: dict[str, Any] = dict(response) if isinstance(response, dict) else {}
        # exact name first (artist, playlist, album, track), else first track, else any hit
        groups = ["radio"] if action == "radio" else ["artists", "playlists", "albums", "tracks"]
        w = query.lower()
        uri = next(
            (x["uri"] for li in groups for x in r.get(li) or [] if x["name"].lower() == w), ""
        )
        if not uri:
            order = ["radio"] if action == "radio" else ["tracks", "albums", "playlists", "artists"]
            uri = next((r[li][0]["uri"] for li in order if r.get(li)), "")
        name = ""  # for the answer (don't wait for the start, on slow speakers it takes up to 14 s)
        for li in ("radio", "artists", "playlists", "albums", "tracks"):
            for x in r.get(li) or []:
                if not name and x["uri"] == uri:
                    artists = x.get("artists") or []
                    a = artists[0].get("name", "") if artists else ""
                    name = x["name"] + (" – " + a if a else "")
        return uri, name

    def _answer(self, action: str, dest: str, hit_name: str, language: str | None) -> str:
        speaker_list = self._speaker_list()
        now = running(self.hass, speaker_list, paused=True)
        if action in ("play", "radio", "move", "remove", "volume", "resume"):
            pid = dest
        else:
            pid = now or dest
        who = names(self.hass, pid, speaker_list)
        t = self._attr(pid, "media_title") or ""
        k = self._attr(pid, "media_artist") or ""
        radio = "://radio/" in (self._attr(pid, "media_content_id") or "")
        what = (self._attr(pid, "media_album_name") or t) if radio else t + (" – " + k if k else "")
        if action in ("play", "radio"):
            key = "music.radio" if action == "radio" else "music.playing"
            return text(language, key, what=hit_name, who=who)
        if action == "volume":
            percent = round((self._attr(pid, "volume_level") or 0) * 100)  # Jinja round
            return text(language, "music.volume", percent=percent, who=who)
        if action == "remove":
            return text(language, "music.removed", who=who)
        if action == "stop":
            return text(language, "music.stopped", who=who)
        if action == "now_playing" and not now:
            return text(language, "music.nothing_playing")
        if self._state(pid) == "paused":
            return text(language, "music.paused", what=what, who=who)
        return text(language, "music.radio" if radio else "music.playing", what=what, who=who)


def _volume(value: Any, current: Any) -> float:
    """+ : +15 %, - : -15 %, else 0–100; clamped, 2 decimals."""
    w = str(value if value is not None else "").strip().replace("−", "-")
    try:
        old = float(current)
    except TypeError, ValueError:
        old = 0.3
    if "+" in w:
        new = old + 0.15
    elif "-" in w:
        new = old - 0.15
    else:
        try:
            new = float(w) / 100
        except ValueError:
            new = old
    return round(min(max(new, 0), 1), 2)
