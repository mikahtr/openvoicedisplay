"""Speakers = Music Assistant players exposed to Assist; a new speaker only needs exposing in HA."""

from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from ...areas import area_entities
from ...data import entry_for_device
from ...resources import lang_data


def speakers(hass: HomeAssistant) -> list[dict[str, Any]]:
    """[{id, name, aliases, area}] sorted by name (the sensor's attribute `speakers`)."""
    ents, devs, areas = er.async_get(hass), dr.async_get(hass), ar.async_get(hass)
    out = []
    for e in ents.entities.values():
        if (
            e.platform != "music_assistant"
            or e.domain != "media_player"
            or e.disabled_by
            or dict(e.options.get("conversation") or {}).get("should_expose") is not True
        ):
            continue
        d = devs.async_get(e.device_id) if e.device_id else None
        area_id = e.area_id or (d.area_id if d else None)
        area = areas.async_get_area(area_id) if area_id else None
        out.append(
            {
                "id": e.entity_id,
                "name": e.name
                or (d.name_by_user if d else None)
                or e.original_name
                or (d.name if d else None)
                or e.entity_id,
                "aliases": [a for a in e.aliases if isinstance(a, str) and a],
                "area": area.name if area else "",
            }
        )
    return sorted(out, key=lambda s: s["name"])


def own_player(hass: HomeAssistant, device_id: str, speaker_list: list[dict[str, Any]]) -> str:
    """Music Assistant player of a satellite device: the device's configured music player if it is
    one of the speakers, else a speaker in the device's area, preferably the one whose id starts
    with the satellite's name (media_player.vaca_… for assist_satellite.vaca_…)."""
    ids = [s["id"] for s in speaker_list]
    entry = entry_for_device(hass, device_id)
    linked = entry.runtime_data.links.music_player if entry else None
    if linked and linked in ids:
        return linked
    device = dr.async_get(hass).async_get(device_id)
    room = device.area_id if device else None
    in_room = [e for e in area_entities(hass, room) if e in ids] if room else []
    sat = next(
        (
            e.entity_id
            for e in er.async_entries_for_device(er.async_get(hass), device_id)
            if e.domain == "assist_satellite"
        ),
        "",
    )
    name = sat.split(".")[-1]
    if not name:
        return ""
    return next(
        (e for e in in_room if e.startswith("media_player." + name)), in_room[0] if in_room else ""
    )


def target(
    wanted: str, own: str, speaker_list: list[dict[str, Any]], language: str | None = None
) -> str:
    """Spoken speaker ("Room", "Bose", "here" in ``language``) → player id, '' = no match."""
    w = (wanted or "").lower().strip()
    exact = partial = ""
    for s in speaker_list:
        candidates = [n.lower() for n in [s["name"], *s["aliases"], s["area"]] if n]
        if w in candidates and not exact:
            exact = s["id"]
        for n in candidates:
            if not partial and w and (w in n or n in w):
                partial = s["id"]
    return (own or "") if w in lang_data(language, "speakers")["here_words"] else (exact or partial)


def running(hass: HomeAssistant, speaker_list: list[dict[str, Any]], paused: bool = False) -> str:
    """Group leader of the first playing player with an active MA queue."""
    for wanted_state in ("playing", "paused") if paused else ("playing",):
        for s in speaker_list:
            st = hass.states.get(s["id"])
            if st and st.state == wanted_state and st.attributes.get("active_queue"):
                return (st.attributes.get("group_members") or [s["id"]])[0]
    return ""


def names(hass: HomeAssistant, player: str, speaker_list: list[dict[str, Any]]) -> str:
    """Display name(s) of a player or its group: "Kitchen + Living room"."""
    st = hass.states.get(player)
    members = (st.attributes.get("group_members") if st else None) or [player]
    out = []
    for m in members:
        known = next((s["name"] for s in speaker_list if s["id"] == m), None)
        ms = hass.states.get(m)
        out.append(known or (ms.attributes.get("friendly_name") if ms else None) or m)
    return " + ".join(out)
