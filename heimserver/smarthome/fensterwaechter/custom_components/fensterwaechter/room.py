"""Erkennt offene Fenster je Raum und pausiert Heizung bzw. Klimaanlage."""

from __future__ import annotations

import logging
import time
from collections import deque
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

from homeassistant.components.climate import ATTR_HVAC_MODE, HVACMode
from homeassistant.config_entries import ConfigEntry, ConfigSubentry
from homeassistant.const import ATTR_ENTITY_ID, ATTR_TEMPERATURE, STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.helpers.event import async_track_state_change_event, async_track_time_interval
from homeassistant.helpers.storage import Store

from .const import (
    CONF_CLIMATES,
    CONF_CLOSE_DELAY,
    CONF_DROP,
    CONF_DROP_MINUTES,
    CONF_MAX_PAUSE,
    CONF_OPEN_DELAY,
    CONF_TEMPERATURE,
    CONF_USE_TEMPERATURE,
    CONF_WINDOWS,
    COOLDOWN_MINUTES,
    DEFAULT_CLOSE_DELAY,
    DEFAULT_DROP,
    DEFAULT_DROP_MINUTES,
    DEFAULT_MAX_PAUSE,
    DEFAULT_OPEN_DELAY,
    DOMAIN,
    EVENT,
    RISE_TO_CLOSE,
)

_LOGGER = logging.getLogger(__name__)
BAD = (STATE_UNAVAILABLE, STATE_UNKNOWN, "")


def _float(state: Any) -> float | None:
    if state is None or state.state in BAD:
        return None
    try:
        return float(state.state)
    except (TypeError, ValueError):
        return None


