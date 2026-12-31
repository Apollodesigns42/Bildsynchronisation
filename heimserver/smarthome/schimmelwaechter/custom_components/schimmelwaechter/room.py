"""Schimmelrisiko je Raum: Feuchte an der kältesten Wandstelle, kritische Stunden, Lüften."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import CALLBACK_TYPE, Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.helpers.event import (
    async_call_later,
    async_track_state_change_event,
    async_track_time_interval,
)
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from . import physics
from .const import (
    CONDENSATION_RH,
    CONF_FRSI,
    CONF_HUMIDITY,
    CONF_OUTDOOR_HUMIDITY,
    CONF_OUTDOOR_TEMP,
    CONF_TEMP,
    CONF_WINDOWS,
    CRITICAL_RH,
    DEFAULT_FRSI,
    DOMAIN,
    EFFECT_DELAY_S,
    HISTORY_DAYS,
    MAX_GAP_S,
    RISK_HIGH_H,
    RISK_RAISED_H,
    SUBENTRY_TYPE,
    WEAK_EFFECT_G,
)

GERING, ERHOEHT, HOCH = "gering", "erhoeht", "hoch"


def _float(hass: HomeAssistant, entity: str | None) -> float | None:
    state = hass.states.get(entity) if entity else None
    if state is None or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN, ""):
        return None
    try:
        return float(state.state)
    except ValueError:
        return None


def _empty_room() -> dict[str, Any]:
    return {
        "crit_secs": 0.0, "rh_int": 0.0, "rh_secs": 0.0, "max_wall": None,
        "vents": 0, "vent_secs": 0.0, "open_since": None, "ah_open": None,
        "last_effect": None, "last_vent": None, "history": [],
    }


class Room:
    def __init__(self, manager: Manager, sid: str, name: str, data: dict[str, Any]) -> None:
        self.manager = manager
        self.hass = manager.hass
        self.sid = sid
        self.name = name
        self.temp_entity: str = data[CONF_TEMP]
        self.humidity_entity: str = data[CONF_HUMIDITY]
        self.windows: list[str] = list(data.get(CONF_WINDOWS) or [])
        self.frsi: float = float(data.get(CONF_FRSI, DEFAULT_FRSI))
        self.state: dict[str, Any] = _empty_room()
        self._last_ts: float | None = None
        self._last_crit: bool | None = None
        self._last_rh: float | None = None
        self._effect_unsub: CALLBACK_TYPE | None = None

    # ------------------------------------------------------------ Messwerte
    def inside(self) -> tuple[float | None, float | None]:
        return _float(self.hass, self.temp_entity), _float(self.hass, self.humidity_entity)

    def wall_temp(self) -> float | None:
        t_in, _ = self.inside()
        t_out = self.manager.outdoor_temp()
        if t_in is None or t_out is None:
            return None
        # Ist es draußen wärmer als drinnen, ist die Wand nicht kälter als der Raum.
        return round(physics.surface_temp(t_in, min(t_out, t_in), self.frsi), 1)

    def wall_rh(self) -> float | None:
        t_in, rh = self.inside()
        wall = self.wall_temp()
        if t_in is None or rh is None or wall is None:
            return None
        return round(physics.rh_at(t_in, rh, wall), 1)

    def dew_point(self) -> float | None:
        t_in, rh = self.inside()
        return None if t_in is None or rh is None else round(physics.dew_point(t_in, rh), 1)

    def absolute(self) -> float | None:
        t_in, rh = self.inside()
        return None if t_in is None or rh is None else round(physics.absolute_g_m3(t_in, rh), 2)

    def window_open(self) -> bool | None:
        states = [self.hass.states.get(w) for w in self.windows]
        known = [s for s in states if s is not None and s.state in ("on", "off")]
        if not known:
            return None
        return any(s.state == "on" for s in known)

    # --------------------------------------------------------- Zeitintegral
    @callback
    def accumulate(self, ts: float) -> None:
        """Seit der letzten Messung verstrichene Zeit dem letzten Zustand zurechnen."""
        if self._last_ts is not None:
            secs = ts - self._last_ts
            if 0 < secs <= MAX_GAP_S:
                if self._last_crit:
                    self.state["crit_secs"] += secs
                if self._last_rh is not None:
                    self.state["rh_int"] += self._last_rh * secs
                    self.state["rh_secs"] += secs
                if self.state["open_since"] is not None:
                    self.state["vent_secs"] += secs
        self._last_ts = ts
        wall = self.wall_rh()
        self._last_crit = None if wall is None else wall >= CRITICAL_RH
        self._last_rh = self.inside()[1]
        if wall is not None and (self.state["max_wall"] is None or wall > self.state["max_wall"]):
            self.state["max_wall"] = wall

    @callback
    def update_window(self, ts: float) -> None:
        is_open = self.window_open()
        if is_open is None:
            return
        st = self.state
        if is_open and st["open_since"] is None:
            st["open_since"] = ts
            st["vents"] += 1
            st["ah_open"] = self.absolute()
            if self._effect_unsub:
                self._effect_unsub()
                self._effect_unsub = None
        elif not is_open and st["open_since"] is not None:
            st["last_vent"] = {"start": st["open_since"], "min": round((ts - st["open_since"]) / 60, 1)}
            st["open_since"] = None
            if st["ah_open"] is not None:
                self._effect_unsub = async_call_later(self.hass, EFFECT_DELAY_S, self._measure_effect)

    @callback
    def _measure_effect(self, _now: datetime) -> None:
        self._effect_unsub = None
        now_abs = self.absolute()
        if now_abs is not None and self.state["ah_open"] is not None:
            self.state["last_effect"] = round(self.state["ah_open"] - now_abs, 2)
        self.manager.notify()
        self.manager.save()

    # ------------------------------------------------------------- Tagesende
    def crit_hours_today(self) -> float:
        return round(self.state["crit_secs"] / 3600, 1)

    @callback
    def finish_day(self, day: str) -> None:
        st = self.state
        entry = {
            "datum": day,
            "krit_h": self.crit_hours_today(),
            "rh_mittel": round(st["rh_int"] / st["rh_secs"], 1) if st["rh_secs"] else None,
            "wand_max": st["max_wall"],
            "lueftungen": st["vents"],
            "lueft_min": round(st["vent_secs"] / 60, 1),
        }
        st["history"].append(entry)
        del st["history"][:-HISTORY_DAYS]
        st.update(crit_secs=0.0, rh_int=0.0, rh_secs=0.0, max_wall=None, vents=0, vent_secs=0.0)
        if st["open_since"] is not None:
            st["vents"] = 1  # Fenster ist über Mitternacht offen

    def recent(self, days: int) -> list[dict[str, Any]]:
        return self.state["history"][-days:]

    def mean_crit_7d(self) -> float | None:
        days = self.recent(7)
        if not days:
            return None
        return round(sum(d["krit_h"] for d in days) / len(days), 1)

    def risk(self) -> str | None:
        wall = self.wall_rh()
        days = self.recent(7)
        today = self.crit_hours_today()
        if wall is None and not days:
            return None
        bad_days = sum(1 for d in days if d["krit_h"] >= RISK_HIGH_H)
        mean = self.mean_crit_7d() or 0.0
        if mean >= RISK_HIGH_H or bad_days >= 3:
            return HOCH
        if (mean >= RISK_RAISED_H or today >= RISK_HIGH_H
                or any(d["krit_h"] >= RISK_HIGH_H for d in days[-3:])):
            return ERHOEHT
        return GERING

    def hints(self) -> list[str]:
        hints: list[str] = []
        wall, risk = self.wall_rh(), self.risk()
        t_in, rh = self.inside()
        st = self.state
        if wall is not None and wall >= CONDENSATION_RH:
            hints.append("An der kältesten Wandstelle bildet sich gerade Tauwasser – jetzt stoßlüften.")
        elif wall is not None and wall >= CRITICAL_RH and not self.window_open():
            hints.append(f"Feuchte an der kältesten Wandstelle {wall:.0f} % – jetzt 5–10 min stoßlüften.")
        if risk == HOCH:
            hints.append("Seit Tagen kritisch: öfter stoßlüften, Möbel 5–10 cm von Außenwänden abrücken, "
                         "Ecken auf Stockflecken prüfen.")
        if (self.windows and st["vents"] == 0 and dt_util.now().hour >= 12
                and rh is not None and rh > 55):
            hints.append("Heute noch nicht gelüftet.")
        effect = st["last_effect"]
        if effect is not None and effect < WEAK_EFFECT_G and rh is not None and rh > 55:
            hints.append("Das letzte Lüften brachte wenig Feuchte raus – länger oder mit Durchzug lüften.")
        if t_in is not None and t_in < 16 and rh is not None and rh > 55:
            hints.append("Raum unter 16 °C: Tür zu wärmeren Räumen geschlossen halten, sonst schlägt sich "
                         "deren Feuchte hier nieder.")
        return hints

    def attributes(self) -> dict[str, Any]:
        st = self.state
        last = st["last_vent"]
        last_start = (dt_util.as_local(dt_util.utc_from_timestamp(last["start"])).isoformat()
                      if last else None)
        return {
            "feuchte_wand": self.wall_rh(),
            "wandtemperatur": self.wall_temp(),
            "taupunkt": self.dew_point(),
            "kritische_stunden_heute": self.crit_hours_today(),
            "kritische_stunden_7_tage": self.mean_crit_7d(),
            "lueftungen_heute": st["vents"] if self.windows else None,
            "letztes_lueften": last_start,
            "letzte_lueftdauer_min": last["min"] if last else None,
            "letzte_wirkung_g_m3": st["last_effect"],
            "hinweise": self.hints(),
            "verlauf": list(reversed(self.recent(14))),
        }


class Manager:
    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self.outdoor_temp_entity: str = entry.options[CONF_OUTDOOR_TEMP]
        self.outdoor_humidity_entity: str | None = entry.options.get(CONF_OUTDOOR_HUMIDITY) or None
        self.rooms: dict[str, Room] = {
            sid: Room(self, sid, sub.title, dict(sub.data))
            for sid, sub in entry.subentries.items() if sub.subentry_type == SUBENTRY_TYPE
        }
        self._store: Store[dict[str, Any]] = Store(hass, 1, f"{DOMAIN}.{entry.entry_id}")
        self._listeners: list[Callable[[], None]] = []
        self._unsubs: list[CALLBACK_TYPE] = []
        self.day: str = dt_util.now().date().isoformat()

    def outdoor_temp(self) -> float | None:
        return _float(self.hass, self.outdoor_temp_entity)

    def outdoor_absolute(self) -> float | None:
        t, rh = self.outdoor_temp(), _float(self.hass, self.outdoor_humidity_entity)
        return None if t is None or rh is None else round(physics.absolute_g_m3(t, rh), 2)

    def outdoor_at_20(self) -> float | None:
        t, rh = self.outdoor_temp(), _float(self.hass, self.outdoor_humidity_entity)
        return None if t is None or rh is None else round(physics.rh_at(t, rh, 20.0), 0)

    async def async_load(self) -> None:
        stored = await self._store.async_load() or {}
        self.day = stored.get("day") or self.day
        for sid, room in self.rooms.items():
            room.state = {**_empty_room(), **(stored.get("rooms") or {}).get(sid, {})}
            # Unbekannt, was während des Neustarts mit dem Fenster war.
            room.state["open_since"] = None

    @callback
    def async_start(self) -> None:
        watched = [self.outdoor_temp_entity]
        if self.outdoor_humidity_entity:
            watched.append(self.outdoor_humidity_entity)
        for room in self.rooms.values():
            watched += [room.temp_entity, room.humidity_entity, *room.windows]
        self._unsubs.append(async_track_state_change_event(self.hass, watched, self._on_change))
        self._unsubs.append(async_track_time_interval(self.hass, self._on_tick, timedelta(minutes=1)))
        now = dt_util.now()
        self._rollover(now)
        for room in self.rooms.values():
            room.accumulate(now.timestamp())
            room.update_window(now.timestamp())

    async def async_stop(self) -> None:
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        ts = dt_util.now().timestamp()
        for room in self.rooms.values():
            room.accumulate(ts)
            if room._effect_unsub:
                room._effect_unsub()
        await self._store.async_save(self._data())

    def _data(self) -> dict[str, Any]:
        return {"day": self.day, "rooms": {sid: r.state for sid, r in self.rooms.items()}}

    @callback
    def save(self) -> None:
        self._store.async_delay_save(self._data, 60)

    @callback
    def add_listener(self, update: Callable[[], None]) -> Callable[[], None]:
        self._listeners.append(update)
        return lambda: self._listeners.remove(update)

    @callback
    def notify(self) -> None:
        for update in list(self._listeners):
            update()

    @callback
    def _rollover(self, now: datetime) -> None:
        now = dt_util.as_local(now)
        today = now.date().isoformat()
        if today == self.day:
            return
        midnight = dt_util.start_of_local_day(now).timestamp()
        for room in self.rooms.values():
            room.accumulate(midnight)
            room.finish_day(self.day)
        self.day = today

    @callback
    def _on_change(self, event: Event[EventStateChangedData]) -> None:
        now = dt_util.now()
        self._rollover(now)
        ts = now.timestamp()
        for room in self.rooms.values():
            room.accumulate(ts)
            room.update_window(ts)
        self.notify()
        self.save()

    @callback
    def _on_tick(self, now: datetime) -> None:
        # Home Assistant übergibt UTC – der Tageswechsel braucht Ortszeit.
        now = dt_util.as_local(now)
        self._rollover(now)
        for room in self.rooms.values():
            room.accumulate(now.timestamp())
        self.notify()
        self.save()
