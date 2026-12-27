"""Zählt den Verbrauch der Klimaanlagen, die Gradtage und die geschätzte Wärme mit."""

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
    CONF_CLIMATE,
    CONF_COOL_BASE,
    CONF_CURRENT,
    CONF_DEFROST,
    CONF_FEED_IN,
    CONF_GRID,
    CONF_GRID_SIGN,
    CONF_HOUSE,
    CONF_PV,
    CONF_ENERGY,
    CONF_HEAT_BASE,
    CONF_INDOOR_TEMP,
    CONF_MULTISPLIT,
    CONF_OUTDOOR,
    CONF_POWER_FACTOR,
    CONF_PRICE,
    CONF_PUMP,
    CONF_ROOM_TEMP,
    CONF_SYSTEM_CURRENT,
    CONF_SYSTEM_ENERGY,
    CONF_VOLTAGE,
    COP_DELTA_AUSSEN,
    COP_DELTA_INNEN,
    COP_DELTA_KUEHL_AUSSEN,
    COP_DELTA_KUEHL_INNEN,
    COP_GUETEGRAD,
    COP_MAX,
    COP_MIN,
    COMPRESSOR_MIN_AMPS,
    DEFAULT_COOL_BASE,
    DEFAULT_FEED_IN,
    GRID_EXPORT_POSITIVE,
    DEFAULT_HEAT_BASE,
    DEFAULT_INDOOR_TEMP,
    DEFAULT_POWER_FACTOR,
    DEFAULT_PRICE,
    DEFAULT_VOLTAGE,
    DOMAIN,
    FACTOR_DAYS,
    HISTORY_DAYS,
    MAX_STEP_KWH,
    MIN_DEGREE_DAYS,
    SHORT_CYCLE_MIN,
    LONG_FIELDS,
    PUMP_LONG_S,
    PUMP_MAX_PER_HOUR,
    PUMP_MIN_W,
    SUBENTRY_TYPE,
)

STORAGE_VERSION = 1
SAVE_DELAY = 60
# Längere Lücken (z. B. Neustart, Sensor offline) werden nicht hochgerechnet.
MAX_GAP = timedelta(hours=3)
DAY_SECONDS = 86400.0
KELVIN = 273.15
NOT_RUNNING = ("off", STATE_UNAVAILABLE, STATE_UNKNOWN)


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


def _empty_heat() -> dict[str, Any]:
    # Geschätzte abgegebene Wärme/Kälte und der Strom, für den es eine Schätzung gab.
    return {"day": 0.0, "day_el": 0.0, "week": 0.0, "week_el": 0.0,
            "month": 0.0, "month_el": 0.0, "year": 0.0, "year_el": 0.0}


def _empty_pump() -> dict[str, Any]:
    return {"seen": False, "running": False, "start": None, "seg_start": None,
            "runs": 0, "secs": 0.0, "last_len": None, "last_start": None,
            "y_runs": None, "y_secs": None}


def _week_key(when: datetime) -> str:
    year, week, _ = when.isocalendar()
    return f"{year}-W{week:02d}"


def _empty_compressor() -> dict[str, Any]:
    return {
        "seen": False, "running": False, "seg_start": None, "cycle_start": None, "off_since": None,
        "starts": 0, "runtime": 0.0, "short": 0, "last_run": None, "last_pause": None,
        "y_starts": None, "y_runtime": None, "y_short": None,
    }


GESAMT = "gesamt"


def _empty_defrost() -> dict[str, Any]:
    return {"seen": False, "active": False, "start": None, "seg_start": None, "count": 0,
            "secs": 0.0, "last_start": None, "last_len": None, "y_count": None, "y_secs": None}


