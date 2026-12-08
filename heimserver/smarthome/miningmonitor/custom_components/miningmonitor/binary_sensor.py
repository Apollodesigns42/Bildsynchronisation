"""Online- und Problem-Melder."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import MiningConfigEntry
from .entity import MiningEntity, miner_device, total_device
from .hub import Hub, Miner


async def async_setup_entry(
    hass: HomeAssistant, entry: MiningConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    hub = entry.runtime_data
    for sid, miner in hub.miners.items():
        async_add_entities(
            [MinerOnline(hub, miner), MinerProblem(hub, miner)], config_subentry_id=sid
        )
    async_add_entities([TotalProblem(hub, entry.entry_id)])


class MinerOnline(MiningEntity, BinarySensorEntity):
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY

    def __init__(self, hub: Hub, miner: Miner) -> None:
        super().__init__(hub, "online", miner_device(miner), f"{miner.sid}_online")
        self._miner = miner

    @property
    def is_on(self) -> bool:
        return self._miner.online


class MinerProblem(MiningEntity, BinarySensorEntity):
    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    def __init__(self, hub: Hub, miner: Miner) -> None:
        super().__init__(hub, "problem", miner_device(miner), f"{miner.sid}_problem")
        self._miner = miner

    @property
    def is_on(self) -> bool:
        return bool(self._hub.problems(self._miner))

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"gruende": self._hub.problems(self._miner)}


class TotalProblem(MiningEntity, BinarySensorEntity):
    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    def __init__(self, hub: Hub, entry_id: str) -> None:
        super().__init__(hub, "total_problem", total_device(entry_id), f"{entry_id}_problem")

    @property
    def is_on(self) -> bool:
        return bool(self._hub.all_problems())

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        problems = self._hub.all_problems()
        return {"gruende": problems, "anzahl": len(problems)}
