"""v1.4.8 (D1) : « Télécharger les diagnostics » sur l'entrée du Chef d'orchestre.

Le fichier suffit à refaire l'analyse prévu / réel sans lire `.storage` : journal des
prévisions, profil de consommation, niveau et ombres du solaire, rendement, plan en cours
et sources trouvées (par rôle).

Vie privée : ce sont les données de la maison. Rien n'est envoyé : le fichier n'est créé
que sur demande de l'utilisateur. Noms d'entités, identifiants d'appareils et d'entrées,
service de notification, caméra et noms des consommateurs sont masqués.
Module sans import de Home Assistant (testé à part).
"""

from __future__ import annotations

from dataclasses import asdict, is_dataclass
from datetime import date, datetime, time
from typing import Any

REDACTED = "**REDACTED**"

# Réglages dont la valeur est un choix de l'intégration (jamais un nom propre à la maison)
SAFE_CHOICES = {
    "profile",
    "tempo_assumption",
    "charge_timing",
    "router_priority",
    "wear_source",
    "notify_level",
    "snow_risk",
    "snow_order",
    "day_start",
    "usage",
    "kind",
    # v1.5.0 : messages
    "category",
    "morning_when",
    "morning_time",
    "morning_days",
    "channel_morning",
    "channel_monthly",
    "channel_drift",
    "channel_plan",
    "channel_alerts",
}


def redact(value: Any, key: str | None = None) -> Any:
    """Masque tout texte libre ou identifiant ; garde nombres, booléens et choix connus."""
    if isinstance(value, dict):
        return {k: redact(v, k) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact(v, key) for v in value]
    if isinstance(value, str):
        if key in SAFE_CHOICES or value == "":
            return value
        return REDACTED
    return value


def jsonable(value: Any) -> Any:
    """Dates en ISO 8601, dataclasses en dictionnaires, ensembles en listes."""
    if is_dataclass(value) and not isinstance(value, type):
        return jsonable(asdict(value))
    if isinstance(value, dict):
        return {str(k): jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [jsonable(v) for v in value]
    if isinstance(value, (datetime, date, time)):
        return value.isoformat()
    if isinstance(value, float):
        return round(value, 4)
    return value


def sources_by_role(orch: Any) -> dict[str, Any]:
    """Sources trouvées, décrites par leur rôle et jamais par leur nom d'entité."""
    cfg = orch.cfg
    loads = cfg.get("loads") or []
    return {
        "battery": bool(getattr(orch, "sources_ok", False)),
        "battery_units": len(getattr(orch, "units", []) or []),
        "tariff": bool(getattr(orch, "tariff_ok", False)),
        "solar_forecast_entries": len(cfg.get("solar_entry_ids") or []),
        "solar_actual": bool(getattr(orch, "_solar_actual_ids", None)),
        "consumption_source": getattr(orch, "consumption_source", None),
        "excluded_loads": sum(1 for l in loads if not l.get("battery_powered", True)),
        "excluded_loads_with_meter": sum(1 for l in loads if not l.get("battery_powered", True) and l.get("energy_sensor")),
        "routers": len(cfg.get("routers") or []),
        "provenance": bool(getattr(orch, "provenance_ok", False)),
        "wear_source": getattr(orch, "wear_source", None),
        "weather": bool(cfg.get("weather_entity")),
        "camera": bool(cfg.get("snow_camera")),
    }


def build(orch: Any, version: str | None) -> dict[str, Any]:
    """Contenu du fichier de diagnostics."""
    profile = orch.profile
    plan = orch.plan
    plan_data = None
    if plan is not None:
        plan_data = jsonable(plan)
    journal = orch.journal
    precision = {k: v for k, v in orch.precision_attributes().items() if k not in ("camera_entity", "camera_zones")}
    return jsonable(
        {
            "version": version,
            "options": redact(dict(orch.cfg)),
            "journal": {**journal.dump(), "migrated": list(journal.migrated)},
            "consumption_profile": {
                "source": profile.source,
                "days_of_data": profile.days_of_data,
                "reliability": profile.reliability,
                "daily_kwh_entered": profile.daily_kwh_fallback,
                "early_daily_kwh": profile.early_daily,
                "hourly": profile.hourly,
                "dropped_hours": getattr(orch, "dropped_hours", None),
            },
            "solar": {
                "level": orch.solar_factor,
                **orch.solar_attributes(),
                "peak_kwh": journal.peak_kwh,
            },
            "efficiency": {
                "configured": orch.efficiency,
                "used": orch.efficiency_used,
                "measured": orch.measured_efficiency,
                "basis": orch.efficiency_basis,
                "measured_raw": orch.measured_raw,
                "provisional": getattr(orch, "efficiency_provisional", False),
                "charge_efficiency": orch.eta_charge,
                "discharge_efficiency": orch.eta_discharge,
                "cycles": orch.cycle_info,
            },
            "confidence": orch.confidence_attributes(),
            "precision": precision,
            "red_day": getattr(orch, "red_info", None),
            "missing": list(getattr(orch, "missing", []) or []),
            "plan": plan_data,
            "sources": sources_by_role(orch),
        }
    )


async def async_get_config_entry_diagnostics(hass: Any, entry: Any) -> dict[str, Any]:
    orch = getattr(entry, "runtime_data", None)
    from homeassistant.loader import async_get_integration

    integration = await async_get_integration(hass, entry.domain)
    version = str(integration.version) if integration.version else None
    if orch is None:
        return {"version": version, "loaded": False}
    return build(orch, version)
