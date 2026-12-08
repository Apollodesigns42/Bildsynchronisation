"""Sensoren des Mining-Monitors."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.const import (
    PERCENTAGE,
    UnitOfEnergy,
    UnitOfPower,
    UnitOfTemperature,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import MiningConfigEntry
from .entity import MiningEntity, miner_device, total_device
from .hub import YEAR, Hub, Miner, _num, parse_diff

TH = "TH/s"

# key: (Einheit, device_class, state_class, Nachkommastellen, Icon, Wert)
MinerValue = Callable[[Hub, Miner], Any]


def _th(ghs: float | None) -> float | None:
    return round(ghs / 1000, 3) if ghs is not None else None


def _reject(_h: Hub, m: Miner) -> float | None:
    acc, rej = _num(m.info, "sharesAccepted"), _num(m.info, "sharesRejected")
    if acc is None or rej is None or acc + rej == 0:
        return None
    return round(100 * rej / (acc + rej), 2)


MINER_SENSORS: dict[str, tuple] = {
    "hashrate": (TH, None, SensorStateClass.MEASUREMENT, 2, "mdi:speedometer",
                 lambda h, m: _th(m.hashrate_ghs)),
    "power": (UnitOfPower.WATT, SensorDeviceClass.POWER, SensorStateClass.MEASUREMENT, 1, None,
              lambda h, m: m.power),
    "efficiency": ("J/TH", None, SensorStateClass.MEASUREMENT, 1, "mdi:flash-triangle",
                   lambda h, m: h.efficiency(m.power, m.hashrate_ghs) if m.online else None),
    "asic_temp": (UnitOfTemperature.CELSIUS, SensorDeviceClass.TEMPERATURE, SensorStateClass.MEASUREMENT,
                  1, None, lambda h, m: _num(m.info, "temp") if m.online else None),
    "vr_temp": (UnitOfTemperature.CELSIUS, SensorDeviceClass.TEMPERATURE, SensorStateClass.MEASUREMENT,
                1, None, lambda h, m: _num(m.info, "vrTemp") if m.online else None),
    "fan": (PERCENTAGE, None, SensorStateClass.MEASUREMENT, 0, "mdi:fan",
            lambda h, m: _num(m.info, "fanspeed") if m.online else None),
    "best_session": (None, None, SensorStateClass.MEASUREMENT, 0, "mdi:trophy-outline",
                     lambda h, m: parse_diff((m.info or {}).get("bestSessionDiff"))),
    "best_total": (None, None, SensorStateClass.MEASUREMENT, 0, "mdi:trophy",
                   lambda h, m: parse_diff((m.info or {}).get("bestDiff"))),
    "shares": (None, None, SensorStateClass.TOTAL_INCREASING, 0, "mdi:check-network",
               lambda h, m: _num(m.info, "sharesAccepted")),
    "rejected": (PERCENTAGE, None, SensorStateClass.MEASUREMENT, 2, "mdi:close-network", _reject),
    "uptime": (UnitOfTime.HOURS, SensorDeviceClass.DURATION, SensorStateClass.MEASUREMENT, 1, None,
               lambda h, m: round(u / 3600, 2) if (u := _num(m.info, "uptimeSeconds")) is not None else None),
    "energy_day": (UnitOfEnergy.KILO_WATT_HOUR, SensorDeviceClass.ENERGY, SensorStateClass.TOTAL_INCREASING,
                   2, None, lambda h, m: h.energy(m.sid, "day")),
    "energy_month": (UnitOfEnergy.KILO_WATT_HOUR, SensorDeviceClass.ENERGY,
                     SensorStateClass.TOTAL_INCREASING, 1, None, lambda h, m: h.energy(m.sid, "month")),
}


def _pct(value: float | None) -> float | None:
    return round(100 * value, 4) if value is not None else None


TotalValue = Callable[[Hub], Any]
TOTAL_SENSORS: dict[str, tuple] = {
    "total_hashrate": (TH, None, SensorStateClass.MEASUREMENT, 2, "mdi:speedometer",
                       lambda h: _th(h.total_ghs())),
    "total_power": (UnitOfPower.WATT, SensorDeviceClass.POWER, SensorStateClass.MEASUREMENT, 0, None,
                    lambda h: h.total_power()),
    "total_efficiency": ("J/TH", None, SensorStateClass.MEASUREMENT, 1, "mdi:flash-triangle",
                         lambda h: h.efficiency(h.total_power(), h.total_ghs())),
    "total_energy_day": (UnitOfEnergy.KILO_WATT_HOUR, SensorDeviceClass.ENERGY,
                         SensorStateClass.TOTAL_INCREASING, 2, None, lambda h: h.energy(None, "day")),
    "total_energy_month": (UnitOfEnergy.KILO_WATT_HOUR, SensorDeviceClass.ENERGY,
                           SensorStateClass.TOTAL_INCREASING, 1, None, lambda h: h.energy(None, "month")),
    "cost_day": ("EUR", SensorDeviceClass.MONETARY, None, 2, None,
                 lambda h: round(h.energy(None, "day") * h.price, 2)),
    "cost_month": ("EUR", SensorDeviceClass.MONETARY, None, 2, None,
                   lambda h: round(h.energy(None, "month") * h.price, 2)),
    "network_difficulty": (None, None, SensorStateClass.MEASUREMENT, 0, "mdi:bitcoin",
                           lambda h: h.network_difficulty()),
    "block_height": (None, None, SensorStateClass.MEASUREMENT, 0, "mdi:cube-outline",
                     lambda h: h.block_height()),
    "expected_years": ("Jahre", None, SensorStateClass.MEASUREMENT, 0, "mdi:timer-sand",
                       lambda h: round(s / YEAR, 1) if (s := h.block_seconds()) else None),
    "chance_day": (PERCENTAGE, None, SensorStateClass.MEASUREMENT, 4, "mdi:dice-multiple",
                   lambda h: _pct(h.chance(1))),
    "chance_month": (PERCENTAGE, None, SensorStateClass.MEASUREMENT, 3, "mdi:dice-multiple",
                     lambda h: _pct(h.chance(30.44))),
    "chance_year": (PERCENTAGE, None, SensorStateClass.MEASUREMENT, 2, "mdi:dice-multiple",
                    lambda h: _pct(h.chance(365.25))),
    "best_ever": (None, None, SensorStateClass.MEASUREMENT, 0, "mdi:trophy",
                  lambda h: h.data["best"] or None),
    "best_ever_share": (PERCENTAGE, None, SensorStateClass.MEASUREMENT, 4, "mdi:target",
                        lambda h: round(100 * h.data["best"] / d, 4)
                        if (d := h.network_difficulty()) and h.data["best"] else None),
    "pool_workers": (None, None, SensorStateClass.MEASUREMENT, 0, "mdi:account-hard-hat",
                     lambda h: len(h.pool_workers()) if h.pool_client is not None else None),
    "pool_hashrate": (TH, None, SensorStateClass.MEASUREMENT, 2, "mdi:pool",
                      lambda h: _th(h.pool_hashrate_ghs())),
}


def _total_attrs(key: str, hub: Hub) -> dict[str, Any] | None:
    if key == "chance_day":
        chance = hub.chance(1)
        return {"eins_zu": round(1 / chance) if chance else None}
    if key == "chance_year":
        chance = hub.chance(365.25)
        return {"eins_zu": round(1 / chance) if chance else None}
    if key == "pool_workers":
        return {"worker": [
            {"name": w.get("name"), "th_s": round((parse_diff(w.get("hashRate")) or 0) / 1e12, 3),
             "zuletzt": w.get("lastSeen"), "beste_difficulty": parse_diff(w.get("bestDifficulty"))}
            for w in hub.pool_workers()
        ], "fehler": hub.pool_error}
    if key == "total_energy_day":
        values = [e["yesterday"] for e in hub.data["energy"].values() if e["yesterday"] is not None]
        return {"gestern_kwh": round(sum(values), 2) if values else None}
    if key == "best_ever":
        return {"gefundene_bloecke": hub.data["blocks"]}
    return None


async def async_setup_entry(
    hass: HomeAssistant, entry: MiningConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    hub = entry.runtime_data
    for sid, miner in hub.miners.items():
        async_add_entities(
            [MinerSensor(hub, miner, key, spec) for key, spec in MINER_SENSORS.items()],
            config_subentry_id=sid,
        )
    async_add_entities(
        TotalSensor(hub, key, spec, entry.entry_id) for key, spec in TOTAL_SENSORS.items()
    )


def _apply(entity: SensorEntity, spec: tuple) -> None:
    unit, device_class, state_class, precision, icon, _value = spec
    entity._attr_native_unit_of_measurement = unit
    entity._attr_device_class = device_class
    entity._attr_state_class = state_class
    entity._attr_suggested_display_precision = precision
    if icon:
        entity._attr_icon = icon


class MinerSensor(MiningEntity, SensorEntity):
    def __init__(self, hub: Hub, miner: Miner, key: str, spec: tuple) -> None:
        super().__init__(hub, key, miner_device(miner), f"{miner.sid}_{key}")
        self._miner = miner
        self._value = spec[5]
        _apply(self, spec)

    @property
    def native_value(self) -> Any:
        return self._value(self._hub, self._miner)


class TotalSensor(MiningEntity, SensorEntity):
    _unrecorded_attributes = frozenset({"worker", "gefundene_bloecke"})

    def __init__(self, hub: Hub, key: str, spec: tuple, entry_id: str) -> None:
        super().__init__(hub, key, total_device(entry_id), f"{entry_id}_{key}")
        self._key = key
        self._value = spec[5]
        _apply(self, spec)

    @property
    def native_value(self) -> Any:
        return self._value(self._hub)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        return _total_attrs(self._key, self._hub)
