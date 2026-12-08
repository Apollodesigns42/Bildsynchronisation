"""Monatsbilanz, Speicherzustand und String-Vergleich der PV-Anlage."""

from __future__ import annotations

import logging
import statistics as stats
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
    CONF_CAPACITY,
    CONF_DISCHARGE,
    CONF_CHARGE,
    CONF_FEED_IN,
    CONF_KWP1,
    CONF_KWP2,
    CONF_PRICE,
    CONF_SOC,
    CONF_STRING1,
    CONF_STRING2,
    COUNTERS,
    DEFAULT_CAPACITY,
    DEFAULT_FEED_IN,
    DEFAULT_KWP,
    DEFAULT_PRICE,
    DOMAIN,
    BACKFILL_VERSION,
    MAX_HOURLY_KWH,
    MAX_STEP_KWH,
    MONTHS_KEPT,
    SHORT,
    SOH_ESTIMATES,
    SOH_MIN_DSOC,
    STRING_DAYS_KEPT,
    STRING_MIN_KWH,
)

_LOGGER = logging.getLogger(__name__)

STORAGE_VERSION = 1
SAVE_DELAY = 60
MAX_GAP = 3 * 3600


def _float(state: Any) -> float | None:
    if state is None or state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN, ""):
        return None
    try:
        return float(state.state)
    except (TypeError, ValueError):
        return None


def _empty_month() -> dict[str, float]:
    return {"p": 0.0, "i": 0.0, "e": 0.0, "c": 0.0, "d": 0.0, "s1": 0.0, "s2": 0.0}


def _month_key(when: datetime) -> str:
    return dt_util.as_local(when).strftime("%Y-%m")


def balance(m: dict[str, float]) -> dict[str, Any]:
    """Kennzahlen eines Zeitraums.

    p Produktion, i Netzbezug, e Einspeisung, c Speicher geladen, d Speicher entladen.
    Hausverbrauch = p + i − e − c + d (Energiebilanz, Verluste vernachlässigt).
    """
    p, i, e, c, d = (m.get(k, 0.0) for k in ("p", "i", "e", "c", "d"))
    house = max(0.0, p + i - e - c + d)
    own = max(0.0, p - e)
    return {
        "produktion": round(p, 1),
        "eigenverbrauch": round(own, 1),
        "einspeisung": round(e, 1),
        "netzbezug": round(i, 1),
        "hausverbrauch": round(house, 1),
        "speicher_geladen": round(c, 1),
        "speicher_entladen": round(d, 1),
        "autarkie": round(100 * (1 - i / house)) if house > 0 else None,
        "eigenverbrauchsquote": round(100 * own / p) if p > 0 else None,
    }


