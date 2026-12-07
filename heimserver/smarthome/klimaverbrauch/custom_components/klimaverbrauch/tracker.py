"""Zählt den Verbrauch der Klimaanlagen und die Gradtage mit."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.helpers.event import (
    async_track_state_change_event,
    async_track_time_change,
    async_track_time_interval,
)
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import (
    CONF_COOL_BASE,
    CONF_CURRENT,
    CONF_ENERGY,
    CONF_HEAT_BASE,
    CONF_OUTDOOR,
    CONF_POWER_FACTOR,
    CONF_PRICE,
    CONF_VOLTAGE,
    DEFAULT_COOL_BASE,
    DEFAULT_HEAT_BASE,
    DEFAULT_POWER_FACTOR,
    DEFAULT_PRICE,
    DEFAULT_VOLTAGE,
    DOMAIN,
    FACTOR_DAYS,
    HISTORY_DAYS,
    MAX_STEP_KWH,
    MIN_DEGREE_DAYS,
    SUBENTRY_TYPE,
)

STORAGE_VERSION = 1
SAVE_DELAY = 60
# Längere Lücken (z. B. Neustart, Sensor offline) werden nicht hochgerechnet.
MAX_GAP = timedelta(hours=3)
DAY_SECONDS = 86400.0


def _float(state: Any) -> float | None:
    if state is None or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN, ""):
        return None
    try:
        return float(state.state)
    except (TypeError, ValueError):
        return None


def _empty_unit() -> dict[str, Any]:
    return {"last": None, "day": 0.0, "month": 0.0, "year": 0.0, "yesterday": None}


def _empty_outdoor() -> dict[str, Any]:
    return {"int": 0.0, "secs": 0.0, "hdd": 0.0, "cdd": 0.0, "last_t": None, "last_ts": None}


class Tracker:
    """Ein Tracker pro Konfigurationseintrag."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        opts = entry.options
        self.outdoor_entity: str | None = opts.get(CONF_OUTDOOR) or None
        self.price: float = float(opts.get(CONF_PRICE, DEFAULT_PRICE) or 0)
        self.heat_base: float = float(opts.get(CONF_HEAT_BASE, DEFAULT_HEAT_BASE))
        self.cool_base: float = float(opts.get(CONF_COOL_BASE, DEFAULT_COOL_BASE))
        self.voltage: float = float(opts.get(CONF_VOLTAGE, DEFAULT_VOLTAGE))
        self.power_factor: float = float(opts.get(CONF_POWER_FACTOR, DEFAULT_POWER_FACTOR))

        self.units: dict[str, dict[str, Any]] = {
            sid: {
                "name": sub.title,
                "energy": sub.data[CONF_ENERGY],
                "current": sub.data.get(CONF_CURRENT) or None,
            }
            for sid, sub in entry.subentries.items()
            if sub.subentry_type == SUBENTRY_TYPE
        }

        self._store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}"
        )
        self.data: dict[str, Any] = {}
        self._listeners: list[Callable[[], None]] = []
        self._unsubs: list[Callable[[], None]] = []

    # ------------------------------------------------------------------ Laden

    async def async_load(self) -> None:
        stored = await self._store.async_load() or {}
        now = dt_util.now()
        self.data = {
            "day": stored.get("day") or now.date().isoformat(),
            "month": stored.get("month") or now.strftime("%Y-%m"),
            "year": stored.get("year") or now.strftime("%Y"),
            "units": stored.get("units") or {},
            "outdoor": stored.get("outdoor") or _empty_outdoor(),
            "history": stored.get("history") or [],
        }
        # Nur die aktuell konfigurierten Anlagen behalten.
        self.data["units"] = {
            sid: {**_empty_unit(), **self.data["units"].get(sid, {})} for sid in self.units
        }
        # Nach einem Neustart keine Lücke hochrechnen.
        self.data["outdoor"]["last_ts"] = None
        self._rollover(now)

    @callback
    def async_start(self) -> None:
        for sid, unit in self.units.items():
            self._unsubs.append(
                async_track_state_change_event(
                    self.hass, [unit["energy"]], self._energy_handler(sid)
                )
            )
            # Startwert übernehmen, ohne ihn als Verbrauch zu zählen.
            value = _float(self.hass.states.get(unit["energy"]))
            if value is not None and self.data["units"][sid]["last"] is None:
                self.data["units"][sid]["last"] = value

        currents = [u["current"] for u in self.units.values() if u["current"]]
        if currents:
            self._unsubs.append(
                async_track_state_change_event(self.hass, currents, self._on_current)
            )
        if self.outdoor_entity:
            self._unsubs.append(
                async_track_state_change_event(
                    self.hass, [self.outdoor_entity], self._on_outdoor
                )
            )
            self._take_outdoor(dt_util.now(), _float(self.hass.states.get(self.outdoor_entity)))

        self._unsubs.append(
            async_track_time_change(self.hass, self._on_midnight, hour=0, minute=0, second=0)
        )
        self._unsubs.append(
            async_track_time_interval(self.hass, self._on_tick, timedelta(minutes=5))
        )

    async def async_stop(self) -> None:
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        self._accumulate_outdoor(dt_util.now())
        await self._store.async_save(self.data)

    # ------------------------------------------------------------ Listener

    @callback
    def add_listener(self, update: Callable[[], None]) -> Callable[[], None]:
        self._listeners.append(update)

        def remove() -> None:
            self._listeners.remove(update)

        return remove

    @callback
    def _notify(self) -> None:
        for update in list(self._listeners):
            update()

    @callback
    def _save(self) -> None:
        self._store.async_delay_save(lambda: self.data, SAVE_DELAY)

    # ------------------------------------------------------------- Energie

    def _energy_handler(self, sid: str) -> Callable[[Event[EventStateChangedData]], None]:
        @callback
        def handle(event: Event[EventStateChangedData]) -> None:
            self._rollover(dt_util.now())
            self._take_energy(sid, _float(event.data["new_state"]))
            self._notify()
            self._save()

        return handle

    @callback
    def _take_energy(self, sid: str, value: float | None) -> None:
        if value is None:
            return
        unit = self.data["units"][sid]
        last = unit["last"]
        unit["last"] = value
        if last is None or value < last:
            # Erster Wert oder Zähler zurückgesetzt: nur neu aufsetzen.
            return
        delta = value - last
        if delta <= 0 or delta > MAX_STEP_KWH:
            return
        unit["day"] += delta
        unit["month"] += delta
        unit["year"] += delta

    # -------------------------------------------------------------- Leistung

    @callback
    def _on_current(self, event: Event[EventStateChangedData]) -> None:
        self._notify()

    def power(self, sid: str) -> float | None:
        entity = self.units[sid]["current"]
        if not entity:
            return None
        amps = _float(self.hass.states.get(entity))
        if amps is None:
            return None
        return max(0.0, amps * self.voltage * self.power_factor)

    def total_power(self) -> float | None:
        values = [self.power(sid) for sid in self.units if self.units[sid]["current"]]
        values = [v for v in values if v is not None]
        return sum(values) if values else None

    @property
    def has_power(self) -> bool:
        return any(u["current"] for u in self.units.values())

    # ---------------------------------------------------------- Außentemperatur

    @callback
    def _on_outdoor(self, event: Event[EventStateChangedData]) -> None:
        now = dt_util.now()
        self._rollover(now)
        self._take_outdoor(now, _float(event.data["new_state"]))
        self._notify()
        self._save()

    @callback
    def _take_outdoor(self, now: datetime, temp: float | None) -> None:
        self._accumulate_outdoor(now)
        out = self.data["outdoor"]
        out["last_t"] = temp
        out["last_ts"] = now.timestamp() if temp is not None else None

    @callback
    def _accumulate_outdoor(self, now: datetime) -> None:
        out = self.data["outdoor"]
        if out["last_t"] is None or out["last_ts"] is None:
            return
        secs = now.timestamp() - out["last_ts"]
        out["last_ts"] = now.timestamp()
        if secs <= 0 or secs > MAX_GAP.total_seconds():
            return
        temp = out["last_t"]
        out["int"] += temp * secs
        out["secs"] += secs
        out["hdd"] += max(0.0, self.heat_base - temp) * secs
        out["cdd"] += max(0.0, temp - self.cool_base) * secs

    @callback
    def _on_tick(self, now: datetime) -> None:
        self._rollover(now)
        self._accumulate_outdoor(now)
        self._notify()
        self._save()

    @callback
    def _on_midnight(self, now: datetime) -> None:
        self._accumulate_outdoor(now)
        self._rollover(now)
        self._notify()
        self._save()

    # ------------------------------------------------------------ Tageswechsel

    @callback
    def _rollover(self, now: datetime) -> None:
        today = now.date().isoformat()
        if self.data["day"] == today:
            return
        self._finish_day()
        self.data["day"] = today
        for unit in self.data["units"].values():
            unit["day"] = 0.0
        month, year = now.strftime("%Y-%m"), now.strftime("%Y")
        if self.data["month"] != month:
            self.data["month"] = month
            for unit in self.data["units"].values():
                unit["month"] = 0.0
        if self.data["year"] != year:
            self.data["year"] = year
            for unit in self.data["units"].values():
                unit["year"] = 0.0
        out = self.data["outdoor"]
        out.update(int=0.0, secs=0.0, hdd=0.0, cdd=0.0)

    @callback
    def _finish_day(self) -> None:
        units = self.data["units"]
        for unit in units.values():
            unit["yesterday"] = round(unit["day"], 3)
        entry: dict[str, Any] = {
            "datum": self.data["day"],
            "kwh": round(sum(u["day"] for u in units.values()), 3),
            "anlagen": {
                self.units[sid]["name"]: round(u["day"], 3) for sid, u in units.items()
            },
        }
        out = self.data["outdoor"]
        if out["secs"] > 0:
            entry["temp"] = round(out["int"] / out["secs"], 1)
            entry["heizgradtage"] = round(out["hdd"] / DAY_SECONDS, 2)
            entry["kuehlgradtage"] = round(out["cdd"] / DAY_SECONDS, 2)
            # Nur ganze Tage für den Faktor verwenden.
            entry["vollstaendig"] = out["secs"] > 0.8 * DAY_SECONDS
        history = self.data["history"]
        history.append(entry)
        del history[:-HISTORY_DAYS]

    # ------------------------------------------------------------- Auswertung

    def energy(self, sid: str | None, period: str) -> float:
        units = self.data["units"]
        if sid is not None:
            return round(units[sid][period], 3)
        return round(sum(u[period] for u in units.values()), 3)

    def yesterday(self, sid: str | None) -> float | None:
        units = self.data["units"]
        if sid is not None:
            return units[sid]["yesterday"]
        values = [u["yesterday"] for u in units.values() if u["yesterday"] is not None]
        return round(sum(values), 3) if values else None

    def cost(self, kwh: float) -> float | None:
        return round(kwh * self.price, 2) if self.price > 0 else None

    def outdoor_mean(self) -> float | None:
        out = self.data["outdoor"]
        if out["secs"] <= 0:
            return None
        return round(out["int"] / out["secs"], 1)

    def degree_days(self, kind: str) -> float | None:
        out = self.data["outdoor"]
        if out["secs"] <= 0:
            return None
        return round(out[kind] / DAY_SECONDS, 2)

    def factor(self) -> tuple[float | None, int]:
        """kWh je Gradtag (Heizen + Kühlen) über die letzten vollständigen Tage."""
        days = [
            d
            for d in self.data["history"][-FACTOR_DAYS:]
            if d.get("vollstaendig")
            and d.get("heizgradtage", 0) + d.get("kuehlgradtage", 0) >= MIN_DEGREE_DAYS
        ]
        degree_days = sum(d["heizgradtage"] + d["kuehlgradtage"] for d in days)
        if not days or degree_days <= 0:
            return None, len(days)
        return round(sum(d["kwh"] for d in days) / degree_days, 2), len(days)

    def recent_days(self, count: int = 14) -> list[dict[str, Any]]:
        return [
            {k: v for k, v in d.items() if k != "vollstaendig"}
            for d in reversed(self.data["history"][-count:])
        ]
