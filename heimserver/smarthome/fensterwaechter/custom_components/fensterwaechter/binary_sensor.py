"""Melder „Fenster offen“ je Raum."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import FensterConfigEntry
from .const import DOMAIN
from .room import Room


def room_device(room: Room) -> DeviceInfo:
    return DeviceInfo(identifiers={(DOMAIN, room.sid)}, name=f"Fensterwächter {room.name}",
                      manufacturer="Fensterwächter", model="Raum")


async def async_setup_entry(hass: HomeAssistant, entry: FensterConfigEntry,
                            async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    for sid, room in entry.runtime_data.rooms.items():
        async_add_entities([WindowOpen(room)], config_subentry_id=sid)


class WindowOpen(BinarySensorEntity):
    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_translation_key = "window_open"
    _attr_device_class = BinarySensorDeviceClass.WINDOW

    def __init__(self, room: Room) -> None:
        self._room = room
        self._attr_unique_id = f"{room.sid}_window_open"
        self._attr_device_info = room_device(room)

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self._room.manager.add_listener(self._update))

    @callback
    def _update(self) -> None:
        self.async_write_ha_state()

    @property
    def is_on(self) -> bool:
        return self._room.state["open"]

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return self._room.attributes()
