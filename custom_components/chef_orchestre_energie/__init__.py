"""SEE, superviseur d'énergie électrique (ex-Chef d'orchestre énergie) : pilote les batteries selon les tarifs et le soleil."""

from __future__ import annotations

from pathlib import Path

import voluptuous as vol

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.storage import Store
from homeassistant.loader import async_get_integration

from .const import (
    CARD_DEVICES_MAX,
    DOMAIN,
    FULL_CHARGE_OPTIONS,
    NAME,
    OLD_NAME,
    PLATFORMS,
    SERVICE_FORCE_NIGHT,
    SERVICE_FULL_CHARGE,
    SERVICE_CAMERA_ZONES,
    SERVICE_CANCEL_FORCING,
    SERVICE_FORCE_CAR,
    SERVICE_FORCE_CHARGE,
    SERVICE_FORCE_HEATING,
    SERVICE_SET_CARD_DEVICES,
    SERVICE_DISMISS_SOLAR_NOTICE,
    SERVICE_RECALCULATE,
    SERVICE_SNOW_ANSWER,
    SERVICE_SEND_MESSAGE,
    MESSAGE_TYPES,
    OBSOLETE_OPTIONS,
    STORE_VERSION,
)
from .cleanup import async_delete_issues, async_watch_removed_services, without_obsolete
from .car_control import async_stop_removed
from .forcing import KINDS, WATER_MAX_C, WATER_MIN_C
from .manager import Orchestrator

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

SCHEMA_RECALCULATE = vol.Schema({vol.Optional("config_entry_id"): cv.string})
SCHEMA_FORCE_NIGHT = vol.Schema(
    {
        vol.Optional("config_entry_id"): cv.string,
        vol.Required("mode"): vol.In(["charge", "idle"]),
        vol.Optional("target_soc"): vol.All(vol.Coerce(float), vol.Range(min=0, max=100)),
    }
)

SCHEMA_FULL_CHARGE = vol.Schema(
    {
        vol.Optional("config_entry_id"): cv.string,
        vol.Required("when"): vol.In(FULL_CHARGE_OPTIONS),
        # v1.4.12 : départ (pour « scheduled ») et puissance
        vol.Optional("at"): cv.datetime,
        vol.Optional("power_w"): vol.All(vol.Coerce(float), vol.Range(min=300, max=20000)),
    }
)

# v1.5.0
SCHEMA_SEND_MESSAGE = vol.Schema(
    {vol.Optional("config_entry_id"): cv.string, vol.Required("message"): vol.In(MESSAGE_TYPES)}
)
# v1.4.2
SCHEMA_SNOW_ANSWER = vol.Schema(
    {vol.Optional("config_entry_id"): cv.string, vol.Required("answer"): vol.In(["yes", "no"])}
)
# v1.6.0 : forçages et appareils de la carte
FORCE_POWER = vol.All(vol.Coerce(float), vol.Range(min=300, max=20000))
SCHEMA_FORCE_CHARGE = vol.Schema(
    {
        vol.Optional("config_entry_id"): cv.string,
        vol.Required("target_soc"): vol.All(vol.Coerce(float), vol.Range(min=10, max=100)),
        vol.Optional("at"): cv.datetime,
        vol.Optional("power_w"): FORCE_POWER,
        vol.Optional("solar_only", default=False): cv.boolean,  # v1.7.0
    }
)
SCHEMA_FORCE_HEATING = vol.Schema(
    {
        vol.Optional("config_entry_id"): cv.string,
        vol.Optional("device_id"): cv.string,
        vol.Required("temperature"): vol.All(vol.Coerce(float), vol.Range(min=WATER_MIN_C, max=WATER_MAX_C)),
        vol.Optional("at"): cv.datetime,
        vol.Optional("power_w"): FORCE_POWER,
        vol.Optional("solar_only", default=False): cv.boolean,  # v1.7.0
    }
)
# v1.8.0
SCHEMA_FORCE_CAR = vol.Schema(
    {
        vol.Optional("config_entry_id"): cv.string,
        vol.Optional("entity_id"): cv.entity_id,
        vol.Required("target_soc"): vol.All(vol.Coerce(float), vol.Range(min=10, max=100)),
        vol.Optional("at"): cv.datetime,
        vol.Optional("power_w"): FORCE_POWER,
        vol.Optional("solar_only", default=False): cv.boolean,
        vol.Optional("battery_help", default=False): cv.boolean,
    }
)
SCHEMA_CANCEL_FORCING = vol.Schema(
    {vol.Optional("config_entry_id"): cv.string, vol.Optional("what"): vol.All(cv.ensure_list, [vol.In(KINDS)])}
)
SCHEMA_SET_CARD_DEVICES = vol.Schema(
    {
        vol.Optional("config_entry_id"): cv.string,
        vol.Required("devices"): vol.All(cv.ensure_list, [cv.entity_id], vol.Length(max=CARD_DEVICES_MAX)),
    }
)
ZONE = vol.Schema(
    {
        vol.Required("x"): vol.All(vol.Coerce(float), vol.Range(min=0, max=100)),
        vol.Required("y"): vol.All(vol.Coerce(float), vol.Range(min=0, max=100)),
        vol.Required("w"): vol.All(vol.Coerce(float), vol.Range(min=0.5, max=100)),
        vol.Required("h"): vol.All(vol.Coerce(float), vol.Range(min=0.5, max=100)),
        vol.Required("kind"): vol.In(["panels", "ground"]),
    }
)
SCHEMA_CAMERA_ZONES = vol.Schema(
    {vol.Optional("config_entry_id"): cv.string, vol.Required("zones"): vol.All(cv.ensure_list, [ZONE])}
)