class Room:
    """Ein Raum mit Fensterkontakten, Temperatur und Klimageräten."""

    def __init__(self, hass: HomeAssistant, manager: Manager, sid: str, sub: ConfigSubentry) -> None:
        self.hass = hass
        self.manager = manager
        self.sid = sid
        self.name = sub.title
        self.windows: list[str] = list(sub.data.get(CONF_WINDOWS) or [])
        self.temperature: str | None = sub.data.get(CONF_TEMPERATURE) or None
        self.climates: list[str] = list(sub.data.get(CONF_CLIMATES) or [])
        self.use_temperature: bool = bool(sub.data.get(CONF_USE_TEMPERATURE, not self.windows))
        self.samples: deque[tuple[float, float]] = deque(maxlen=200)
        self.contact_open_since: float | None = None
        self.contact_closed_since: float | None = None
        self.cooldown_until: float = 0.0

    # Zustand liegt in manager.data["rooms"][sid], damit er Neustarts übersteht
    @property
    def state(self) -> dict[str, Any]:
        return self.manager.data["rooms"].setdefault(
            self.sid,
            {"enabled": True, "open": False, "source": None, "since": None, "paused": {},
             "min_temp": None, "count": 0, "last": None},
        )

    @property
    def enabled(self) -> bool:
        return self.state["enabled"]

    # ------------------------------------------------------------ Kontakte

    def contact_open(self) -> bool:
        return any(
            (s := self.hass.states.get(e)) is not None and s.state == STATE_ON for e in self.windows
        )

    def heating_active(self) -> bool:
        """Läuft im Raum gerade ein Klimagerät (nicht aus)?"""
        for entity in self.climates:
            state = self.hass.states.get(entity)
            if state is not None and state.state not in BAD and state.state != HVACMode.OFF:
                return True
        return False

    # -------------------------------------------------------------- Ablauf

    @callback
    def evaluate(self, now: float | None = None) -> None:
        now = now or time.time()
        st = self.state
        opts = self.manager.opts

        # Fensterkontakte
        if self.windows:
            if self.contact_open():
                self.contact_closed_since = None
                self.contact_open_since = self.contact_open_since or now
                if not st["open"] and now - self.contact_open_since >= opts[CONF_OPEN_DELAY]:
                    self._open("Fensterkontakt", now)
            else:
                self.contact_open_since = None
                self.contact_closed_since = self.contact_closed_since or now
                if (st["open"] and st["source"] == "Fensterkontakt"
                        and now - self.contact_closed_since >= opts[CONF_CLOSE_DELAY]):
                    self._close("Fenster geschlossen", now)

        # Temperatursturz
        temp = _float(self.hass.states.get(self.temperature)) if self.temperature else None
        if temp is not None:
            if not self.samples or self.samples[-1][1] != temp or now - self.samples[-1][0] > 60:
                self.samples.append((now, temp))
            window = opts[CONF_DROP_MINUTES] * 60
            recent = [t for ts, t in self.samples if now - ts <= window]
            if (self.use_temperature and not st["open"] and recent and now >= self.cooldown_until
                    and max(recent) - temp >= opts[CONF_DROP] and self.heating_active()):
                self._open(f"Temperatursturz {max(recent) - temp:.1f} K", now)
            if st["open"] and st["source"] != "Fensterkontakt":
                st["min_temp"] = temp if st["min_temp"] is None else min(st["min_temp"], temp)
                if temp - st["min_temp"] >= RISE_TO_CLOSE:
                    self._close("Temperatur steigt wieder", now)

        # Höchstdauer bei Temperatur-Erkennung
        if (st["open"] and st["source"] != "Fensterkontakt" and st["since"]
                and now - st["since"] >= opts[CONF_MAX_PAUSE] * 60):
            self._close("Höchstdauer erreicht", now)

    def _open(self, source: str, now: float) -> None:
        st = self.state
        st.update(open=True, source=source, since=now, min_temp=None)
        st["count"] += 1
        if self.enabled:
            self.hass.async_create_task(self._pause())
        self._fire("geoeffnet", source)
        self.manager.changed()

    def _close(self, reason: str, now: float) -> None:
        st = self.state
        duration = round((now - st["since"]) / 60, 1) if st["since"] else None
        st.update(open=False, source=None, since=None, min_temp=None,
                  last={"erkannt_durch": st["source"], "dauer_min": duration, "ende": reason})
        self.cooldown_until = now + COOLDOWN_MINUTES * 60
        self.samples.clear()
        self.hass.async_create_task(self._resume())
        self._fire("geschlossen", reason)
        self.manager.changed()

    def _fire(self, kind: str, detail: str) -> None:
        self.hass.bus.async_fire(EVENT, {"raum": self.name, "ereignis": kind, "grund": detail,
                                         "geraete": self.climates})

    # ------------------------------------------------ Pausieren/Fortsetzen

    async def _pause(self) -> None:
        paused = self.state["paused"]
        for entity in self.climates:
            state = self.hass.states.get(entity)
            if state is None or state.state in BAD or state.state == HVACMode.OFF or entity in paused:
                continue
            paused[entity] = {
                "hvac_mode": state.state,
                "temperature": state.attributes.get(ATTR_TEMPERATURE),
            }
            try:
                await self.hass.services.async_call(
                    "climate", "set_hvac_mode",
                    {ATTR_ENTITY_ID: entity, ATTR_HVAC_MODE: HVACMode.OFF}, blocking=True,
                )
            except Exception:  # noqa: BLE001
                _LOGGER.warning("%s konnte nicht ausgeschaltet werden", entity, exc_info=True)
        self.manager.changed()

    async def _resume(self) -> None:
        paused = self.state["paused"]
        for entity, saved in list(paused.items()):
            state = self.hass.states.get(entity)
            # Hat jemand das Gerät inzwischen selbst eingeschaltet, nichts überschreiben.
            if state is not None and state.state not in BAD and state.state != HVACMode.OFF:
                paused.pop(entity, None)
                continue
            try:
                await self.hass.services.async_call(
                    "climate", "set_hvac_mode",
                    {ATTR_ENTITY_ID: entity, ATTR_HVAC_MODE: saved["hvac_mode"]}, blocking=True,
                )
                if saved.get("temperature") is not None and saved["hvac_mode"] in (
                    HVACMode.HEAT, HVACMode.COOL, HVACMode.DRY
                ):
                    await self.hass.services.async_call(
                        "climate", "set_temperature",
                        {ATTR_ENTITY_ID: entity, ATTR_TEMPERATURE: saved["temperature"]}, blocking=True,
                    )
                paused.pop(entity, None)
            except Exception:  # noqa: BLE001
                _LOGGER.warning("%s konnte nicht wieder eingeschaltet werden", entity, exc_info=True)
        self.manager.changed()

    async def async_set_enabled(self, enabled: bool) -> None:
        self.state["enabled"] = enabled
        if not enabled:
            await self._resume()
        elif self.state["open"]:
            await self._pause()
        self.manager.changed()

    def attributes(self) -> dict[str, Any]:
        st = self.state
        since = st["since"]
        return {
            "quelle": st["source"],
            "offen_seit_min": round((time.time() - since) / 60, 1) if since else None,
            "pausierte_geraete": list(st["paused"]),
            "erkennungen_gesamt": st["count"],
            "letzte_erkennung": st["last"],
            "fensterkontakte": self.windows,
            "temperatur_erkennung": self.use_temperature and bool(self.temperature),
            "geraete": self.climates,
        }


