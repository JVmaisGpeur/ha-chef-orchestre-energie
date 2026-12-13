"""Date et heure choisies pour la charge complète (v1.4.12)."""

from __future__ import annotations

from datetime import datetime

from homeassistant.components.datetime import DateTimeEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .entity import ChefEntity


async def async_setup_entry(
    hass: HomeAssistant, entry, async_add_entities: AddEntitiesCallback
) -> None:
    async_add_entities([FullChargeAt(entry.runtime_data, "full_charge_at")])


class FullChargeAt(ChefEntity, DateTimeEntity):
    """Régler la date choisit aussi « À la date choisie » dans la charge complète."""

    _attr_icon = "mdi:battery-clock"

    @property
    def native_value(self) -> datetime | None:
        return self.orch.fullcharge.at

    async def async_set_value(self, value: datetime) -> None:
        await self.orch.async_set_full_charge("scheduled", value)
