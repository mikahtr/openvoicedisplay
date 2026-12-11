"""One display: mode, current view, show data, quiet rule (return home)."""

from collections.abc import Callable
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Any

from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.event import async_call_later
from homeassistant.util import dt as dt_util

from ..const import ACTIVITY_THROTTLE_SECONDS, BUILTIN_PREFIX, EVENT_DISPLAY_ACTIVITY
from ..data import Household
from ..listeners import Listeners
from ..timers.engine import TimerEngine
from .views import ViewConfig, check_urls

BUSY = ("listening", "processing", "responding")
OVERLAY_GRACE_SECONDS = 2  # Wyoming reports idle during continued conversations
OVERLAY_FALLBACK_SECONDS = 10


def answer_kind(views: list[ViewConfig], name: str) -> str | None:
    """'text' or 'visual' if the view shows answers (built-in info/visual card)."""
    card_type = next((str(v.card.get("type", "")) for v in views if v.name == name), "")
    for kind, builtin in (("text", "info"), ("visual", "visual")):
        if card_type == f"{BUILTIN_PREFIX}{builtin}":
            return kind
    return None


class Mode(StrEnum):
    NORMAL = "normal"
    HOLD = "hold"
    NIGHT = "night"


class DisplayController:
    """State of one display; pushes messages to its subscribed panels."""

    def __init__(
        self,
        hass: HomeAssistant,
        device_id: str,
        household: Household,
        home_view: str,
        views: list[ViewConfig],
        engine: TimerEngine,
    ) -> None:
        self.hass = hass
        self.device_id = device_id
        self._household = household
        self.home_view = home_view
        self.views = views
        self._engine = engine
        self.mode = Mode.NORMAL
        self.view = home_view
        self.data: dict[str, dict[str, Any]] = {}
        self._satellite = "idle"
        self._reported = "idle"  # the satellite entity's own state
        self._streaming = False  # the pipeline receives this device's audio
        self.questions = 0  # spoken questions so far: an answer for an older one must not be shown
        self.overlay = "idle"
        self._listening_since: datetime | None = None
        self._overlay_fallback: CALLBACK_TYPE | None = None
        self._subscribers: list[Callable[[dict[str, Any]], None]] = []
        self._listeners: Listeners[[]] = Listeners()
        self._quiet: CALLBACK_TYPE | None = None
        self._last_activity_event: datetime | None = None
        self._unsubs: list[Callable[[], None]] = []

    async def async_start(self) -> None:
        self._unsubs.append(self._engine.add_listener(self._on_timers))

    @callback
    def async_stop(self) -> None:
        self._cancel_quiet()
        self._cancel_overlay_fallback()
        # panels subscribed to this controller must re-attach to its replacement (options reload)
        self._send({"type": "resubscribe"})
        self._subscribers.clear()
        for unsub in self._unsubs:
            unsub()

    # --- public API ---------------------------------------------------------------------------

    def subscribe(self, send: Callable[[dict[str, Any]], None]) -> Callable[[], None]:
        self._subscribers.append(send)

        def unsubscribe() -> None:
            if send in self._subscribers:  # gone already when the controller stopped (reload)
                self._subscribers.remove(send)

        return unsubscribe

    def add_listener(self, listener: Callable[[], None]) -> Callable[[], None]:
        return self._listeners.add(listener)

    def snapshot(self) -> dict[str, Any]:
        return {
            "mode": self.mode.value,
            "view": self.view,
            "data": self.data,
            "overlay": self.overlay,
        }

    def navigate(self, view: str) -> None:
        self.view = view
        self._send({"type": "navigate", "view": view})
        self._changed()
        self._restart_quiet()

    def show(self, view: str, data: dict[str, Any]) -> None:
        if config := next((v for v in self.views if v.name == view), None):
            check_urls(config, data)
        self.data[view] = data
        self._send({"type": "data", "view": view, "data": data})
        self.navigate(view)

    def set_mode(self, mode: Mode) -> None:
        previous, self.mode = self.mode, mode
        self._send({"type": "mode", "mode": mode.value})
        self._changed()
        if mode is Mode.NORMAL and previous is not Mode.NORMAL and self.view != self.home_view:
            self.navigate(self.home_view)
        else:
            self._restart_quiet()

    def restore_mode(self, mode: Mode) -> None:
        """Mode from before a restart: no navigation, but listeners (night) see it."""
        self.mode = mode
        self._changed()

    def touch(self) -> None:
        self._restart_quiet()
        now = dt_util.utcnow()
        last = self._last_activity_event
        if last is None or now - last >= timedelta(seconds=ACTIVITY_THROTTLE_SECONDS):
            self._last_activity_event = now
            self.hass.bus.async_fire(
                EVENT_DISPLAY_ACTIVITY, {"device_id": self.device_id, "kind": "touch"}
            )

    def satellite_state(self, state: str) -> None:
        self._reported = state
        if self._streaming and state == "idle":
            state = "listening"  # Wyoming reports idle while a continued conversation listens
        self._update_overlay(state)
        was_busy = self._satellite in BUSY
        self._satellite = state
        if state in BUSY:
            self._cancel_quiet()
        elif was_busy:
            self._restart_quiet()

    def stt_stream(self, active: bool) -> None:
        """Start/end of the audio stream of a voice command from this device."""
        self._streaming = active
        if active:
            self.satellite_state(self._reported)
        elif self._reported == "idle" and self._satellite == "listening":
            # processing follows right away if something was said, else the overlay closes
            self._satellite = "idle"
            self._overlay_fallback = async_call_later(
                self.hass, OVERLAY_GRACE_SECONDS, self._on_overlay_fallback
            )
            self._restart_quiet()

    # --- overlay and new questions -------------------------------------------------------------

    def _update_overlay(self, state: str) -> None:
        self._cancel_overlay_fallback()
        now = dt_util.utcnow()
        if state == "listening":
            self._listening_since = now
            self._set_overlay("listening")
        elif state == "processing":
            if self._satellite != "processing":
                self.questions += 1
            self._set_overlay("processing")
            self._clear_old_answer()
        elif (
            state == "idle"
            and self.overlay == "listening"
            and self._listening_since is not None
            and now - self._listening_since < timedelta(seconds=OVERLAY_GRACE_SECONDS)
        ):
            self._overlay_fallback = async_call_later(
                self.hass, OVERLAY_FALLBACK_SECONDS, self._on_overlay_fallback
            )
        else:
            self._set_overlay("idle")

    @callback
    def _on_overlay_fallback(self, _now: datetime) -> None:
        self._overlay_fallback = None
        self._set_overlay("idle")

    def _cancel_overlay_fallback(self) -> None:
        if self._overlay_fallback:
            self._overlay_fallback()
            self._overlay_fallback = None

    def _set_overlay(self, state: str) -> None:
        # "listening" is always sent: the panel re-shows it after a spurious idle
        if state != self.overlay or state == "listening":
            self.overlay = state
            self._send({"type": "overlay", "state": state})

    def _clear_old_answer(self) -> None:
        kind = answer_kind(self.views, self.view)
        if kind is None:
            return
        if kind == "text":
            self.data[self.view] = {"loading": True}
            self._send({"type": "data", "view": self.view, "data": self.data[self.view]})
        else:
            self.data.pop(self.view, None)
        self.navigate(self.home_view)

    # --- quiet rule ---------------------------------------------------------------------------

    def _restart_quiet(self) -> None:
        self._cancel_quiet()
        if self.view == self.home_view or self.mode is Mode.HOLD:
            return
        self._quiet = async_call_later(self.hass, self._household.return_seconds, self._on_quiet)

    def _cancel_quiet(self) -> None:
        if self._quiet:
            self._quiet()
            self._quiet = None

    @callback
    def _on_quiet(self, _now: datetime) -> None:
        self._quiet = None
        if self._busy():
            return  # restarted when the blocker ends
        if self.mode is not Mode.HOLD and self.view != self.home_view:
            self.navigate(self.home_view)

    def _busy(self) -> bool:
        return self._satellite in BUSY or bool(self._engine.ringing(self.device_id))

    @callback
    def _on_timers(self, device_id: str) -> None:
        if device_id == self.device_id and not self._engine.ringing(device_id) and not self._quiet:
            self._restart_quiet()

    # --- plumbing -----------------------------------------------------------------------------

    def _send(self, message: dict[str, Any]) -> None:
        for send in list(self._subscribers):
            send(message)

    def _changed(self) -> None:
        self._listeners.notify()
