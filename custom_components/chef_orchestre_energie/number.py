"""Réglages à chaud : seuil de rentabilité, réserve, niveaux et puissances."""

from __future__ import annotations

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .entity import ChefEntity
from .levels import POWER_KEYS


async def async_setup_entry(
    hass: HomeAssistant, entry, async_add_entities: AddEntitiesCallback
) -> None:
    orch = entry.runtime_data
    async_add_entities(
        [
            GainThreshold(orch, "gain_threshold"),
            ReserveSoc(orch, "reserve_soc"),
            LevelMax(orch, "level_max"),
            FullChargePower(orch, "full_charge_power"),
            *(PowerSetting(orch, key) for key in POWER_KEYS),
        ]
    )


class GainThreshold(ChefEntity, NumberEntity):
    _attr_native_min_value = 0.0
    _attr_native_max_value = 1.0
    _attr_native_step = 0.005
    _attr_native_unit_of_measurement = "EUR/kWh"
    _attr_mode = NumberMode.BOX

    @property
    def native_value(self) -> float:
        return self.orch.gain_threshold

    async def async_set_native_value(self, value: float) -> None:
        await self.orch.async_set_gain_threshold(value)


class ReserveSoc(ChefEntity, NumberEntity):
    """Réserve voulue (v1.6.0) : jamais écrite dans les batteries, gardée d'un jour à l'autre."""

    _attr_native_min_value = 0
    _attr_native_max_value = 100
    _attr_native_step = 1
    _attr_native_unit_of_measurement = "%"
    _attr_mode = NumberMode.SLIDER

    @property
    def native_value(self) -> float:
        return self.orch.reserve_soc

    async def async_set_native_value(self, value: float) -> None:
        await self.orch.async_set_reserve_soc(value)


class LevelMax(ChefEntity, NumberEntity):
    """Niveau où la charge s'arrête aujourd'hui ; revient seul à 100 % avant les heures creuses."""

    _attr_native_min_value = 10
    _attr_native_max_value = 100
    _attr_native_step = 1
    _attr_native_unit_of_measurement = "%"
    _attr_mode = NumberMode.SLIDER

    @property
    def available(self) -> bool:
        return self.orch.ceilings_ok

    @property
    def native_value(self) -> float:
        return self.orch.levels.level_max

    async def async_set_native_value(self, value: float) -> None:
        await self.orch.async_set_level_max(value)


class PowerSetting(ChefEntity, NumberEntity):
    """Puissance minimale ou maximale voulue ; 0 W et le maximum veulent dire « sans effet »."""

    _attr_native_min_value = 0
    _attr_native_step = 50
    _attr_native_unit_of_measurement = "W"
    _attr_mode = NumberMode.BOX

    def __init__(self, orch, key: str) -> None:
        super().__init__(orch, key)
        self._key = key

    @property
    def available(self) -> bool:
        return self.orch.power_top(self._key) is not None

    @property
    def native_max_value(self) -> float:
        return self.orch.power_top(self._key) or 2400.0

    @property
    def native_value(self) -> float | None:
        return self.orch.power_setting(self._key)

    async def async_set_native_value(self, value: float) -> None:
        await self.orch.async_set_power(self._key, value)


class FullChargePower(ChefEntity, NumberEntity):
    """Puissance de la charge complète (v1.4.12) ; au maximum, pleine puissance."""

    _attr_native_min_value = 300
    _attr_native_step = 50
    _attr_native_unit_of_measurement = "W"
    _attr_mode = NumberMode.SLIDER
    _attr_icon = "mdi:battery-charging-high"

    @property
    def available(self) -> bool:
        return self.orch.full_charge_power_max is not None

    @property
    def native_max_value(self) -> float:
        return max(300.0, self.orch.full_charge_power_max or 2400.0)

    @property
    def native_value(self) -> float | None:
        return self.orch.full_charge_power_w or self.orch.full_charge_power_max

    async def async_set_native_value(self, value: float) -> None:
        await self.orch.async_set_full_charge_power(value)
