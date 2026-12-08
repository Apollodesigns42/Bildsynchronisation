"""Sensoren der PV-Auswertung."""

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
from homeassistant.const import PERCENTAGE, UnitOfEnergy
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import PvConfigEntry
from .const import DOMAIN, SOH_MIN_DSOC, STRING_ALERT
from .tracker import Tracker


@dataclass(frozen=True, kw_only=True)
class PvSensorDescription(SensorEntityDescription):
    value: Callable[[Tracker], Any]
    attrs: Callable[[Tracker], dict[str, Any]] | None = None


def _kwh(key: str, field: str, period: str, attrs=None) -> PvSensorDescription:
    get = (lambda t: t.month_balance()) if period == "monat" else (lambda t: t.year_balance())
    return PvSensorDescription(
        key=f"{field}_{period}",
        translation_key=f"{field}_{period}",
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        suggested_display_precision=1,
        value=lambda t: get(t)[field],
        attrs=attrs,
    )


def _pct(field: str, period: str, icon: str) -> PvSensorDescription:
    get = (lambda t: t.month_balance()) if period == "monat" else (lambda t: t.year_balance())
    return PvSensorDescription(
        key=f"{field}_{period}",
        translation_key=f"{field}_{period}",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=PERCENTAGE,
        suggested_display_precision=0,
        icon=icon,
        value=lambda t: get(t)[field],
    )


BILANZ = [
    _kwh("p", "produktion", "monat",
         attrs=lambda t: {**t.money(t.month_balance()), "monate": t.month_table(),
                          "statistik_ausreisser_verworfen": t.data.get("dropped", 0)}),
    _kwh("own", "eigenverbrauch", "monat"),
    _kwh("e", "einspeisung", "monat", attrs=lambda t: t.money(t.month_balance())),
    _kwh("i", "netzbezug", "monat"),
    _kwh("h", "hausverbrauch", "monat"),
    _pct("autarkie", "monat", "mdi:home-lightning-bolt"),
    _pct("eigenverbrauchsquote", "monat", "mdi:solar-power-variant"),
    _kwh("p", "produktion", "jahr", attrs=lambda t: {**t.year_balance(), **t.money(t.year_balance())}),
    _pct("autarkie", "jahr", "mdi:home-lightning-bolt"),
    _pct("eigenverbrauchsquote", "jahr", "mdi:solar-power-variant"),
]


def _soh_attrs(t: Tracker) -> dict[str, Any]:
    session = t.data["battery"]["session"]
    return {
        "nennkapazitaet_kwh": t.capacity,
        "messungen": t.data["battery"]["estimates"][-10:],
        "anzahl_messungen": len(t.data["battery"]["estimates"]),
        "laufende_entladung": (
            f"{session['soc0']:.0f} → {session['soc_min']:.0f} %" if session else None
        ),
        "mindest_entladung_prozentpunkte": SOH_MIN_DSOC,
    }


SPEICHER = [
    PvSensorDescription(
        key="speicher_soh", translation_key="soh",
        state_class=SensorStateClass.MEASUREMENT, native_unit_of_measurement=PERCENTAGE,
        suggested_display_precision=0, icon="mdi:battery-heart-variant",
        value=lambda t: t.soh(), attrs=_soh_attrs,
    ),
    PvSensorDescription(
        key="speicher_kapazitaet", translation_key="capacity",
        device_class=SensorDeviceClass.ENERGY_STORAGE, state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR, suggested_display_precision=1,
        value=lambda t: t.usable_capacity(),
    ),
    PvSensorDescription(
        key="speicher_vollzyklen", translation_key="cycles",
        state_class=SensorStateClass.TOTAL_INCREASING, suggested_display_precision=0,
        icon="mdi:battery-sync", value=lambda t: t.full_cycles(),
    ),
    PvSensorDescription(
        key="speicher_wirkungsgrad", translation_key="efficiency",
        state_class=SensorStateClass.MEASUREMENT, native_unit_of_measurement=PERCENTAGE,
        suggested_display_precision=0, icon="mdi:battery-arrow-down",
        value=lambda t: t.efficiency(),
    ),
]


def _string_attrs(t: Tracker) -> dict[str, Any]:
    dev, e1, e2 = t.string_deviation()
    return {
        "string1_kwh_7_tage": round(e1, 1),
        "string2_kwh_7_tage": round(e2, 1),
        "string1_kwp": t.kwp["1"],
        "string2_kwp": t.kwp["2"],
        "auffaellig": dev is not None and abs(dev) > STRING_ALERT,
        "grenze_prozent": STRING_ALERT,
        "heute_kwh": {
            "string1": round(t.data["strings"]["e1"], 2),
            "string2": round(t.data["strings"]["e2"], 2),
        },
    }


STRINGS = [
    PvSensorDescription(
        key="string_abweichung", translation_key="string_deviation",
        state_class=SensorStateClass.MEASUREMENT, native_unit_of_measurement=PERCENTAGE,
        suggested_display_precision=1, icon="mdi:solar-panel",
        value=lambda t: t.string_deviation()[0], attrs=_string_attrs,
    ),
]

SPECIFIC = PvSensorDescription(
    key="spezifischer_ertrag_monat", translation_key="specific_yield",
    state_class=SensorStateClass.TOTAL_INCREASING, native_unit_of_measurement="kWh/kWp",
    suggested_display_precision=1, icon="mdi:solar-panel-large",
    value=lambda t: round(t.month_balance()["produktion"] / sum(t.kwp.values()), 1),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: PvConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    tracker = entry.runtime_data
    device = DeviceInfo(
        identifiers={(DOMAIN, entry.entry_id)}, name="PV-Anlage",
        manufacturer="PV-Auswertung", model="Auswertung",
    )
    descriptions = list(BILANZ) + [SPECIFIC]
    if tracker.soc_entity and "d" in tracker.counters:
        descriptions += SPEICHER
    elif "d" in tracker.counters:
        descriptions += [SPEICHER[2], SPEICHER[3]]
    if len(tracker.string_entities) == 2:
        descriptions += STRINGS
    async_add_entities(PvSensor(tracker, d, device, entry.entry_id) for d in descriptions)


class PvSensor(SensorEntity):
    _attr_has_entity_name = True
    _attr_should_poll = False
    _unrecorded_attributes = frozenset({"monate", "messungen"})
    entity_description: PvSensorDescription

    def __init__(self, tracker: Tracker, description: PvSensorDescription,
                 device: DeviceInfo, entry_id: str) -> None:
        self.entity_description = description
        self._tracker = tracker
        self._attr_device_info = device
        self._attr_unique_id = f"{entry_id}_{description.key}"

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self._tracker.add_listener(self._update))

    @callback
    def _update(self) -> None:
        self.async_write_ha_state()

    @property
    def native_value(self) -> Any:
        return self.entity_description.value(self._tracker)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        attrs = self.entity_description.attrs
        return attrs(self._tracker) if attrs else None