type ChefConfigEntry = ConfigEntry[Orchestrator]

FRONTEND = Path(__file__).parent / "frontend"
# Carte détaillée du plan (D7) et carte Énergie (E3)
CARDS = ("chef-orchestre-card.js", "chef-orchestre-energie-card.js")


def _targets(hass: HomeAssistant, call: ServiceCall) -> list[Orchestrator]:
    wanted = call.data.get("config_entry_id")
    found = [
        e.runtime_data
        for e in hass.config_entries.async_entries(DOMAIN)
        if isinstance(getattr(e, "runtime_data", None), Orchestrator)
        and (not wanted or e.entry_id == wanted)
    ]
    if not found:
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="no_orchestrator"
        )
    return found


async def async_setup(hass: HomeAssistant, config) -> bool:
    # Carte Lovelace servie et chargée automatiquement ; ?v= force le rechargement après mise à jour
    integration = await async_get_integration(hass, DOMAIN)
    await hass.http.async_register_static_paths(
        [StaticPathConfig(f"/{DOMAIN}/{name}", str(FRONTEND / name), cache_headers=False) for name in CARDS]
    )
    for name in CARDS:
        add_extra_js_url(hass, f"/{DOMAIN}/{name}?v={integration.version}")

    async def _recalculate(call: ServiceCall) -> None:
        for orch in _targets(hass, call):
            await orch.async_check_sources()
            await orch.async_update_plan()

    async def _force_night(call: ServiceCall) -> None:
        for orch in _targets(hass, call):
            await orch.async_force_night(call.data["mode"], call.data.get("target_soc"))

    hass.services.async_register(DOMAIN, SERVICE_RECALCULATE, _recalculate, SCHEMA_RECALCULATE)
    hass.services.async_register(DOMAIN, SERVICE_FORCE_NIGHT, _force_night, SCHEMA_FORCE_NIGHT)

    async def _full_charge(call: ServiceCall) -> None:
        for orch in _targets(hass, call):
            await orch.async_set_full_charge(call.data["when"], call.data.get("at"), call.data.get("power_w"))

    hass.services.async_register(DOMAIN, SERVICE_FULL_CHARGE, _full_charge, SCHEMA_FULL_CHARGE)

    # v1.4.2 : réponse « neige sur les panneaux », zones de la caméra, information du solaire
    async def _snow_answer(call: ServiceCall) -> None:
        for orch in _targets(hass, call):
            await orch.async_snow_answer(call.data["answer"])

    async def _camera_zones(call: ServiceCall) -> None:
        for orch in _targets(hass, call):
            await orch.async_set_camera_zones(call.data["zones"])

    async def _dismiss(call: ServiceCall) -> None:
        for orch in _targets(hass, call):
            await orch.async_dismiss_solar_notice()

    hass.services.async_register(DOMAIN, SERVICE_SNOW_ANSWER, _snow_answer, SCHEMA_SNOW_ANSWER)
    hass.services.async_register(DOMAIN, SERVICE_CAMERA_ZONES, _camera_zones, SCHEMA_CAMERA_ZONES)
    hass.services.async_register(DOMAIN, SERVICE_DISMISS_SOLAR_NOTICE, _dismiss, SCHEMA_RECALCULATE)

    # v1.5.0 : conseil du matin, bilan du mois ou recherche des dérives, tout de suite
    async def _send_message(call: ServiceCall) -> None:
        for orch in _targets(hass, call):
            kind = call.data["message"]
            if kind == "morning":
                await orch.messenger.async_morning(force=True)
            elif kind == "monthly":
                await orch.messenger.async_monthly(force=True)
            else:
                await orch.messenger.async_check_drift(force=True)

    hass.services.async_register(DOMAIN, SERVICE_SEND_MESSAGE, _send_message, SCHEMA_SEND_MESSAGE)

    # v1.6.0 : « Charger la batterie », « Chauffer l'eau » et appareils montrés dans les flux
    async def _force_charge(call: ServiceCall) -> None:
        for orch in _targets(hass, call):
            await orch.async_force_charge(
                call.data["target_soc"], call.data.get("at"), call.data.get("power_w"), call.data["solar_only"]
            )

    async def _force_heating(call: ServiceCall) -> None:
        for orch in _targets(hass, call):
            await orch.async_force_heating(
                call.data["temperature"], call.data.get("at"), call.data.get("power_w"), call.data.get("device_id"),
                call.data["solar_only"],
            )

    async def _force_car(call: ServiceCall) -> None:
        for orch in _targets(hass, call):
            await orch.async_force_car(
                call.data["target_soc"], call.data.get("at"), call.data.get("power_w"), call.data.get("entity_id"),
                call.data["solar_only"], call.data["battery_help"],
            )

    async def _cancel_forcing(call: ServiceCall) -> None:
        for orch in _targets(hass, call):
            await orch.async_cancel_forcing(call.data.get("what"))

    async def _set_card_devices(call: ServiceCall) -> None:
        for orch in _targets(hass, call):
            await orch.async_set_card_devices(call.data["devices"])

    hass.services.async_register(DOMAIN, SERVICE_FORCE_CHARGE, _force_charge, SCHEMA_FORCE_CHARGE)
    hass.services.async_register(DOMAIN, SERVICE_FORCE_HEATING, _force_heating, SCHEMA_FORCE_HEATING)
    hass.services.async_register(DOMAIN, SERVICE_FORCE_CAR, _force_car, SCHEMA_FORCE_CAR)
    hass.services.async_register(DOMAIN, SERVICE_CANCEL_FORCING, _cancel_forcing, SCHEMA_CANCEL_FORCING)
    hass.services.async_register(DOMAIN, SERVICE_SET_CARD_DEVICES, _set_card_devices, SCHEMA_SET_CARD_DEVICES)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ChefConfigEntry) -> bool:
    if entry.title == OLD_NAME:
        # v1.4.12 : nouveau nom ; un titre choisi par l'utilisateur n'est jamais touché
        hass.config_entries.async_update_entry(entry, title=NAME)
    orch = Orchestrator(hass, entry)
    entry.runtime_data = orch
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    await orch.async_start()
    if any(key in OBSOLETE_OPTIONS for key in (*entry.data, *entry.options)):
        # v1.6.1 : la réserve de départ est d'abord mémorisée par SEE, puis l'option est retirée
        await orch.async_save_now()
        hass.config_entries.async_update_entry(
            entry, data=without_obsolete(entry.data), options=without_obsolete(entry.options)
        )
    async_watch_removed_services(hass, entry)
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ChefConfigEntry) -> bool:
    ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if ok:
        await entry.runtime_data.async_stop()
    return ok


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """v1.6.1 : intégration supprimée, ses données et ses messages dans Réparations partent aussi."""
    store = Store(hass, STORE_VERSION, f"{DOMAIN}.{entry.entry_id}")
    await async_stop_removed(hass, await store.async_load())  # v1.8.0
    await store.async_remove()
    async_delete_issues(hass, entry)


async def _async_reload(hass: HomeAssistant, entry: ChefConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)