class Manager:
    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        o = entry.options
        self.opts = {
            CONF_OPEN_DELAY: float(o.get(CONF_OPEN_DELAY, DEFAULT_OPEN_DELAY)),
            CONF_CLOSE_DELAY: float(o.get(CONF_CLOSE_DELAY, DEFAULT_CLOSE_DELAY)),
            CONF_DROP: float(o.get(CONF_DROP, DEFAULT_DROP)),
            CONF_DROP_MINUTES: float(o.get(CONF_DROP_MINUTES, DEFAULT_DROP_MINUTES)),
            CONF_MAX_PAUSE: float(o.get(CONF_MAX_PAUSE, DEFAULT_MAX_PAUSE)),
        }
        self._store: Store[dict[str, Any]] = Store(hass, 1, f"{DOMAIN}.{entry.entry_id}")
        self.data: dict[str, Any] = {"rooms": {}}
        self.rooms: dict[str, Room] = {}
        self.entry = entry
        self._listeners: list[Callable[[], None]] = []
        self._unsubs: list[Callable[[], None]] = []

    async def async_load(self) -> None:
        self.data = await self._store.async_load() or {"rooms": {}}
        self.rooms = {
            sid: Room(self.hass, self, sid, sub)
            for sid, sub in self.entry.subentries.items()
        }
        self.data["rooms"] = {sid: v for sid, v in self.data["rooms"].items() if sid in self.rooms}

    @callback
    def async_start(self) -> None:
        for room in self.rooms.values():
            watched = room.windows + ([room.temperature] if room.temperature else [])
            if watched:
                self._unsubs.append(
                    async_track_state_change_event(self.hass, watched, self._handler(room))
                )
            # Nach einem Neustart: war pausiert, Fenster aber zu → fortsetzen
            st = room.state
            if st["open"] and st["source"] == "Fensterkontakt" and not room.contact_open():
                room._close("nach Neustart geschlossen", time.time())
            elif st["open"] and st["source"] != "Fensterkontakt":
                room._close("nach Neustart fortgesetzt", time.time())
        self._unsubs.append(
            async_track_time_interval(self.hass, self._tick, timedelta(seconds=15))
        )

    def _handler(self, room: Room) -> Callable[[Event[EventStateChangedData]], None]:
        @callback
        def handle(_event: Event[EventStateChangedData]) -> None:
            room.evaluate()

        return handle

    @callback
    def _tick(self, _now: datetime) -> None:
        for room in self.rooms.values():
            room.evaluate()

    async def async_stop(self) -> None:
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        await self._store.async_save(self.data)

    @callback
    def add_listener(self, update: Callable[[], None]) -> Callable[[], None]:
        self._listeners.append(update)
        return lambda: self._listeners.remove(update)

    @callback
    def changed(self) -> None:
        self._store.async_delay_save(lambda: self.data, 5)
        for update in list(self._listeners):
            update()
