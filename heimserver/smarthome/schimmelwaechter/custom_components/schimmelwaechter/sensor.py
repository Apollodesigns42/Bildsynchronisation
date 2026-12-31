"""Sensoren des Schimmelwächters."""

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
from homeassistant.const import PERCENTAGE, UnitOfTemperature, UnitOfTime
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import SchimmelConfigEntry
from .const import DOMAIN
from .room import ERHOEHT, GERING, HOCH, Manager, Room

ABS = "g/m³"


@dataclass(frozen=True, kw_only=True)
class RoomDescription(SensorEntityDescription):
    value: Callable[[Room], Any]
    attrs: Callable[[Room], dict[str, Any]] | None = None


@dataclass(frozen=True, kw_only=True)
class OutdoorDescription(SensorEntityDescription):
    value: Callable[[Manager], Any]


ROOM_SENSORS = (
    RoomDescription(
        key="risiko", translation_key="risk", device_class=SensorDeviceClass.ENUM,
        options=[GERING, ERHOEHT, HOCH], value=lambda r: r.risk(), attrs=lambda r: r.attributes(),
    ),
    RoomDescription(
        key="feuchte_wand", translation_key="wall_humidity", device_class=SensorDeviceClass.HUMIDITY,
        state_class=SensorStateClass.MEASUREMENT, native_unit_of_measurement=PERCENTAGE,
        suggested_display_precision=0, value=lambda r: r.wall_rh(),
    ),
    RoomDescription(
        key="wandtemperatur", translation_key="wall_temp", device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT, native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        suggested_display_precision=1, value=lambda r: r.wall_temp(),
    ),
    RoomDescription(
        key="taupunkt", translation_key="dew_point", device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT, native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        suggested_display_precision=1, value=lambda r: r.dew_point(),
    ),
    RoomDescription(
        key="absolute_feuchte", translation_key="absolute_humidity",
        state_class=SensorStateClass.MEASUREMENT, native_unit_of_measurement=ABS,
        suggested_display_precision=1, value=lambda r: r.absolute(),
    ),
    RoomDescription(
        key="kritisch_heute", translation_key="critical_today", device_class=SensorDeviceClass.DURATION,
        state_class=SensorStateClass.TOTAL_INCREASING, native_unit_of_measurement=UnitOfTime.HOURS,
        suggested_display_precision=1, value=lambda r: r.crit_hours_today(),
    ),
    RoomDescription(
        key="kritisch_7_tage", translation_key="critical_7d", device_class=SensorDeviceClass.DURATION,
        state_class=SensorStateClass.MEASUREMENT, native_unit_of_measurement=UnitOfTime.HOURS,
        suggested_display_precision=1, value=lambda r: r.mean_crit_7d(),
    ),
)
VENT_SENSORS = (
    RoomDescription(
        key="lueftungen_heute", translation_key="ventilations_today",
        state_class=SensorStateClass.TOTAL_INCREASING, value=lambda r: r.state["vents"],
    ),
    RoomDescription(
        key="lueftdauer_heute", translation_key="ventilation_time_today",
        device_class=SensorDeviceClass.DURATION, state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfTime.MINUTES, suggested_display_precision=0,
        value=lambda r: round(r.state["vent_secs"] / 60, 1),
    ),
)
OUTDOOR_SENSORS = (
    OutdoorDescription(
        key="aussen_absolut", translation_key="outdoor_absolute",
        state_class=SensorStateClass.MEASUREMENT, native_unit_of_measurement=ABS,
        suggested_display_precision=1, value=lambda m: m.outdoor_absolute(),
    ),
    OutdoorDescription(
        key="aussen_bei_20", translation_key="outdoor_at_20", device_class=SensorDeviceClass.HUMIDITY,
        state_class=SensorStateClass.MEASUREMENT, native_unit_of_measurement=PERCENTAGE,
        suggested_display_precision=0, value=lambda m: m.outdoor_at_20(),
    ),
)


async def async_setup_entry(hass: HomeAssistant, entry: SchimmelConfigEntry,
                            async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    manager = entry.runtime_data
    for sid, room in manager.rooms.items():
        device = DeviceInfo(identifiers={(DOMAIN, sid)}, name=f"Schimmelwächter {room.name}",
                            manufacturer="Schimmelwächter", model="Raum")
        descriptions = list(ROOM_SENSORS) + (list(VENT_SENSORS) if room.windows else [])
        async_add_entities([RoomSensor(room, d, device) for d in descriptions], config_subentry_id=sid)
    if manager.outdoor_humidity_entity:
        device = DeviceInfo(identifiers={(DOMAIN, entry.entry_id)}, name="Schimmelwächter Außenluft",
                            manufacturer="Schimmelwächter", model="Außenluft")
        async_add_entities([OutdoorSensor(manager, d, device, entry.entry_id) for d in OUTDOOR_SENSORS])


class _Base(SensorEntity):
    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, manager: Manager) -> None:
        self._manager = manager

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self._manager.add_listener(self._update))

    @callback
    def _update(self) -> None:
        self.async_write_ha_state()


class RoomSensor(_Base):
    _unrecorded_attributes = frozenset({"verlauf", "hinweise"})
    entity_description: RoomDescription

    def __init__(self, room: Room, description: RoomDescription, device: DeviceInfo) -> None:
        super().__init__(room.manager)
        self._room = room
        self.entity_description = description
        self._attr_device_info = device
        self._attr_unique_id = f"{room.sid}_{description.key}"

    @property
    def native_value(self) -> Any:
        return self.entity_description.value(self._room)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        attrs = self.entity_description.attrs
        return attrs(self._room) if attrs else None


class OutdoorSensor(_Base):
    entity_description: OutdoorDescription

    def __init__(self, manager: Manager, description: OutdoorDescription, device: DeviceInfo,
                 entry_id: str) -> None:
        super().__init__(manager)
        self.entity_description = description
        self._attr_device_info = device
        self._attr_unique_id = f"{entry_id}_{description.key}"

    @property
    def native_value(self) -> Any:
        return self.entity_description.value(self._manager)