def _empty_solar() -> dict[str, Any]:
    # Eigenstrom je Zeitraum und der zeitgewichtete Eigenanteil seit der letzten Buchung.
    return {"day": 0.0, "month": 0.0, "year": 0.0, "acc": 0.0, "secs": 0.0,
            "last": None, "last_ts": None}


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
        # Zähler und Betriebsstrom des Außengeräts (Multisplit): ersetzen die Werte der Innengeräte
        self.system_energy: str | None = opts.get(CONF_SYSTEM_ENERGY) or None
        self.system_current: str | None = opts.get(CONF_SYSTEM_CURRENT) or None
        self.multisplit: bool = bool(
            opts.get(CONF_MULTISPLIT, False) or self.system_energy or self.system_current
        )
        self.indoor_temp: float = float(opts.get(CONF_INDOOR_TEMP, DEFAULT_INDOOR_TEMP))
        self.grid_entity: str | None = opts.get(CONF_GRID) or None
        self.defrost_entity: str | None = opts.get(CONF_DEFROST) or None
        self.grid_export_positive: bool = opts.get(CONF_GRID_SIGN) == GRID_EXPORT_POSITIVE
        self.house_entity: str | None = opts.get(CONF_HOUSE) or None
        self.pv_entity: str | None = opts.get(CONF_PV) or None
        self.feed_in: float = float(opts.get(CONF_FEED_IN, DEFAULT_FEED_IN) or 0)

        self.units: dict[str, dict[str, Any]] = {
            sid: {
                "name": sub.title,
                "energy": None if self.system_energy else (sub.data.get(CONF_ENERGY) or None),
                "current": None if self.system_current else (sub.data.get(CONF_CURRENT) or None),
                "climate": sub.data.get(CONF_CLIMATE) or None,
                "room": sub.data.get(CONF_ROOM_TEMP) or None,
                "pump": sub.data.get(CONF_PUMP) or None,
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
            "week": stored.get("week") or _week_key(now),
            "month": stored.get("month") or now.strftime("%Y-%m"),
            "year": stored.get("year") or now.strftime("%Y"),
            "units": stored.get("units") or {},
            "outdoor": stored.get("outdoor") or _empty_outdoor(),
            "heat": {**_empty_heat(), **(stored.get("heat") or {})},
            "counter": float(stored.get("counter") or 0.0),
            "compressor": stored.get("compressor") or {},
            "solar": {**_empty_solar(), **(stored.get("solar") or {})},
            "defrost": {**_empty_defrost(), **(stored.get("defrost") or {})},
            "history": stored.get("history") or [],
            "pumps": stored.get("pumps") or {},
            "since": stored.get("since"),
            "totals": stored.get("totals"),
            "system": {"last": None, "last_running": [], **(stored.get("system") or {})},
        }
        self._pump_starts: dict[str, list[float]] = {}
        if self.data["totals"] is None:
            # Erstmals: Langzeit-Zähler aus dem bisherigen Tagesverlauf bilden.
            self.data["totals"] = {
                f: round(sum(d.get(f, 0) or 0 for d in self.data["history"]
                             if not isinstance(d.get(f), dict)), 3)
                for f in LONG_FIELDS
            }
        if not self.data["since"]:
            history = self.data["history"]
            self.data["since"] = history[0]["datum"] if history else now.date().isoformat()
        self.data["pumps"] = {
            sid: {**_empty_pump(), **self.data["pumps"].get(sid, {})}
            for sid, u in self.units.items() if u["pump"]
        }
        for pump in self.data["pumps"].values():
            pump.update(start=None, seg_start=None)
        if "year_el" not in (stored.get("heat") or {}):
            self._init_heat_periods(now)
        # Nur die aktuell konfigurierten Anlagen behalten.
        self.data["units"] = {
            sid: {**_empty_unit(), **self.data["units"].get(sid, {})} for sid in self.units
        }
        self.data["compressor"] = {
            key: {**_empty_compressor(), **self.data["compressor"].get(key, {})}
            for key in self.compressor_systems()
        }
        # Beim Wechsel zwischen Zähler der Innengeräte und Zähler des Außengeräts neu aufsetzen,
        # damit der unbeobachtete Zeitraum nicht nachträglich gezählt wird.
        if self.system_energy:
            for unit in self.data["units"].values():
                unit["last"] = None
        else:
            self.data["system"]["last"] = None
        # Nach einem Neustart keine Lücke hochrechnen.
        self.data["outdoor"]["last_ts"] = None
        self.data["solar"]["last_ts"] = None
        for comp in self.data["compressor"].values():
            # Was während des Neustarts passierte, ist unbekannt.
            comp.update(seg_start=None, cycle_start=None, off_since=None)
        # Ein über den Neustart laufendes Abtauen nicht als neues zählen.
        self.data["defrost"].update(start=None, seg_start=None)
        self._rollover(now)

    @callback
    def async_start(self) -> None:
        for sid, unit in self.units.items():
            if not unit["energy"]:
                continue
            self._unsubs.append(
                async_track_state_change_event(
                    self.hass, [unit["energy"]], self._energy_handler(sid)
                )
            )
            # Startwert übernehmen, ohne ihn als Verbrauch zu zählen.
            value = _float(self.hass.states.get(unit["energy"]))
            if value is not None and self.data["units"][sid]["last"] is None:
                self.data["units"][sid]["last"] = value
        if self.system_energy:
            self._unsubs.append(
                async_track_state_change_event(
                    self.hass, [self.system_energy], self._on_system_energy
                )
            )
            value = _float(self.hass.states.get(self.system_energy))
            if value is not None and self.data["system"]["last"] is None:
                self.data["system"]["last"] = value

        watched = [u["current"] for u in self.units.values() if u["current"]]
        if self.system_current:
            watched.append(self.system_current)
        watched += [u["climate"] for u in self.units.values() if u["climate"]]
        watched += [u["room"] for u in self.units.values() if u["room"]]
        if self.defrost_entity:
            watched.append(self.defrost_entity)
        watched += [u["pump"] for u in self.units.values() if u["pump"]]
        if watched:
            self._unsubs.append(
                async_track_state_change_event(self.hass, watched, self._on_other)
            )
        now = dt_util.now()
        for comp in self.data["compressor"].values():
            if comp["running"]:
                comp["seg_start"] = now.timestamp()
        self._update_compressors(now)
        defrost = self.data["defrost"]
        if defrost["active"]:
            defrost["seg_start"] = now.timestamp()
        self._update_defrost(now)
        if self.has_solar:
            solar = [e for e in (self.grid_entity, self.house_entity, self.pv_entity) if e]
            self._unsubs.append(
                async_track_state_change_event(self.hass, solar, self._on_solar)
            )
            self._take_solar(now)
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
        now = dt_util.now()
        self._accumulate_outdoor(now)
        for comp in self.data["compressor"].values():
            self._accumulate_compressor(comp, now.timestamp())
        self._accumulate_defrost(now.timestamp())
        for pump in self.data["pumps"].values():
            self._accumulate_pump(pump, now.timestamp())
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

    @callback
    def _on_other(self, event: Event[EventStateChangedData]) -> None:
        now = dt_util.now()
        self._rollover(now)
        changed = self._update_compressors(now)
        changed = self._update_defrost(now) or changed
        changed = self._update_pumps(now) or changed
        if changed:
            self._save()
        self._notify()

    # ------------------------------------------------------- Kondensatpumpen

    def _pump_on(self, sid: str) -> bool | None:
        entity = self.units[sid]["pump"]
        state = self.hass.states.get(entity) if entity else None
        if state is None or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            return None
        if state.state in ("on", "off"):
            return state.state == "on"
        value = _float(state)
        return None if value is None else value > PUMP_MIN_W

    @callback
    def _update_pumps(self, now: datetime) -> bool:
        changed = False
        ts = now.timestamp()
        for sid, pump in self.data["pumps"].items():
            on = self._pump_on(sid)
            if on is None:
                continue
            if not pump["seen"]:
                pump.update(seen=True, running=on, seg_start=ts if on else None)
                changed = True
            elif on and not pump["running"]:
                pump.update(running=True, start=ts, seg_start=ts, last_start=ts)
                pump["runs"] += 1
                starts = self._pump_starts.setdefault(sid, [])
                starts.append(ts)
                del starts[:-200]
                changed = True
            elif not on and pump["running"]:
                self._accumulate_pump(pump, ts)
                if pump["start"] is not None:
                    pump["last_len"] = ts - pump["start"]
                pump.update(running=False, start=None, seg_start=None)
                changed = True
        return changed

    @staticmethod
    def _accumulate_pump(pump: dict[str, Any], ts: float) -> None:
        if pump["running"] and pump["seg_start"] is not None and ts > pump["seg_start"]:
            pump["secs"] += ts - pump["seg_start"]
            pump["seg_start"] = ts

    def pump_hints(self, sid: str) -> list[str]:
        pump = self.data["pumps"].get(sid)
        if not pump:
            return []
        hints = []
        now = dt_util.now().timestamp()
        if pump["running"] and pump["start"] and now - pump["start"] > PUMP_LONG_S:
            hints.append(f"läuft seit {int((now - pump['start']) / 60)} min am Stück")
        recent = [t for t in self._pump_starts.get(sid, []) if now - t < 3600]
        if len(recent) > PUMP_MAX_PER_HOUR:
            hints.append(f"{len(recent)} Läufe in der letzten Stunde")
        return hints

    def pump_attrs(self, sid: str) -> dict[str, Any]:
        pump = self.data["pumps"][sid]
        secs = pump["secs"]
        if pump["running"] and pump["seg_start"] is not None:
            secs += max(0.0, dt_util.now().timestamp() - pump["seg_start"])
        name = self.units[sid]["name"]
        return {
            "laeuft": pump["running"],
            "laufzeit_heute_min": round(secs / 60, 1),
            "letzte_laufdauer_s": round(pump["last_len"]) if pump["last_len"] else None,
            "gestern_laeufe": pump["y_runs"],
            **{f"laeufe_{p}": self.long_sum("pumpen", p, unit=name) for p in ("woche", "monat", "jahr", "gesamt")},
            "hinweise": self.pump_hints(sid),
        }

    # -------------------------------------------------------------- Langzeit

    def _today_value(self, field: str, unit: str | None = None) -> float:
        comps = list(self.data["compressor"].values())
        d = self.data["defrost"]
        pumps = self.data["pumps"]
        if field == "starts":
            return sum(c["starts"] for c in comps)
        if field == "kurztakte":
            return sum(c["short"] for c in comps)
        if field == "laufzeit_h":
            return sum(self._compressor_runtime_s(c) for c in comps) / 3600
        if field == "abtauen":
            return d["count"] if self.has_defrost else 0
        if field == "abtauen_min":
            return self.defrost_minutes() if self.has_defrost else 0
        if field in ("pumpen", "pumpen_min"):
            total = 0.0
            for sid, pump in pumps.items():
                if unit is not None and self.units[sid]["name"] != unit:
                    continue
                if field == "pumpen":
                    total += pump["runs"]
                else:
                    secs = pump["secs"]
                    if pump["running"] and pump["seg_start"] is not None:
                        secs += max(0.0, dt_util.now().timestamp() - pump["seg_start"])
                    total += secs / 60
            return total
        return 0.0

    def long_sum(self, field: str, period: str, unit: str | None = None) -> float:
        """Summe eines Feldes für woche/monat/jahr/gesamt, inklusive heute."""
        today = self._today_value(field, unit)
        if period == "gesamt":
            if unit is not None:
                past = sum((d.get(field) or {}).get(unit, 0) for d in self.data["history"]
                           if isinstance(d.get(field), dict))
                return round(past + today, 2)
            return round(self.data["totals"].get(field, 0) + today, 2)
        now = dt_util.now()
        if period == "woche":
            match = lambda day: _week_key(datetime.fromisoformat(day)) == _week_key(now)
        elif period == "monat":
            match = lambda day: day.startswith(now.strftime("%Y-%m"))
        else:
            match = lambda day: day.startswith(now.strftime("%Y"))
        past = 0.0
        for d in self.data["history"]:
            if not match(d["datum"]):
                continue
            value = d.get(field)
            if isinstance(value, dict):
                value = value.get(unit, 0) if unit is not None else sum(value.values())
            elif unit is not None:
                continue
            past += value or 0
        return round(past + today, 2)

    def long_attrs(self, fields: tuple[str, ...]) -> dict[str, Any]:
        attrs: dict[str, Any] = {"erfasst_seit": self.data["since"]}
        for field in fields:
            for period in ("woche", "monat", "jahr", "gesamt"):
                attrs[f"{field}_{period}"] = self.long_sum(field, period)
        return attrs

    # ---------------------------------------------------------------- Abtauen

    @property
    def has_defrost(self) -> bool:
        return bool(self.defrost_entity) or any(u["climate"] for u in self.units.values())

    def defrosting(self) -> bool | None:
        """Taut das Außengerät gerade ab? Aus Abtau-Sensor oder hvac_action der Klimageräte."""
        known = False
        if self.defrost_entity:
            state = self.hass.states.get(self.defrost_entity)
            if state is not None and state.state in ("on", "off"):
                known = True
                if state.state == "on":
                    return True
        for unit in self.units.values():
            state = self.hass.states.get(unit["climate"]) if unit["climate"] else None
            if state is None or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
                continue
            known = True
            if state.attributes.get("hvac_action") == "defrosting":
                return True
        return False if known else None

    @callback
    def _update_defrost(self, now: datetime) -> bool:
        if not self.has_defrost:
            return False
        active = self.defrosting()
        if active is None:
            return False
        d = self.data["defrost"]
        ts = now.timestamp()
        if not d["seen"]:
            d.update(seen=True, active=active, seg_start=ts if active else None)
            return True
        if active and not d["active"]:
            d.update(active=True, start=ts, seg_start=ts, last_start=ts)
            d["count"] += 1
            return True
        if not active and d["active"]:
            self._accumulate_defrost(ts)
            if d["start"] is not None:
                d["last_len"] = ts - d["start"]
            d.update(active=False, start=None, seg_start=None)
            return True
        return False

    def _accumulate_defrost(self, ts: float) -> None:
        d = self.data["defrost"]
        if d["active"] and d["seg_start"] is not None and ts > d["seg_start"]:
            d["secs"] += ts - d["seg_start"]
            d["seg_start"] = ts

    def defrost_minutes(self) -> float:
        d = self.data["defrost"]
        secs = d["secs"]
        if d["active"] and d["seg_start"] is not None:
            secs += max(0.0, dt_util.now().timestamp() - d["seg_start"])
        return round(secs / 60, 1)

    def defrost_attrs(self) -> dict[str, Any]:
        d = self.data["defrost"]
        last = dt_util.as_local(dt_util.utc_from_timestamp(d["last_start"])) if d["last_start"] else None
        return {
            "taut_gerade_ab": d["active"],
            "letztes_abtauen": last.isoformat() if last else None,
            "letzte_dauer_min": round(d["last_len"] / 60, 1) if d["last_len"] else None,
            "dauer_heute_min": self.defrost_minutes(),
            "gestern_anzahl": d["y_count"],
            "gestern_dauer_min": round(d["y_secs"] / 60, 1) if d["y_secs"] is not None else None,
        }

    # ------------------------------------------------------------- Verdichter

    def compressor_systems(self) -> dict[str, list[str]]:
        """Außengeräte mit Betriebsstrom-Sensor: bei Multisplit eins für alle."""
        if self.system_current:
            return {GESAMT: list(self.units)}
        with_current = [sid for sid, u in self.units.items() if u["current"]]
        if not with_current:
            return {}
        if self.multisplit:
            return {GESAMT: with_current}
        return {sid: [sid] for sid in with_current}

    @callback
    def _update_compressors(self, now: datetime) -> bool:
        changed = False
        ts = now.timestamp()
        for key, sids in self.compressor_systems().items():
            amps = self._system_amps(sids)
            if not amps:
                continue
            on = max(amps) > COMPRESSOR_MIN_AMPS
            comp = self.data["compressor"][key]
            if not comp["seen"]:
                # Erster Wert nach der Einrichtung: Zustand übernehmen, nicht zählen.
                comp.update(seen=True, running=on, seg_start=ts if on else None)
                changed = True
                continue
            if on and not comp["running"]:
                comp.update(running=True, seg_start=ts, cycle_start=ts)
                comp["starts"] += 1
                if comp["off_since"] is not None:
                    comp["last_pause"] = ts - comp["off_since"]
                changed = True
            elif not on and comp["running"]:
                self._accumulate_compressor(comp, ts)
                if comp["cycle_start"] is not None:
                    length = ts - comp["cycle_start"]
                    comp["last_run"] = length
                    if length < SHORT_CYCLE_MIN * 60:
                        comp["short"] += 1
                comp.update(running=False, seg_start=None, cycle_start=None, off_since=ts)
                changed = True
        return changed

    @staticmethod
    def _accumulate_compressor(comp: dict[str, Any], ts: float) -> None:
        if comp["running"] and comp["seg_start"] is not None and ts > comp["seg_start"]:
            comp["runtime"] += ts - comp["seg_start"]
            comp["seg_start"] = ts

    def compressor(self, sid: str | None) -> dict[str, Any] | None:
        return self.data["compressor"].get(GESAMT if sid is None else sid)

    def _compressor_runtime_s(self, comp: dict[str, Any]) -> float:
        runtime = comp["runtime"]
        if comp["running"] and comp["seg_start"] is not None:
            runtime += max(0.0, dt_util.now().timestamp() - comp["seg_start"])
        return runtime

    def compressor_runtime_h(self, sid: str | None) -> float | None:
        comp = self.compressor(sid)
        if comp is None:
            return None
        return round(self._compressor_runtime_s(comp) / 3600, 2)

    def compressor_avg_min(self, sid: str | None) -> float | None:
        comp = self.compressor(sid)
        if comp is None or comp["starts"] <= 0:
            return None
        return round(self._compressor_runtime_s(comp) / 60 / comp["starts"], 1)

    def compressor_attrs(self, sid: str | None) -> dict[str, Any]:
        comp = self.compressor(sid)
        if comp is None:
            return {}
        minutes = lambda v: round(v / 60, 1) if v is not None else None
        return {
            "verdichter_laeuft": comp["running"],
            "kurztakte_heute": comp["short"],
            "kurztakt_grenze_min": SHORT_CYCLE_MIN,
            "letzte_laufphase_min": minutes(comp["last_run"]),
            "letzte_pause_min": minutes(comp["last_pause"]),
            "gestern_starts": comp["y_starts"],
            "gestern_kurztakte": comp["y_short"],
            "gestern_laufzeit_h": comp["y_runtime"],
        }

    # ------------------------------------------------------------- Betrieb

    def running(self, sid: str) -> bool:
        """Läuft die Anlage? Ohne Klimagerät-Entität: unbekannt, gilt als ja."""
        climate = self.units[sid]["climate"]
        if not climate:
            return True
        state = self.hass.states.get(climate)
        return state is not None and state.state not in NOT_RUNNING

    def _running_units(self) -> list[str]:
        return [sid for sid in self.units if self.running(sid)]

    def _climate_mode(self, sid: str) -> str | None:
        climate = self.units[sid]["climate"]
        state = self.hass.states.get(climate) if climate else None
        if state is None or state.state in NOT_RUNNING:
            return None
        action = str(state.attributes.get("hvac_action") or "")
        value = action if action in ("heating", "cooling") else state.state
        if value in ("heat", "heating"):
            return "heat"
        if value in ("cool", "cooling", "dry"):
            return "cool"
        return None

    def unit_mode(self, sid: str) -> str | None:
        return self._climate_mode(sid) or self.mode()

    def mode(self) -> str | None:
        """heat, cool oder None – aus den Klimageräten, sonst aus der Außentemperatur."""
        modes = {m for m in (self._climate_mode(sid) for sid in self.units) if m}
        if len(modes) == 1:
            return modes.pop()
        temp = self.outdoor_now()
        if temp is None:
            return None
        if temp < self.heat_base:
            return "heat"
        if temp > self.cool_base:
            return "cool"
        return None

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

        if not self.multisplit:
            self._book(delta, {sid: 1.0})
            return

        # Multisplit: Jedes laufende Innengerät meldet den Verbrauch des ganzen
        # Außengeräts. Gezählt wird nur das erste laufende Innengerät, und der
        # Verbrauch wird gleichmäßig auf alle laufenden Innengeräte verteilt.
        running = self._running_units()
        if running and sid not in running:
            # Meldet einen Schritt, obwohl es aus ist (Nachlauf): dem Gerät zuordnen.
            running = [sid]
        if not running:
            running = [sid]
        if sid != running[0]:
            return
        share = 1.0 / len(running)
        self._book(delta, {r: share for r in running})

    @callback
    def _on_system_energy(self, event: Event[EventStateChangedData]) -> None:
        self._rollover(dt_util.now())
        self._take_system_energy(_float(event.data["new_state"]))
        self._notify()
        self._save()

    @callback
    def _take_system_energy(self, value: float | None) -> None:
        """Zähler des Außengeräts: einmal zählen, auf die laufenden Innengeräte verteilen."""
        if value is None:
            return
        system = self.data["system"]
        last = system["last"]
        system["last"] = value
        if last is None or value < last:
            # Erster Wert oder Zähler neu (Außengerät eingerichtet/zurückgesetzt): nur neu aufsetzen.
            return
        delta = value - last
        if delta <= 0 or delta > MAX_STEP_KWH:
            return
        running = self._running_units()
        if running:
            system["last_running"] = running
        else:
            # Nachlauf nach dem Ausschalten: den zuletzt laufenden Geräten zuordnen.
            running = [sid for sid in system["last_running"] if sid in self.units] or list(self.units)
        if not running:
            return
        share = 1.0 / len(running)
        self._book(delta, {r: share for r in running})

    @callback
    def _book(self, delta: float, shares: dict[str, float]) -> None:
        units = self.data["units"]
        for sid, share in shares.items():
            part = delta * share
            units[sid]["day"] += part
            units[sid]["month"] += part
            units[sid]["year"] += part
        self.data["counter"] += delta
        if self.has_solar:
            # Der Zählerschritt umfasst den Verbrauch seit dem letzten Schritt:
            # mit dem mittleren Eigenanteil dieser Zeit bewerten.
            solar = self.data["solar"]
            self._take_solar(dt_util.now())
            share = solar["acc"] / solar["secs"] if solar["secs"] > 0 else self.solar_share()
            own = delta * (share or 0.0)
            solar["day"] += own
            solar["month"] += own
            solar["year"] += own
            solar["acc"] = 0.0
            solar["secs"] = 0.0
        heat = self.data["heat"]
        for sid, share in shares.items():
            cop = self.cop_unit(sid)
            if cop is None:
                continue
            part = delta * share
            heat["day"] += part * cop
            heat["day_el"] += part
            for period in ("week", "month", "year"):
                heat[period] += part * cop
                heat[f"{period}_el"] += part

    # ------------------------------------------------------------- Eigenstrom

    @property
    def has_solar(self) -> bool:
        return bool(self.grid_entity and (self.house_entity or self.pv_entity))

    def _watts(self, entity: str | None) -> float | None:
        if not entity:
            return None
        state = self.hass.states.get(entity)
        value = _float(state)
        if value is None:
            return None
        unit = str(state.attributes.get("unit_of_measurement") or "W")
        return value * {"kW": 1000.0, "MW": 1_000_000.0}.get(unit, 1.0)

    def solar_share(self) -> float | None:
        """Anteil des Hausverbrauchs, der gerade aus eigenem Strom (PV/Speicher) kommt."""
        grid = self._watts(self.grid_entity)
        if grid is None:
            return None
        if self.grid_export_positive:
            grid = -grid
        # grid > 0: Bezug aus dem Netz, grid < 0: Einspeisung
        house = self._watts(self.house_entity)
        if house is None:
            pv = self._watts(self.pv_entity)
            if pv is None:
                return None
            house = pv + grid
        imported = max(0.0, grid)
        if house <= 0:
            return 0.0 if imported > 0 else 1.0
        return min(1.0, max(0.0, 1.0 - imported / house))

    @callback
    def _on_solar(self, event: Event[EventStateChangedData]) -> None:
        self._take_solar(dt_util.now())
        self._notify()

    @callback
    def _take_solar(self, now: datetime) -> None:
        solar = self.data["solar"]
        ts = now.timestamp()
        if solar["last"] is not None and solar["last_ts"] is not None:
            secs = ts - solar["last_ts"]
            if 0 < secs <= MAX_GAP.total_seconds():
                solar["acc"] += solar["last"] * secs
                solar["secs"] += secs
        solar["last"] = self.solar_share()
        solar["last_ts"] = ts

    def solar_energy(self, period: str) -> float:
        return round(self.data["solar"][period], 3)

    def solar_attrs(self, period: str) -> dict[str, Any]:
        own = self.data["solar"][period]
        total = self.energy(None, period)
        attrs: dict[str, Any] = {
            "anteil_prozent": round(100 * own / total) if total > 0 else None,
        }
        if self.price > 0:
            attrs["ersparnis_eur"] = round(own * max(0.0, self.price - self.feed_in), 2)
        return attrs

    # -------------------------------------------------------------- Leistung

    def _amps(self, sid: str) -> float | None:
        entity = self.units[sid]["current"]
        return _float(self.hass.states.get(entity)) if entity else None

    def _system_amps(self, sids: list[str] | None = None) -> list[float]:
        """Bekannte Betriebsströme: der des Außengeräts oder die der Innengeräte."""
        if self.system_current:
            value = _float(self.hass.states.get(self.system_current))
            return [] if value is None else [value]
        return [a for a in (self._amps(sid) for sid in (sids or self.units)) if a is not None]

    def total_power(self) -> float | None:
        if not self.multisplit:
            values = [self.power(sid) for sid in self.units if self.units[sid]["current"]]
            values = [v for v in values if v is not None]
            return round(sum(values), 1) if values else None
        # Multisplit: Der Strom gehört zum Außengerät und ist auf allen
        # Innengeräten gleich – nur einmal zählen.
        amps = self._system_amps()
        if not amps:
            return None
        return round(max(0.0, max(amps) * self.voltage * self.power_factor), 1)

    def power(self, sid: str) -> float | None:
        if not self.multisplit:
            amps = self._amps(sid)
            if amps is None:
                return None
            return round(max(0.0, amps * self.voltage * self.power_factor), 1)
        total = self.total_power()
        if total is None:
            return None
        running = self._running_units()
        if sid not in running:
            return 0.0
        return round(total / len(running), 1)

    @property
    def has_power(self) -> bool:
        return bool(self.system_current) or any(u["current"] for u in self.units.values())

    def unit_has_power(self, sid: str) -> bool:
        if self.multisplit:
            return self.has_power
        return bool(self.units[sid]["current"])

    # ---------------------------------------------------------- Außentemperatur

    def outdoor_now(self) -> float | None:
        if not self.outdoor_entity:
            return None
        return _float(self.hass.states.get(self.outdoor_entity))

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
        if secs <= 0:
            return
        out["last_ts"] = now.timestamp()
        if secs > MAX_GAP.total_seconds():
            return
        temp = out["last_t"]
        out["int"] += temp * secs
        out["secs"] += secs
        out["hdd"] += max(0.0, self.heat_base - temp) * secs
        out["cdd"] += max(0.0, temp - self.cool_base) * secs

    @callback
    def _on_tick(self, now: datetime) -> None:
        # Home Assistant übergibt hier UTC – der Tageswechsel braucht Ortszeit.
        now = dt_util.as_local(now)
        self._rollover(now)
        self._accumulate_outdoor(now)
        self._notify()
        self._save()

    @callback
    def _on_midnight(self, now: datetime) -> None:
        # Home Assistant übergibt hier UTC – der Tageswechsel braucht Ortszeit.
        now = dt_util.as_local(now)
        self._rollover(now)
        self._notify()
        self._save()

    # ------------------------------------------------------------------- COP

    # Raumtemperatur: externer Sensor (z. B. X-Sense), sonst die Annahme aus
    # den Einstellungen. Die Anzeige der Klimaanlage selbst ist beim Heizen
    # deutlich zu hoch und wird bewusst nicht verwendet.

    def room_temp(self, sid: str) -> float | None:
        entity = self.units[sid]["room"]
        return _float(self.hass.states.get(entity)) if entity else None

    def _room_or_default(self, sid: str) -> float:
        temp = self.room_temp(sid)
        return temp if temp is not None else self.indoor_temp

    def climate_attr(self, sid: str, attr: str) -> Any:
        climate = self.units[sid]["climate"]
        state = self.hass.states.get(climate) if climate else None
        if state is None:
            return None
        return state.state if attr == "state" else state.attributes.get(attr)

    def _cop(self, room: float, mode: str | None) -> float | None:
        """Geschätzter COP (Heizen) bzw. EER (Kühlen) aus Außen- und Raumtemperatur.

        Modell: Carnot-Wirkungsgrad mal Gütegrad, mit typischen Abständen von
        Verflüssigungs- und Verdampfungstemperatur zur Luft. Keine Messung.
        """
        temp = self.outdoor_now()
        if temp is None or mode is None:
            return None
        if mode == "heat":
            hot = room + COP_DELTA_INNEN + KELVIN
            cold = temp - COP_DELTA_AUSSEN + KELVIN
            ideal = hot / (hot - cold) if hot > cold else COP_MAX
        else:
            hot = temp + COP_DELTA_KUEHL_AUSSEN + KELVIN
            cold = room - COP_DELTA_KUEHL_INNEN + KELVIN
            ideal = cold / (hot - cold) if hot > cold else COP_MAX
        return round(min(COP_MAX, max(COP_MIN, ideal * COP_GUETEGRAD)), 2)

    def cop_unit(self, sid: str) -> float | None:
        if self.units[sid]["climate"] and not self.running(sid):
            return None
        return self._cop(self._room_or_default(sid), self.unit_mode(sid))

    def cop_now(self) -> float | None:
        """Mittel der laufenden Anlagen; läuft keine, mit mittlerer Raumtemperatur."""
        running = [sid for sid in self.units if self._climate_mode(sid)]
        values = [c for c in (self.cop_unit(sid) for sid in running) if c is not None]
        if values:
            return round(sum(values) / len(values), 2)
        if self.units and all(u["climate"] for u in self.units.values()):
            # Alle Anlagen sind aus: kein aktueller COP.
            return None
        rooms = [t for t in (self.room_temp(sid) for sid in self.units) if t is not None]
        room = sum(rooms) / len(rooms) if rooms else self.indoor_temp
        return self._cop(room, self.mode())

    def _init_heat_periods(self, now: datetime) -> None:
        """Woche und Jahr beim Update auf diese Version aus dem Tagesverlauf nachrechnen."""
        heat = self.data["heat"]
        week, year = _week_key(now), now.strftime("%Y")
        for period in ("week", "year"):
            heat[period] = heat["day"]
            heat[f"{period}_el"] = heat["day_el"]
        for day in self.data["history"]:
            cop = day.get("cop")
            if cop is None:
                continue
            when = datetime.fromisoformat(day["datum"])
            el = day.get("kwh", 0.0)
            warm = day.get("waerme_kwh", el * cop)
            if _week_key(when) == week:
                heat["week"] += warm
                heat["week_el"] += el
            if day["datum"].startswith(year):
                heat["year"] += warm
                heat["year_el"] += el

    def heat_energy(self, period: str) -> float:
        return round(self.data["heat"][period], 2)

    def cop_average(self, period: str) -> float | None:
        heat = self.data["heat"]
        if heat[f"{period}_el"] <= 0:
            return None
        return round(heat[period] / heat[f"{period}_el"], 2)

    # ------------------------------------------------------------ Tageswechsel

    @callback
    def _rollover(self, now: datetime) -> None:
        now = dt_util.as_local(now)
        today = now.date().isoformat()
        if self.data["day"] == today:
            return
        # Bis genau Mitternacht dem alten Tag zurechnen, den Rest dem neuen.
        midnight = dt_util.start_of_local_day(now)
        self._accumulate_outdoor(midnight)
        for comp in self.data["compressor"].values():
            self._accumulate_compressor(comp, midnight.timestamp())
        self._accumulate_defrost(midnight.timestamp())
        for pump in self.data["pumps"].values():
            self._accumulate_pump(pump, midnight.timestamp())
        self._finish_day()
        self.data["day"] = today
        heat = self.data["heat"]
        heat.update(day=0.0, day_el=0.0)
        week = _week_key(now)
        if self.data.get("week") != week:
            self.data["week"] = week
            heat.update(week=0.0, week_el=0.0)
        solar = self.data["solar"]
        solar["day"] = 0.0
        for unit in self.data["units"].values():
            unit["day"] = 0.0
        month, year = now.strftime("%Y-%m"), now.strftime("%Y")
        if self.data["month"] != month:
            self.data["month"] = month
            heat.update(month=0.0, month_el=0.0)
            solar["month"] = 0.0
            for unit in self.data["units"].values():
                unit["month"] = 0.0
        if self.data["year"] != year:
            self.data["year"] = year
            heat.update(year=0.0, year_el=0.0)
            solar["year"] = 0.0
            for unit in self.data["units"].values():
                unit["year"] = 0.0
        out = self.data["outdoor"]
        out.update(int=0.0, secs=0.0, hdd=0.0, cdd=0.0)
        for comp in self.data["compressor"].values():
            comp.update(starts=0, runtime=0.0, short=0)
        self.data["defrost"].update(count=0, secs=0.0)
        for pump in self.data["pumps"].values():
            pump.update(runs=0, secs=0.0)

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
        cop = self.cop_average("day")
        if cop is not None:
            entry["cop"] = cop
            entry["waerme_kwh"] = round(self.data["heat"]["day"], 2)
        comps = list(self.data["compressor"].values())
        for comp in comps:
            comp["y_starts"] = comp["starts"]
            comp["y_short"] = comp["short"]
            comp["y_runtime"] = round(comp["runtime"] / 3600, 2)
        if comps:
            entry["starts"] = sum(c["starts"] for c in comps)
            entry["kurztakte"] = sum(c["short"] for c in comps)
            entry["laufzeit_h"] = round(sum(c["runtime"] for c in comps) / 3600, 2)
        if self.has_defrost:
            d = self.data["defrost"]
            d["y_count"] = d["count"]
            d["y_secs"] = d["secs"]
            entry["abtauen"] = d["count"]
            entry["abtauen_min"] = round(d["secs"] / 60, 1)
        if self.data["pumps"]:
            entry["pumpen"] = {self.units[sid]["name"]: p["runs"] for sid, p in self.data["pumps"].items()}
            entry["pumpen_min"] = {
                self.units[sid]["name"]: round(p["secs"] / 60, 1) for sid, p in self.data["pumps"].items()
            }
            for pump in self.data["pumps"].values():
                pump["y_runs"], pump["y_secs"] = pump["runs"], pump["secs"]
        totals = self.data["totals"]
        for field in LONG_FIELDS:
            value = entry.get(field)
            if isinstance(value, dict):
                value = sum(value.values())
            if value:
                totals[field] = round(totals.get(field, 0) + value, 3)
        if self.has_solar:
            entry["eigen_kwh"] = round(self.data["solar"]["day"], 3)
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

    def counter(self) -> float:
        return round(self.data["counter"], 3)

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
            and d.get("kwh", 0) > 0  # Tage, an denen die Anlagen bewusst aus waren, verfälschen sonst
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
