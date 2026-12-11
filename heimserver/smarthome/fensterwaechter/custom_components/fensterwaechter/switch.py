"""Schalter „Fensterwächter aktiv“ je Raum."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import FensterConfigEntry
from .binary_sensor import room_device
from .room import Room


async def async_setup_entry(hass: HomeAssistant, entry: FensterConfigEntry,
                            async_add_entities: AddConfigEntryEntitiesCallback) -> None:
    for sid, room in entry.runtime_data.rooms.items():
        async_add_entities([Active(room)], config_subentry_id=sid)


class Active(SwitchEntity):
    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_translation_key = "active"
    _attr_icon = "mdi:window-open-variant"

    def __init__(self, room: Room) -> None:
        self._room = room
        self._attr_unique_id = f"{room.sid}_active"
        self._attr_device_info = room_device(room)

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self._room.manager.add_listener(self._update))

    @callback
    def _update(self) -> None:
        self.async_write_ha_state()

    @property
    def is_on(self) -> bool:
        return self._room.enabled

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._room.async_set_enabled(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._room.async_set_enabled(False)
