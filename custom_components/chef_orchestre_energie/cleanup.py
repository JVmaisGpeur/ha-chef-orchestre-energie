"""Nettoyage automatique (v1.6.1) : rien d'inutile ne reste après une mise à jour ou une suppression.

SEE retire seul ce qu'il a créé. Les scripts et automatisations appartiennent à l'utilisateur :
ils ne sont jamais modifiés, un message dans Réparations nomme ceux qui appellent un service retiré.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.start import async_at_started

from .const import DOMAIN, OBSOLETE_OPTIONS, REMOVED_SERVICES

CHECK_INTERVAL = timedelta(minutes=15)


def calls_service(config: Any, services: Iterable[str]) -> bool:
    """Vrai si une action, même imbriquée (si, choix, répétition…), appelle un de ces services."""
    wanted = tuple(services)
    if isinstance(config, dict):
        # « service » est l'ancien nom de « action », toujours accepté par Home Assistant
        for key in ("action", "service"):
            name = config.get(key)
            if isinstance(name, str) and name.strip().lower() in wanted:
                return True
        return any(calls_service(value, wanted) for value in config.values())
    if isinstance(config, (list, tuple)):
        return any(calls_service(value, wanted) for value in config)
    return False


def without_obsolete(options: dict[str, Any]) -> dict[str, Any]:
    """Les mêmes options, sans celles qui ne servent plus."""
    return {key: value for key, value in options.items() if key not in OBSOLETE_OPTIONS}


def _users_of_removed_services(hass: HomeAssistant) -> list[str]:
    """Scripts et automatisations qui appellent encore un service retiré de SEE."""
    services = tuple(f"{DOMAIN}.{name}" for name in REMOVED_SERVICES)
    found = []
    for domain in ("script", "automation"):
        component = hass.data.get(domain)
        for entity in list(getattr(component, "entities", ())):
            if calls_service(getattr(entity, "raw_config", None), services):
                found.append(f"{entity.name or entity.entity_id} ({entity.entity_id})")
    return sorted(found)


@callback
def async_watch_removed_services(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Nomme dans Réparations ce qui est à retirer ; le message part seul une fois que c'est fait."""
    issue_id = f"{entry.entry_id}_removed_service"

    @callback
    def _check(_now: Any = None) -> None:
        users = _users_of_removed_services(hass)
        if not users:
            ir.async_delete_issue(hass, DOMAIN, issue_id)
            return
        ir.async_create_issue(
            hass,
            DOMAIN,
            issue_id,
            is_fixable=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key="removed_service",
            translation_placeholders={
                "users": ", ".join(users),
                "services": ", ".join(f"{DOMAIN}.{name}" for name in REMOVED_SERVICES),
            },
        )

    entry.async_on_unload(async_at_started(hass, _check))
    entry.async_on_unload(async_track_time_interval(hass, _check, CHECK_INTERVAL))


@callback
def async_delete_issues(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Tous les messages de cette entrée dans Réparations."""
    prefix = f"{entry.entry_id}_"
    for domain, issue_id in list(ir.async_get(hass).issues):
        if domain == DOMAIN and issue_id.startswith(prefix):
            ir.async_delete_issue(hass, DOMAIN, issue_id)
