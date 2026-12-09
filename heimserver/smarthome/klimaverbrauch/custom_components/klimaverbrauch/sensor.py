"""Sensoren für Klima-Verbrauch."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import UnitOfEnergy, UnitOfPower, UnitOfTemperature, UnitOfTime
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import KlimaConfigEntry
from .const import DOMAIN, FACTOR_DAYS
from .tracker import Tracker

PERIODS = ("day", "month", "year")
PERIOD_KEY = {"day": "heute", "month": "monat", "year": "jahr"}


@dataclass(frozen=True, kw_only=True)
class KlimaSensorDescription(SensorEntityDescription):
    value: Callable[[Tracker, str | None], Any]
    attrs: Callable[[Tracker, str | None], dict[str, Any]] | None = None


def _energy(period: str) -> KlimaSensorDescription:
    def attrs(t: Tracker, sid: str | None) -> dict[str, Any]:
        result: dict[str, Any] = {}
        cost = t.cost(t.energy(sid, period))
        if cost is not None:
            result["kosten_eur"] = cost
        if period == "day":
            result["gestern_kwh"] = t.yesterday(sid)
        return result

    return KlimaSensorDescription(
        key=f"energie_{PERIOD_KEY[period]}",
        translation_key=f"energy_{period}",
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=2,
        value=lambda t, sid: t.energy(sid, period),
        attrs=attrs,
    )


def _cost(period: str) -> KlimaSensorDescription:
    return KlimaSensorDescription(
        key=f"kosten_{PERIOD_KEY[period]}",
        translation_key=f"cost_{period}",
        device_class=SensorDeviceClass.MONETARY,
        native_unit_of_measurement="EUR",
        suggested_display_precision=2,
        value=lambda t, sid: t.cost(t.energy(sid, period)),
    )


POWER = KlimaSensorDescription(
    key="leistung",
    translation_key="power",
    device_class=SensorDeviceClass.POWER,
    state_class=SensorStateClass.MEASUREMENT,
    native_unit_of_measurement=UnitOfPower.WATT,
    suggested_display_precision=0,
    value=lambda t, sid: t.power(sid) if sid else t.total_power(),
)

OUTDOOR_MEAN = KlimaSensorDescription(
    key="aussentemperatur_mittel",
    translation_key="outdoor_mean",
    device_class=SensorDeviceClass.TEMPERATURE,
    state_class=SensorStateClass.MEASUREMENT,
    native_unit_of_measurement=UnitOfTemperature.CELSIUS,
    suggested_display_precision=1,
    value=lambda t, sid: t.outdoor_mean(),
)


def _degree_days(kind: str, key: str, base: Callable[[Tracker], float]) -> KlimaSensorDescription:
    return KlimaSensorDescription(
        key=key,
        translation_key=key,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement="Kd",
        suggested_display_precision=2,
        icon="mdi:thermometer-lines",
        value=lambda t, sid: t.degree_days(kind),
        attrs=lambda t, sid: {"grenztemperatur": base(t)},
    )


def _factor_attrs(t: Tracker, sid: str | None) -> dict[str, Any]:
    factor, days = t.factor()
    degree_days = (t.degree_days("hdd") or 0) + (t.degree_days("cdd") or 0)
    return {
        "ausgewertete_tage": days,
        "zeitraum_tage": FACTOR_DAYS,
        "erwartet_heute_kwh": round(factor * degree_days, 2) if factor is not None else None,
        "verlauf": t.recent_days(),
    }


COUNTER = KlimaSensorDescription(
    key="energie_zaehler",
    translation_key="counter",
    device_class=SensorDeviceClass.ENERGY,
    state_class=SensorStateClass.TOTAL_INCREASING,
    native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
    suggested_display_precision=2,
    value=lambda t, sid: t.counter(),
)

COP_NOW = KlimaSensorDescription(
    key="cop_jetzt",
    translation_key="cop_now",
    state_class=SensorStateClass.MEASUREMENT,
    suggested_display_precision=1,
    icon="mdi:heat-pump-outline",
    value=lambda t, sid: t.cop_now(),
    attrs=lambda t, sid: {"betriebsart": t.mode(), "raumtemperatur_annahme": t.indoor_temp},
)

def _room_attrs(t: Tracker, sid: str | None) -> dict[str, Any]:
    assert sid is not None
    return {
        "soll": t.climate_attr(sid, "temperature"),
        "betriebsart": t.climate_attr(sid, "state"),
        "anzeige_klimaanlage": t.climate_attr(sid, "current_temperature"),
    }


ROOM_TEMP = KlimaSensorDescription(
    key="raumtemperatur",
    translation_key="room_temp",
    device_class=SensorDeviceClass.TEMPERATURE,
    state_class=SensorStateClass.MEASUREMENT,
    native_unit_of_measurement=UnitOfTemperature.CELSIUS,
    suggested_display_precision=1,
    value=lambda t, sid: t.room_temp(sid),
    attrs=_room_attrs,
)

COP_UNIT = KlimaSensorDescription(
    key="cop_jetzt",
    translation_key="cop_now",
    state_class=SensorStateClass.MEASUREMENT,
    suggested_display_precision=1,
    icon="mdi:heat-pump-outline",
    value=lambda t, sid: t.cop_unit(sid),
    attrs=lambda t, sid: {
        "betriebsart": t.unit_mode(sid),
        "raumtemperatur": t._room_or_default(sid),
        "raumtemperatur_gemessen": t.room_temp(sid) is not None,
    },
)

COMPRESSOR = [
    KlimaSensorDescription(
        key="verdichterstarts_heute",
        translation_key="compressor_starts",
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:counter",
        value=lambda t, sid: (t.compressor(sid) or {}).get("starts"),
        attrs=lambda t, sid: t.compressor_attrs(sid),
    ),
    KlimaSensorDescription(
        key="verdichterlaufzeit_heute",
        translation_key="compressor_runtime",
        device_class=SensorDeviceClass.DURATION,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfTime.HOURS,
        suggested_display_precision=1,
        icon="mdi:timer-outline",
        value=lambda t, sid: t.compressor_runtime_h(sid),
    ),
    KlimaSensorDescription(
        key="laufzeit_je_start",
        translation_key="compressor_avg",
        device_class=SensorDeviceClass.DURATION,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTime.MINUTES,
        suggested_display_precision=0,
        icon="mdi:timer-sync-outline",
        value=lambda t, sid: t.compressor_avg_min(sid),
    ),
    KlimaSensorDescription(
        key="kurztakte_heute",
        translation_key="compressor_short",
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:sync-alert",
        value=lambda t, sid: (t.compressor(sid) or {}).get("short"),
    ),
]

SOLAR_NOW = KlimaSensorDescription(
    key="eigenstromanteil_jetzt",
    translation_key="solar_share",
    state_class=SensorStateClass.MEASUREMENT,
    native_unit_of_measurement="%",
    suggested_display_precision=0,
    icon="mdi:solar-power-variant",
    value=lambda t, sid: round(100 * s) if (s := t.solar_share()) is not None else None,
)


def _solar(period: str) -> KlimaSensorDescription:
    return KlimaSensorDescription(
        key=f"eigenstrom_{PERIOD_KEY[period]}",
        translation_key=f"solar_{period}",
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=2,
        icon="mdi:solar-power",
        value=lambda t, sid: t.solar_energy(period),
        attrs=lambda t, sid: t.solar_attrs(period),
    )


def _starts_attrs(t: Tracker, sid: str | None) -> dict[str, Any]:
    attrs = t.long_attrs(("starts", "kurztakte", "laufzeit_h"))
    hours, starts = attrs["laufzeit_h_gesamt"], attrs["starts_gesamt"]
    attrs["starts_je_betriebsstunde"] = round(starts / hours, 2) if hours else None
    return attrs


LONG_COMPRESSOR = [
    KlimaSensorDescription(
        key="verdichterstarts_gesamt",
        translation_key="compressor_starts_total",
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:counter",
        value=lambda t, sid: int(t.long_sum("starts", "gesamt")),
        attrs=_starts_attrs,
    ),
    KlimaSensorDescription(
        key="verdichterlaufzeit_gesamt",
        translation_key="compressor_runtime_total",
        device_class=SensorDeviceClass.DURATION,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfTime.HOURS,
        suggested_display_precision=0,
        icon="mdi:timer-outline",
        value=lambda t, sid: t.long_sum("laufzeit_h", "gesamt"),
    ),
]

LONG_DEFROST = KlimaSensorDescription(
    key="abtauvorgaenge_gesamt",
    translation_key="defrost_total",
    state_class=SensorStateClass.TOTAL_INCREASING,
    icon="mdi:snowflake-melt",
    value=lambda t, sid: int(t.long_sum("abtauen", "gesamt")),
    attrs=lambda t, sid: t.long_attrs(("abtauen", "abtauen_min")),
)

PUMP = [
    KlimaSensorDescription(
        key="kondensatpumpe_laeufe_heute",
        translation_key="pump_runs",
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:pump",
        value=lambda t, sid: t.data["pumps"][sid]["runs"],
        attrs=lambda t, sid: t.pump_attrs(sid),
    ),
    KlimaSensorDescription(
        key="kondensatpumpe_laeufe_gesamt",
        translation_key="pump_runs_total",
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:pump",
        value=lambda t, sid: int(t.long_sum("pumpen", "gesamt", unit=t.units[sid]["name"])),
    ),
]

DEFROST = [
    KlimaSensorDescription(
        key="abtauvorgaenge_heute",
        translation_key="defrost_count",
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:snowflake-melt",
        value=lambda t, sid: t.data["defrost"]["count"],
        attrs=lambda t, sid: t.defrost_attrs(),
    ),
    KlimaSensorDescription(
        key="abtaudauer_heute",
        translation_key="defrost_minutes",
        device_class=SensorDeviceClass.DURATION,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfTime.MINUTES,
        suggested_display_precision=0,
        icon="mdi:timer-snowflake",
        value=lambda t, sid: t.defrost_minutes(),
    ),
]

COP_DAY = KlimaSensorDescription(
    key="cop_heute",
    translation_key="cop_day",
    state_class=SensorStateClass.MEASUREMENT,
    suggested_display_precision=1,
    icon="mdi:heat-pump-outline",
    value=lambda t, sid: t.cop_average("day"),
    attrs=lambda t, sid: {"cop_monat": t.cop_average("month")},
)

def _cop_period(period: str, key: str) -> KlimaSensorDescription:
    return KlimaSensorDescription(
        key=key,
        translation_key=f"cop_{period}",
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=1,
        icon="mdi:heat-pump-outline",
        value=lambda t, sid: t.cop_average(period),
        attrs=lambda t, sid: {
            "waerme_kwh": t.heat_energy(period),
            "strom_kwh": round(t.data["heat"][f"{period}_el"], 2),
        },
    )


COP_PERIODS = [
    _cop_period("week", "cop_woche"),
    _cop_period("month", "cop_monat"),
    _cop_period("year", "cop_jahr"),
]

HEAT_DAY = KlimaSensorDescription(
    key="waerme_heute",
    translation_key="heat_day",
    device_class=SensorDeviceClass.ENERGY,
    state_class=SensorStateClass.TOTAL_INCREASING,
    native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
    suggested_display_precision=1,
    icon="mdi:radiator",
    value=lambda t, sid: t.heat_energy("day"),
    attrs=lambda t, sid: {"monat_kwh": t.heat_energy("month")},
)

FACTOR = KlimaSensorDescription(
    key="verbrauch_je_gradtag",
    translation_key="factor",
    state_class=SensorStateClass.MEASUREMENT,
    native_unit_of_measurement="kWh/Kd",
    suggested_display_precision=2,
    icon="mdi:chart-scatter-plot",
    value=lambda t, sid: t.factor()[0],
    attrs=_factor_attrs,
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: KlimaConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    tracker = entry.runtime_data

    for sid, unit in tracker.units.items():
        device = DeviceInfo(
            identifiers={(DOMAIN, sid)},
            name=unit["name"],
            manufacturer="Klima-Verbrauch",
            model="Klimaanlage",
        )
        descriptions = [_energy(p) for p in PERIODS]
        if tracker.unit_has_power(sid):
            descriptions.insert(0, POWER)
        if unit["room"]:
            descriptions.insert(0, ROOM_TEMP)
        if tracker.outdoor_entity:
            descriptions.append(COP_UNIT)
        if sid in tracker.compressor_systems():
            descriptions += COMPRESSOR
        if unit["pump"]:
            descriptions += PUMP
        async_add_entities(
            [KlimaSensor(tracker, d, device, f"{sid}_{d.key}", sid) for d in descriptions],
            config_subentry_id=sid,
        )

    device = DeviceInfo(
        identifiers={(DOMAIN, entry.entry_id)},
        name="Klimaanlagen gesamt",
        manufacturer="Klima-Verbrauch",
        model="Summe",
    )
    descriptions = [_energy(p) for p in PERIODS] + [COUNTER]
    if tracker.has_power:
        descriptions.insert(0, POWER)
    if tracker.price > 0:
        descriptions += [_cost(p) for p in PERIODS]
    if tracker.has_defrost:
        descriptions += DEFROST + [LONG_DEFROST]
    if tracker.compressor_systems():
        descriptions += LONG_COMPRESSOR
    if tracker.has_solar:
        descriptions += [SOLAR_NOW] + [_solar(p) for p in PERIODS]
    if "gesamt" in tracker.compressor_systems():
        descriptions += COMPRESSOR
    if tracker.outdoor_entity:
        descriptions += [
            OUTDOOR_MEAN,
            _degree_days("hdd", "heizgradtage_heute", lambda t: t.heat_base),
            _degree_days("cdd", "kuehlgradtage_heute", lambda t: t.cool_base),
            FACTOR,
            COP_NOW,
            COP_DAY,
            *COP_PERIODS,
            HEAT_DAY,
        ]
    async_add_entities(
        [KlimaSensor(tracker, d, device, f"{entry.entry_id}_{d.key}", None) for d in descriptions]
    )


class KlimaSensor(SensorEntity):
    _attr_has_entity_name = True
    _attr_should_poll = False
    _unrecorded_attributes = frozenset({"verlauf"})
    entity_description: KlimaSensorDescription

    def __init__(
        self,
        tracker: Tracker,
        description: KlimaSensorDescription,
        device: DeviceInfo,
        unique_id: str,
        sid: str | None,
    ) -> None:
        self.entity_description = description
        self._tracker = tracker
        self._sid = sid
        self._attr_device_info = device
        self._attr_unique_id = unique_id

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self._tracker.add_listener(self._update))

    @callback
    def _update(self) -> None:
        self.async_write_ha_state()

    @property
    def native_value(self) -> Any:
        return self.entity_description.value(self._tracker, self._sid)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        if self.entity_description.attrs is None:
            return None
        return self.entity_description.attrs(self._tracker, self._sid)