class Tracker:
    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        opts = entry.options
        self.counters: dict[str, str] = {
            SHORT[key]: opts[key] for key in COUNTERS if opts.get(key)
        }
        self.soc_entity: str | None = opts.get(CONF_SOC) or None
        self.capacity: float = float(opts.get(CONF_CAPACITY, DEFAULT_CAPACITY) or DEFAULT_CAPACITY)
        self.string_entities: dict[str, str] = {
            k: opts[c] for k, c in (("1", CONF_STRING1), ("2", CONF_STRING2)) if opts.get(c)
        }
        self.kwp: dict[str, float] = {
            "1": float(opts.get(CONF_KWP1, DEFAULT_KWP) or DEFAULT_KWP),
            "2": float(opts.get(CONF_KWP2, DEFAULT_KWP) or DEFAULT_KWP),
        }
        self.price: float = float(opts.get(CONF_PRICE, DEFAULT_PRICE) or 0)
        self.feed_in: float = float(opts.get(CONF_FEED_IN, DEFAULT_FEED_IN) or 0)
        self._store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}"
        )
        self.data: dict[str, Any] = {}
        self._listeners: list[Callable[[], None]] = []
        self._unsubs: list[Callable[[], None]] = []
        self._soc_snap: tuple[float, float | None, float | None] | None = None

    # ---------------------------------------------------------------- Laden

    async def async_load(self) -> None:
        stored = await self._store.async_load() or {}
        self.data = {
            "months": stored.get("months") or {},
            "last": stored.get("last") or {},
            "backfilled": int(stored.get("backfilled") or 0),
            "dropped": int(stored.get("dropped") or 0),
            "battery": stored.get("battery") or {"session": None, "estimates": []},
            "strings": stored.get("strings")
            or {"day": None, "e1": 0.0, "e2": 0.0, "w": {}, "ts": None, "days": []},
        }
        self.data["strings"]["ts"] = None
        self.data["battery"]["session"] = None
        if self.data["backfilled"] < BACKFILL_VERSION:
            # Erstmals oder mit verbesserter Übernahme neu aus der Statistik füllen.
            self.data["months"] = {}
            self.data["last"] = {}
            await self._backfill()

    async def _backfill(self) -> None:
        """Vergangene Monate aus den Langzeitstatistiken von Home Assistant füllen."""
        if not self.counters or "recorder" not in self.hass.config.components:
            self.data["backfilled"] = BACKFILL_VERSION
            return
        try:
            from homeassistant.components.recorder import get_instance
            from homeassistant.components.recorder.statistics import statistics_during_period

            now = dt_util.now()
            start = now - timedelta(days=5 * 366)
            ids = set(self.counters.values())
            result = await get_instance(self.hass).async_add_executor_job(
                statistics_during_period, self.hass, start, now, ids, "hour", None, {"change"}
            )
        except Exception:  # noqa: BLE001 – ohne Statistik einfach live zählen
            _LOGGER.warning("Monate konnten nicht aus der Statistik gelesen werden", exc_info=True)
            self.data["backfilled"] = BACKFILL_VERSION
            return
        months = self.data["months"]
        dropped = 0
        for short, entity in self.counters.items():
            for row in result.get(entity, []):
                begin = row["start"]
                begin = dt_util.utc_from_timestamp(begin) if isinstance(begin, (int, float)) else begin
                change = row.get("change")
                if change is None or change <= 0:
                    continue
                if change > MAX_HOURLY_KWH:
                    dropped += 1
                    continue
                month = months.setdefault(_month_key(begin), _empty_month())
                month[short] += float(change)
        self.data["backfilled"] = BACKFILL_VERSION
        self.data["dropped"] = dropped
        _LOGGER.info(
            "PV-Auswertung: %d Monate aus der Statistik übernommen, %d unplausible Stundenwerte verworfen",
            len(months), dropped,
        )

    @callback
    def async_start(self) -> None:
        now = dt_util.now()
        for short, entity in self.counters.items():
            value = _float(self.hass.states.get(entity))
            if value is not None:
                # Ab hier live zählen; die Statistik deckt die Zeit davor ab.
                self.data["last"][short] = value
            self._unsubs.append(
                async_track_state_change_event(self.hass, [entity], self._counter_handler(short))
            )
        if self.soc_entity:
            self._unsubs.append(
                async_track_state_change_event(self.hass, [self.soc_entity], self._on_soc)
            )
            self._soc_snapshot()
        if self.string_entities:
            self._unsubs.append(
                async_track_state_change_event(
                    self.hass, list(self.string_entities.values()), self._on_string
                )
            )
            self._take_strings(now)
        self._unsubs.append(
            async_track_time_interval(self.hass, self._on_tick, timedelta(minutes=5))
        )
        self._unsubs.append(
            async_track_time_change(self.hass, self._on_tick, hour=0, minute=0, second=1)
        )
        self._save()

    async def async_stop(self) -> None:
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        self._take_strings(dt_util.now())
        await self._store.async_save(self.data)

    @callback
    def add_listener(self, update: Callable[[], None]) -> Callable[[], None]:
        self._listeners.append(update)
        return lambda: self._listeners.remove(update)

    @callback
    def _notify(self) -> None:
        for update in list(self._listeners):
            update()

    @callback
    def _save(self) -> None:
        self._store.async_delay_save(lambda: self.data, SAVE_DELAY)

    @callback
    def _on_tick(self, now: datetime) -> None:
        self._take_strings(dt_util.now())
        self._notify()
        self._save()

    # ----------------------------------------------------------- Zählerstände

    def _month(self, key: str | None = None) -> dict[str, float]:
        key = key or _month_key(dt_util.now())
        month = self.data["months"].setdefault(key, _empty_month())
        for k, v in _empty_month().items():
            month.setdefault(k, v)
        # Alte Monate begrenzen
        keys = sorted(self.data["months"])
        for old in keys[:-MONTHS_KEPT]:
            del self.data["months"][old]
        return month

    def _counter_handler(self, short: str) -> Callable[[Event[EventStateChangedData]], None]:
        @callback
        def handle(event: Event[EventStateChangedData]) -> None:
            value = _float(event.data["new_state"])
            if value is None:
                return
            last = self.data["last"].get(short)
            self.data["last"][short] = value
            if last is None or value < last:
                return
            delta = value - last
            if 0 < delta <= MAX_STEP_KWH:
                self._month()[short] += delta
                self._notify()
                self._save()

        return handle

    def month_balance(self, key: str | None = None) -> dict[str, Any]:
        return balance(self._month(key))

    def year_balance(self, year: str | None = None) -> dict[str, Any]:
        year = year or dt_util.now().strftime("%Y")
        total = _empty_month()
        for key, month in self.data["months"].items():
            if key.startswith(year):
                for k in total:
                    total[k] += month.get(k, 0.0)
        return balance(total)

    def money(self, b: dict[str, Any]) -> dict[str, float]:
        return {
            "verguetung_eur": round(b["einspeisung"] * self.feed_in, 2),
            "ersparnis_eur": round(b["eigenverbrauch"] * self.price, 2),
        }

    def month_table(self, count: int = 13) -> list[dict[str, Any]]:
        rows = []
        for key in sorted(self.data["months"], reverse=True)[:count]:
            month = self.data["months"][key]
            row = {"monat": key, **balance(month)}
            row["kwh_je_kwp"] = (
                round(month["p"] / sum(self.kwp.values()), 1) if sum(self.kwp.values()) else None
            )
            rows.append(row)
        return rows

    # ---------------------------------------------------------------- Speicher

    def _counter_now(self, short: str) -> float | None:
        entity = self.counters.get(short)
        return _float(self.hass.states.get(entity)) if entity else None

    def _soc_snapshot(self) -> None:
        soc = _float(self.hass.states.get(self.soc_entity)) if self.soc_entity else None
        if soc is not None:
            self._soc_snap = (soc, self._counter_now("d"), self._counter_now("c"))

    @callback
    def _on_soc(self, event: Event[EventStateChangedData]) -> None:
        soc = _float(event.data["new_state"])
        if soc is None:
            return
        dis, chg = self._counter_now("d"), self._counter_now("c")
        battery = self.data["battery"]
        session = battery["session"]
        prev = self._soc_snap
        if session is None:
            if prev is not None and soc < prev[0] and prev[1] is not None:
                # Entladung beginnt: Startwerte vom letzten Stand vor dem Abfall
                battery["session"] = {
                    "soc0": prev[0], "dis0": prev[1], "chg0": chg,
                    "soc_min": soc, "dis_min": dis,
                }
        else:
            charged = (
                chg is not None and session["chg0"] is not None and chg - session["chg0"] > 0.1
            )
            if soc > session["soc_min"] + 1 or charged:
                self._finish_session(session)
                battery["session"] = None
            elif soc <= session["soc_min"]:
                session["soc_min"], session["dis_min"] = soc, dis
        self._soc_snap = (soc, dis, chg)
        self._notify()
        self._save()

    def _finish_session(self, session: dict[str, Any]) -> None:
        dsoc = session["soc0"] - session["soc_min"]
        if dsoc < SOH_MIN_DSOC or session["dis_min"] is None or session["dis0"] is None:
            return
        capacity = (session["dis_min"] - session["dis0"]) / (dsoc / 100)
        if not 0.3 * self.capacity < capacity < 1.3 * self.capacity:
            return
        estimates = self.data["battery"]["estimates"]
        estimates.append({
            "datum": dt_util.now().date().isoformat(),
            "kapazitaet_kwh": round(capacity, 2),
            "von_bis": f"{session['soc0']:.0f}→{session['soc_min']:.0f} %",
        })
        del estimates[:-50]

    def usable_capacity(self) -> float | None:
        estimates = self.data["battery"]["estimates"][-SOH_ESTIMATES:]
        if not estimates:
            return None
        return round(stats.median(e["kapazitaet_kwh"] for e in estimates), 2)

    def soh(self) -> float | None:
        capacity = self.usable_capacity()
        return round(min(110.0, 100 * capacity / self.capacity), 1) if capacity else None

    def full_cycles(self) -> float | None:
        dis = self._counter_now("d")
        return round(dis / self.capacity, 1) if dis is not None and self.capacity else None

    def efficiency(self) -> float | None:
        """Speicher-Wirkungsgrad über die letzten 12 Monate (entladen / geladen)."""
        keys = sorted(self.data["months"])[-12:]
        c = sum(self.data["months"][k].get("c", 0.0) for k in keys)
        d = sum(self.data["months"][k].get("d", 0.0) for k in keys)
        return round(100 * d / c, 1) if c >= 20 else None

    # ----------------------------------------------------------------- Strings

    @callback
    def _on_string(self, event: Event[EventStateChangedData]) -> None:
        self._take_strings(dt_util.now())

    @callback
    def _take_strings(self, now: datetime) -> None:
        if not self.string_entities:
            return
        s = self.data["strings"]
        today = dt_util.as_local(now).date().isoformat()
        ts = now.timestamp()
        if s["ts"] is not None and s["day"] is not None:
            secs = ts - s["ts"]
            if 0 < secs <= MAX_GAP:
                for key in self.string_entities:
                    watts = s["w"].get(key)
                    if watts is not None and watts > 0:
                        kwh = watts * secs / 3_600_000
                        s[f"e{key}"] += kwh
                        self._month()[f"s{key}"] += kwh
        if s["day"] != today:
            if s["day"] is not None:
                s["days"].append({"datum": s["day"], "e1": round(s["e1"], 2), "e2": round(s["e2"], 2)})
                del s["days"][:-STRING_DAYS_KEPT]
            s.update(day=today, e1=0.0, e2=0.0)
        for key, entity in self.string_entities.items():
            watts = _float(self.hass.states.get(entity))
            unit = (self.hass.states.get(entity).attributes.get("unit_of_measurement")
                    if self.hass.states.get(entity) else "W")
            if watts is not None and unit == "kW":
                watts *= 1000
            s["w"][key] = watts
        s["ts"] = ts

    def string_deviation(self, days: int = 7) -> tuple[float | None, float, float]:
        """Abweichung String 1 gegenüber String 2 in %, bezogen auf kWp."""
        if len(self.string_entities) < 2:
            return None, 0.0, 0.0
        recent = self.data["strings"]["days"][-days:]
        e1 = sum(d["e1"] for d in recent)
        e2 = sum(d["e2"] for d in recent)
        if e1 < STRING_MIN_KWH or e2 < STRING_MIN_KWH:
            return None, e1, e2
        ratio = (e1 / self.kwp["1"]) / (e2 / self.kwp["2"])
        return round(100 * (ratio - 1), 1), e1, e2
