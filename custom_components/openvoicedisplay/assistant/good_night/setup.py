"""Good-night module in the assistant entry: the evening routine (overview of tomorrow, wake-up
suggestion, alarm state), composed and spoken once per evening on the satellite. Learning:
learning.py, lights: lights.py, the good-night intent: intent.py.

State (HA Store): the evening already done, learned leads per category, the open suggestion.
Mutations run under an asyncio.Lock; calendar calls never hold it."""

import asyncio
import datetime as dt
import logging
from collections.abc import Awaitable, Callable, Coroutine
from dataclasses import dataclass
from typing import Any

import probatio as vol
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EVENT_STATE_CHANGED
from homeassistant.core import (
    Event,
    EventStateChangedData,
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
    callback,
)
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.util import dt as dt_util

from ... import data, proactive, settings
from ... import satellite as sat
from ...const import DOMAIN, SIGNAL_ANSWER
from ...data_sources.calendar import fetch_events, good_night_ignored
from ...listeners import Listeners
from ...services_helpers import register_intent, register_service, satellite_device
from ...store import LockedStore
from ...texts import clock, join_and, text
from ...timers.engine import ENGINE
from ...timers.models import Kind
from ...timers.stop import resolve_device
from ...timeutil import evening_day, in_window, tz
from ..alarm_tool import TOOL_NAME as ALARM_TOOL
from ..modules import running_instance
from . import logic
from .const import (
    CONF_GOOD_NIGHT_LIGHTS,
    CONF_LEAD_ONLINE,
    CONF_LEAD_PLACE,
    CONF_LEAD_UNKNOWN,
    CONF_LIGHTS_FROM,
    CONF_LIGHTS_UNTIL,
    CONF_NO_ALARM_AFTER,
    CONF_WAKE_EARLIEST,
)
from .intent import GoodNightIntentHandler
from .learning import (
    KIND,
    PRIOR,
    add_sample,
    features,
    learn_open,
    open_record,
    same_turn_sample,
)
from .lights import async_lights_off, is_light, satellites, went_dark

_LOGGER = logging.getLogger(__name__)
STORE_KEY = f"{DOMAIN}.good_night"
STORE_VERSION = 1
CALENDAR_TIMEOUT = 60  # one calendar read
IDLE_TIMEOUT = 120  # seconds a conversation may keep the satellite busy, then it is dropped
SETTLE = 0.3  # seconds idle before speaking: a follow-up question starts right after idle
ANSWER_WINDOW = dt.timedelta(seconds=60)  # the last question counts as "the sentence" this long
GOOD_NIGHT_TIMEOUT = 3  # seconds the intent waits for the routine before it only wishes


@dataclass
class Routine:
    text: str  # what is spoken
    context: str  # extra system prompt for the follow-up answer ("" without a question)
    ask: bool  # the text ends in a question
    day: str = ""  # the evening it belongs to (isoformat), for the done flag
    open: dict[str, Any] | None = None  # suggestion to learn from, saved once it was spoken
    sample: tuple[str, int, str] | None = None  # (category, lead minutes, alarm id) set this turn
    learn: tuple[dict[str, str], str] | None = None  # (moment, outcome) of a question not asked


class GoodNightModule:
    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        calendars: Callable[[], list[str]],  # calendar entity ids (ignored ones are removed here)
        name: str,
        evening_items: Callable[[], list[str]] | None,
        # the assistant's own task slots: never an appointment
        assistant_calendar: str | None = None,
    ) -> None:
        self.hass = hass
        self.entry = entry
        self._calendars = calendars
        self._name = name
        self._evening_items = evening_items
        self._assistant_calendar = assistant_calendar
        self._store = LockedStore(
            hass,
            STORE_VERSION,
            STORE_KEY,
            {"evening_date": None, "samples": {}, "open": None, "counted": None, "judged": None},
        )
        self._proactive = proactive.make_store(hass)  # whether the alarm question is worth it
        self._answers: dict[str, tuple[dt.datetime, str]] = {}
        self._claimed: set[str] = set()  # devices with a routine scheduled or running
        self._listeners: Listeners[[]] = Listeners()

    # ---------- state ----------

    def add_listener(self, listener: Callable[[], None]) -> Callable[[], None]:
        return self._listeners.add(listener)

    def done_today(self) -> bool:
        """The evening routine ran for the current evening."""
        return self._store.data["evening_date"] == evening_day(dt_util.now()).isoformat()

    async def async_setup(self) -> None:
        hass, entry = self.hass, self.entry
        await self._store.load()
        await self._proactive.load()
        entry.async_on_unload(async_dispatcher_connect(hass, SIGNAL_ANSWER, self._on_answer))
        engine = hass.data.get(ENGINE)
        if engine is not None:
            entry.async_on_unload(engine.add_listener(self._on_timers))
        register_intent(hass, entry, GoodNightIntentHandler(self))
        entry.async_on_unload(
            hass.bus.async_listen(
                EVENT_STATE_CHANGED,
                self._on_light,
                event_filter=is_light,
            )
        )

    # ---------- the last question (the sentence of the lights-off trigger) ----------

    @callback
    def _on_answer(self, data: dict[str, Any]) -> None:
        device_id = data.get("device_id")
        if device_id:
            self._answers[device_id] = (dt_util.utcnow(), str(data.get("question") or ""))

    def last_question(self, device_id: str) -> str | None:
        """Question of the device's last answer within 60 s."""
        answered = self._answers.get(device_id)
        if answered is None or dt_util.utcnow() - answered[0] > ANSWER_WINDOW:
            return None
        return answered[1]

    # ---------- composing ----------

    def _leads(self, samples: dict[str, list[int]]) -> logic.Leads:
        def lead(category: str, key: str) -> dt.timedelta:
            minutes = int(settings.get(self.hass, self.entry.options, key))
            return logic.learned(samples.get(category, [])) or dt.timedelta(minutes=minutes)

        return logic.Leads(
            online=lead("online", CONF_LEAD_ONLINE),
            unknown=lead("unknown", CONF_LEAD_UNKNOWN),
            place=lead("place", CONF_LEAD_PLACE),
        )

    def _time(self, key: str, default: dt.time) -> dt.time:
        value = str(settings.get(self.hass, self.entry.options, key))
        return dt_util.parse_time(value) or default

    def _ignored(self) -> list[str]:
        return good_night_ignored(self.entry)

    def _ignored_names(self) -> set[str]:
        """Ignored calendars (and the assistant calendar) by entity id and by name (a richer
        source only knows names)."""
        ignored = self._ignored()
        states = (self.hass.states.get(e) for e in ignored)
        names = {*ignored, *(s.name for s in states if s)}
        return {*names, self._assistant_calendar} if self._assistant_calendar else names

    async def _events(self, day: dt.date) -> list[logic.Event] | None:
        """Events of `day`; None when the calendar is unreachable."""
        ignored = self._ignored()
        entities = [e for e in self._calendars() if e not in ignored]
        start = dt.datetime.combine(day, dt.time(0), tz())
        end = dt.datetime.combine(day + dt.timedelta(days=1), dt.time(0), start.tzinfo)
        try:
            async with asyncio.timeout(CALENDAR_TIMEOUT):
                found = await fetch_events(self.hass, start, end, entities)
            return [logic.event_from(e) for e in found]
        except Exception as err:  # without a calendar only the alarm state is spoken
            _LOGGER.warning("Calendar: %s", type(err).__name__)
            return None

    def _alarms(self) -> list[Any]:
        engine = self.hass.data.get(ENGINE)
        if engine is None:
            return []
        return [t for t in engine.list(None) if t.kind is Kind.ALARM]

    async def _build(self, sentence: str | None, good_night: bool, preview: bool) -> Routine | None:
        """None when this evening is already done; text "" when there is nothing to say.
        `preview` ignores the done flag."""
        hass = self.hass
        language = hass.config.language
        now = dt_util.now()
        day = evening_day(now)
        tomorrow = day + dt.timedelta(days=1)
        async with self._store.lock:
            data = self._store.data
            if not preview and data["evening_date"] == day.isoformat():
                return None
            samples = {k: list(v) for k, v in data["samples"].items()}
        events = await self._events(tomorrow)
        first = logic.first_event(events or [], tomorrow, self._ignored_names())
        wake = None
        if first is not None:
            wake = logic.suggestion(
                first,
                self._leads(samples),
                self._time(CONF_NO_ALARM_AFTER, dt.time(13, 0)),
                self._time(CONF_WAKE_EARLIEST, dt.time(5, 0)),
            )
        alarms = self._alarms()
        alarm = logic.tomorrow_alarm([t.expires for t in alarms], now)
        sample = None
        if first is not None and wake is not None:
            sample = same_turn_sample(alarms, now, first, logic.category(first))

        def tx(key: str, **values: object) -> str:
            return text(language, f"good_night.{key}", **values)

        items = list(self._evening_items()) if self._evening_items else []
        parts: list[str] = []
        if items:
            parts.append(tx("tomorrow", items=join_and(language, items)))
        rule = ""
        ask_open = None
        learn = None
        moved = alarm is not None and wake is not None and alarm > wake
        question = wake is not None and (alarm is None or moved)
        moment = None
        if first is not None and wake is not None:
            moment = features(logic.category(first), wake, tomorrow)
        mentioned = logic.mentions_alarm(sentence, language)
        if moment is not None and sample:
            learn = (
                moment,
                "acted_unasked",
            )  # set without being asked: the question was not needed
        elif moment is not None and question and mentioned:
            learn = (moment, "declined")  # "no alarm" said before the question came
        if (
            moment is not None
            and proactive.decide(self._proactive.data, KIND, moment, PRIOR) != "speak"
        ):
            question = False  # learned: not worth asking now ("show" waits for a quiet chip)
        if not mentioned:
            if moved and question:
                assert first is not None and alarm is not None and wake is not None
                alarm_text, wake_text = clock(language, alarm, True), clock(language, wake, True)
                parts.append(
                    tx(
                        "alarm_move",
                        alarm=alarm_text,
                        start=clock(language, first["start"].astimezone(now.tzinfo)),
                        wake=wake_text,
                    )
                )
                rule = tx(
                    "rule_move",
                    name=self._name,
                    alarm=alarm_text,
                    wake=wake.strftime("%H:%M"),
                    tool=ALARM_TOOL,
                )
                ask_open = (first, logic.category(first), wake)
            elif alarm is not None:
                parts.append(tx("alarm_set", alarm=clock(language, alarm, True)))
            elif question:
                assert first is not None and wake is not None
                parts.append(
                    tx(
                        "suggest",
                        start=clock(language, first["start"].astimezone(now.tzinfo)),
                        wake=clock(language, wake, True),
                    )
                )
                rule = tx(
                    "rule_suggest", name=self._name, wake=wake.strftime("%H:%M"), tool=ALARM_TOOL
                )
                ask_open = (first, logic.category(first), wake)
        if (
            not parts
            and events is not None
            and first is None
            and not items
            and not good_night
            and alarm is None
        ):
            parts.append(tx("no_events"))
        if not parts:
            return Routine("", "", False, day.isoformat(), None, sample, learn)
        spoken = " ".join([tx("wish")] * good_night + parts)
        record = open_record(now, tomorrow, *ask_open) if ask_open else None
        context = tx("context", name=self._name, text=spoken, rule=rule) if rule else ""
        return Routine(spoken, context, bool(rule), day.isoformat(), record, sample, learn)

    # ---------- learning ----------

    @callback
    def _on_timers(self, device_id: str) -> None:
        self.entry.async_create_background_task(
            self.hass, self._learn_open(), f"{DOMAIN} good-night learning"
        )

    async def _learn_open(self) -> None:
        alarms = self._alarms()  # before the lock: read and clear `open` in one block
        async with self._store.locked() as d:
            moment = (d["open"] or {}).get("features")
            outcome = learn_open(d, alarms, tz())
        if moment and outcome:
            await self._judge(moment, outcome)

    async def _judge(self, moment: dict[str, str], outcome: str) -> None:
        async with self._proactive.locked() as p:
            proactive.record(p, KIND, moment, outcome)

    # ---------- speaking ----------

    async def run(
        self,
        device_id: str,
        sentence: str | None,
        good_night: bool,
        routine: Routine | None = None,
    ) -> bool:
        """Say the routine on the device's satellite once it is idle; whether it spoke.
        Without a `sentence` the last question counts as it (it arrives after the turn ends).
        A `routine` composed by the caller is spoken as it is."""
        hass = self.hass
        entry = data.entry_for_device(hass, device_id)
        if entry is None:
            return False
        satellite = entry.runtime_data.links.satellite
        if not satellite or hass.states.get(satellite) is None:
            return False
        if routine is None:
            if sentence is None:
                if not await sat.wait_idle(hass, satellite, SETTLE, IDLE_TIMEOUT):
                    return False
                sentence = self.last_question(device_id)
            routine = await self._build(sentence, good_night, preview=False)  # slow: no lock
            if routine is None:
                return False
        if not routine.text:  # nothing to say, but an alarm set this turn is still learned
            await self._persist(routine, spoken=False)
            return False
        async with sat.speaking_lock(hass, satellite):
            if not await sat.wait_idle(hass, satellite, SETTLE, IDLE_TIMEOUT):
                return False
            # good night is an explicit request: its own lights-off may have made the device quiet
            if not sat.can_ask(hass, satellite) or not (good_night or sat.may_speak(hass, entry)):
                return False
            if self._store.data["evening_date"] == routine.day:  # done meanwhile by another run
                return False
            # saved before speaking: start_conversation may return only after the follow-up turn,
            # and an alarm made in that turn must find `open`
            undo = await self._persist(routine, spoken=True)
            try:
                if routine.ask:
                    await hass.services.async_call(
                        "assist_satellite",
                        "start_conversation",
                        {
                            "entity_id": [satellite],
                            "start_message": routine.text,
                            "extra_system_prompt": routine.context,
                            "preannounce": False,
                        },
                        blocking=True,
                    )
                else:
                    await hass.services.async_call(
                        "assist_satellite",
                        "announce",
                        {"entity_id": [satellite], "message": routine.text, "preannounce": False},
                        blocking=True,
                    )
            except HomeAssistantError as err:
                _LOGGER.warning("Evening routine could not be spoken: %s", err)
                await undo()
                return False
            return True

    async def _persist(self, routine: Routine, spoken: bool) -> Callable[[], Awaitable[None]]:
        """Save what the routine carries: the done flag, the open suggestion, the same-turn sample.
        Returns a coroutine function that takes back the done flag and `open` (the sample stays:
        it is what the user did, and `counted` prevents counting it twice)."""
        judged: list[tuple[dict[str, str], str]] = []
        async with self._store.locked() as d:
            before = {k: d.get(k) for k in ("evening_date", "open")}
            if routine.sample and d.get("counted") != routine.sample[2]:
                add_sample(d, routine.sample[0], routine.sample[1])
                d["counted"] = routine.sample[2]  # a second routine in this turn must not count it
            if routine.learn and d.get("judged") != routine.day:
                judged.append(routine.learn)
                d["judged"] = routine.day  # one outcome per evening
            if spoken:
                if d["open"] and d["open"].get("features"):  # asked, and no alarm came of it
                    judged.append((d["open"]["features"], "declined"))
                d["evening_date"] = routine.day
                d["open"] = routine.open
                if routine.open:
                    d["judged"] = routine.day
        for moment, outcome in judged:
            await self._judge(moment, outcome)
        self._changed()

        async def undo() -> None:
            async with self._store.locked() as d:  # only what is still this run's
                if d["evening_date"] == routine.day:
                    d["evening_date"] = before["evening_date"]
                if d["open"] is routine.open:
                    d["open"] = before["open"]
            self._changed()

        return undo

    def _changed(self) -> None:
        self._listeners.notify()

    # ---------- triggers ----------

    def _claim(self, device_id: str) -> bool:
        """One routine per device at a time: a second trigger (tool and lights) adds nothing."""
        if device_id in self._claimed:
            return False
        self._claimed.add(device_id)
        return True

    def _start(self, device_id: str, job: Callable[[], Coroutine[Any, Any, object]]) -> None:
        """Run `job` in the background; the device must be claimed (released when it ends)."""
        coro = job()
        try:
            task = self.entry.async_create_background_task(
                self.hass, coro, f"{DOMAIN} good-night routine"
            )
        except Exception:
            coro.close()
            self._claimed.discard(device_id)
            raise
        task.add_done_callback(lambda _: self._claimed.discard(device_id))

    @callback
    def schedule(self, device_id: str, sentence: str | None, good_night: bool) -> None:
        if self._claim(device_id):
            self._start(device_id, lambda: self.run(device_id, sentence, good_night))

    async def _good_night_or_wish(
        self, device_id: str, sentence: str, routine: Routine, language: str | None
    ) -> None:
        """The intent answered nothing: whatever happens, the good night is said."""
        try:
            if await self.run(device_id, sentence, True, routine):
                return
        except Exception as err:  # the good night is said whatever the routine does
            _LOGGER.warning("Evening routine failed: %s", type(err).__name__)
        satellite = dict(satellites(self.hass)).get(device_id)
        if satellite is None:
            return
        try:
            await self.hass.services.async_call(
                "assist_satellite",
                "announce",
                {
                    "entity_id": [satellite],
                    "message": text(language, "good_night.wish"),
                    "preannounce": False,
                },
                blocking=True,
            )
        except HomeAssistantError as err:
            _LOGGER.warning("Good night could not be spoken: %s", err)

    @callback
    def _on_light(self, event: Event[EventStateChangedData]) -> None:
        """The last light of a satellite's area went off inside the window: the evening routine."""
        start = self._time(CONF_LIGHTS_FROM, dt.time(21, 0))
        end = self._time(CONF_LIGHTS_UNTIL, dt.time(3, 0))
        if not in_window(dt_util.now().time(), start, end):
            return
        for device_id in went_dark(self.hass, event.data):
            self.schedule(device_id, None, False)

    async def _lights_off(self, device_id: str) -> None:
        if settings.get(self.hass, self.entry.options, CONF_GOOD_NIGHT_LIGHTS):
            await async_lights_off(self.hass, device_id)

    async def _compose_in_time(self, sentence: str) -> Routine | None:
        """The raw routine (text "" when there is nothing to say) within 3 s;
        None when it is done already, too slow, or fails: the intent then says just the wish."""
        try:
            async with asyncio.timeout(GOOD_NIGHT_TIMEOUT):
                return await self._build(sentence, True, preview=False)
        except Exception as err:  # TimeoutError included
            _LOGGER.warning("Evening routine not composed: %s", type(err).__name__)
            return None

    async def good_night(self, device_id: str | None, sentence: str, language: str | None) -> str:
        """Lights off and the evening routine, merged with the good night. Returns the speech of
        the intent: "" when the routine speaks it after the turn, else just the good night."""
        device = resolve_device(self.hass, device_id)
        wish = text(language, "good_night.wish")
        if device is None:
            return wish
        claimed = self._claim(device)
        started = False
        try:
            routine, _ = await asyncio.gather(
                self._compose_in_time(sentence), self._lights_off(device)
            )
            if routine is None or not claimed:
                return wish
            if not routine.text:  # nothing to say: the wish is the evening, a late light-off none
                await self._persist(routine, spoken=True)
                return wish
            self._start(
                device, lambda: self._good_night_or_wish(device, sentence, routine, language)
            )
            started = True
            return ""
        finally:
            if claimed and not started:
                self._claimed.discard(device)

    # ---------- service ----------

    async def async_preview(self, call: ServiceCall) -> ServiceResponse:
        """What the routine would say now (as the intent would); nothing is spoken or saved."""
        routine = await self._build(None, False, preview=True)
        r = routine or Routine("", "", False)
        return {"text": r.text, "context": r.context, "ask": r.ask}


def async_register_services(hass: HomeAssistant) -> None:
    async def preview(call: ServiceCall) -> ServiceResponse:
        routine: GoodNightModule = running_instance(hass, "good_night")
        return await routine.async_preview(call)

    async def good_night(call: ServiceCall) -> ServiceResponse:
        routine: GoodNightModule = running_instance(hass, "good_night")
        speech = await routine.good_night(
            call.data.get("device_id"), "", call.data.get("language") or hass.config.language
        )
        return {"speech": speech}

    register_service(hass, "good_night_preview", preview, response=SupportsResponse.ONLY)
    register_service(
        hass,
        "good_night",
        good_night,
        vol.Schema(
            {vol.Optional("device_id"): satellite_device, vol.Optional("language"): cv.string}
        ),
        SupportsResponse.OPTIONAL,
    )
