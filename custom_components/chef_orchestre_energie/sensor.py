"""Capteurs : le plan de la nuit, ses raisons et ce qu'il rapporte."""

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
from homeassistant.const import PERCENTAGE, EntityCategory, UnitOfEnergy, UnitOfPower
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .consumption import RELIABILITIES
from .days import days as days_of
from .entity import ChefEntity
from .manager import Orchestrator
from .planner import PLAN_STATES, Plan


def _reliability(o: Orchestrator) -> str:
    """Valeurs inchangées (contrat) ; « bonne » seulement quand la confiance est « fiable » (v1.4.2)."""
    value = o.profile.reliability
    c = o.confidence_info
    if value == "good" and c is not None and c.note not in ("reliable", "learning"):
        return "medium"
    return value


@dataclass(frozen=True, kw_only=True)
class ChefSensorDescription(SensorEntityDescription):
    value_fn: Callable[[Orchestrator, Plan | None], Any]


def _p(attr: str, digits: int = 2):
    def fn(_o: Orchestrator, plan: Plan | None):
        if plan is None:
            return None
        v = getattr(plan, attr)
        return round(v, digits) if isinstance(v, float) else v

    return fn


KWH = {
    "native_unit_of_measurement": UnitOfEnergy.KILO_WATT_HOUR,
    "device_class": SensorDeviceClass.ENERGY,
    "suggested_display_precision": 1,
}

SENSORS: tuple[ChefSensorDescription, ...] = (
    ChefSensorDescription(
        key="night_plan",
        device_class=SensorDeviceClass.ENUM,
        options=PLAN_STATES,
        value_fn=lambda o, p: p.state if p else None,
    ),
    ChefSensorDescription(key="energy_to_charge", value_fn=_p("grid_energy_kwh"), **KWH),
    ChefSensorDescription(
        key="target_soc",
        native_unit_of_measurement=PERCENTAGE,
        value_fn=lambda o, p: p.target_soc if p else None,
    ),
    ChefSensorDescription(
        key="charge_start",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=lambda o, p: p.charge_start if p else None,
    ),
    ChefSensorDescription(key="forecast_consumption", value_fn=_p("consumption_kwh"), **KWH),
    ChefSensorDescription(key="peak_need", value_fn=_p("peak_need_kwh"), **KWH),
    ChefSensorDescription(key="forecast_solar", value_fn=_p("solar_kwh"), **KWH),
    ChefSensorDescription(
        key="forecast_gain",
        native_unit_of_measurement="EUR",
        device_class=SensorDeviceClass.MONETARY,
        suggested_display_precision=2,
        value_fn=_p("forecast_gain_eur"),
    ),
    ChefSensorDescription(
        key="monthly_savings",
        native_unit_of_measurement="EUR",
        device_class=SensorDeviceClass.MONETARY,
        state_class=SensorStateClass.TOTAL,
        suggested_display_precision=2,
        value_fn=lambda o, p: round(o.monthly_savings, 2),
    ),
    ChefSensorDescription(
        key="measured_efficiency",
        native_unit_of_measurement=PERCENTAGE,
        entity_category=EntityCategory.DIAGNOSTIC,
        suggested_display_precision=0,
        value_fn=lambda o, p: round(o.efficiency_used * 100, 1),
    ),
    ChefSensorDescription(
        key="board_power",
        native_unit_of_measurement=UnitOfPower.WATT,
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda o, p: None if o.board_power_w is None else round(o.board_power_w),
    ),
    ChefSensorDescription(
        key="forecast_reliability",
        device_class=SensorDeviceClass.ENUM,
        options=RELIABILITIES,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda o, p: _reliability(o),
    ),
    # v1.4.2 (Q2) : confiance mesurée sur les erreurs réelles
    ChefSensorDescription(
        key="forecast_confidence",
        native_unit_of_measurement=PERCENTAGE,
        suggested_display_precision=0,
        value_fn=lambda o, p: None if o.confidence_info is None else o.confidence_info.percent,
    ),
    # v1.4.8 (D2) : production prévue par jour civil, pour comparer au réel
    ChefSensorDescription(
        key="solar_today",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda o, p: _solar_day(o, 0),
        **KWH,
    ),
    ChefSensorDescription(
        key="solar_tomorrow",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda o, p: _solar_day(o, 1),
        **KWH,
    ),
)


def _solar_day(o: Orchestrator, offset: int) -> float | None:
    from datetime import timedelta

    from homeassistant.util import dt as dt_util

    day = (dt_util.now() + timedelta(days=offset)).date().isoformat()
    info = o.solar_days.get(day)
    return None if not info else info.get("used")


def _period(plan: Plan | None) -> dict[str, Any]:
    """D2 (v1.4.8) : période couverte par les prévisions du plan (prochaines heures pleines)."""
    if plan is None:
        return {"period_start": None, "period_end": None}
    return {
        "period_start": plan.window_end.isoformat() if plan.window_end else None,
        "period_end": plan.cover_end.isoformat() if plan.cover_end else None,
    }


# v1.4.0 (C1, C2) : créés seulement avec les capteurs de provenance de Zendure ≥ 1.7.0
COST_SENSORS: tuple[ChefSensorDescription, ...] = (
    ChefSensorDescription(
        key="charge_cost_month",
        native_unit_of_measurement="EUR",
        device_class=SensorDeviceClass.MONETARY,
        state_class=SensorStateClass.TOTAL,
        suggested_display_precision=2,
        value_fn=lambda o, p: round(o.charge_cost.cost_eur, 2),
    ),
    ChefSensorDescription(
        key="stock_energy_cost",
        native_unit_of_measurement="EUR/kWh",
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=3,
        value_fn=lambda o, p: o.stock_cost.price_stored(),
    ),
)


def _advice(o: Orchestrator, _p: Plan | None) -> str | None:
    a = o.messenger.advice
    return None if not a else str(a.get("text") or "")[:255]


def _report(o: Orchestrator, _p: Plan | None) -> str | None:
    r = o.messenger.report
    return None if not r else r.get("month")


# v1.5.0 (spécification 1.7.0) : conseil du jour et bilan du mois, texte complet en attribut
MESSAGE_SENSORS: tuple[ChefSensorDescription, ...] = (
    ChefSensorDescription(key="daily_advice", icon="mdi:lightbulb-on-outline", value_fn=_advice),
    ChefSensorDescription(key="monthly_report", icon="mdi:file-chart-outline", value_fn=_report),
)


async def async_setup_entry(
    hass: HomeAssistant, entry, async_add_entities: AddEntitiesCallback
) -> None:
    orch: Orchestrator = entry.runtime_data
    async_add_entities([ChefSensor(orch, d) for d in SENSORS + MESSAGE_SENSORS])
    from . import sources as src

    created: set[str] = set()

    @callback
    def add_full_charge_sensors() -> None:
        """Un capteur par batterie, y compris celles connues plus tard (Zendure chargé après nous)."""
        units = orch.units or src.battery_units(hass, orch.cfg["battery_device_id"])
        new = [dev for dev in units if dev not in created]
        created.update(new)
        if new:
            async_add_entities([FullChargeDaysSensor(orch, dev, src.device_name(hass, dev)) for dev in new])

    add_full_charge_sensors()
    orch.units_listener = add_full_charge_sensors

    cost_added = False

    @callback
    def add_cost_sensors() -> None:
        nonlocal cost_added
        if orch.provenance_ok and not cost_added:
            cost_added = True
            async_add_entities([ChefSensor(orch, d) for d in COST_SENSORS])

    add_cost_sensors()
    orch.provenance_listener = add_cost_sensors


class ChefSensor(ChefEntity, SensorEntity):
    entity_description: ChefSensorDescription
    _unrecorded_attributes = frozenset({"hourly_plan", "days", "solar_days"})

    def __init__(self, orch: Orchestrator, description: ChefSensorDescription) -> None:
        super().__init__(orch, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> Any:
        return self.entity_description.value_fn(self.orch, self.orch.plan)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        key = self.entity_description.key
        plan = self.orch.plan
        if key == "daily_advice":
            a = self.orch.messenger.advice or {}
            return {"text": a.get("text"), "date": a.get("date"), "by_ai": bool(a.get("ai")),
                    "sent": bool(a.get("sent")), "sent_at": a.get("at") if a.get("sent") else None,
                    "useful": a.get("useful"),
                    "received": [{"at": r.get("at"), "text": r.get("text"), "by_ai": bool(r.get("ai"))}
                                 for r in self.orch.messenger.received]}
        if key == "monthly_report":
            r = self.orch.messenger.report or {}
            return {"text": r.get("text"), "short": r.get("short"), "by_ai": bool(r.get("ai")),
                    "data": r.get("data"), "drift": self.orch.messenger.drift_found}
        if key == "night_plan":
            if plan is None:
                # Avant le premier calcul : la carte montre déjà le prix, le stockage et les routeurs
                return {
                    "missing": self.orch.missing,
                    "tariff_ok": self.orch.tariff_ok,
                    "tariff_entity": self.orch.tariff_entities.get("prix_actuel"),
                    "battery_ok": self.orch.sources_ok,
                    "routers": self.orch.router_status,
                    **self.orch.storage_attributes(),
                }
            return {
                "reason": plan.reason,
                "missing": self.orch.missing,
                "price_gap": plan.price_gap,
                "charge_end": plan.charge_end.isoformat() if plan.charge_end else None,
                "reserve_soc": plan.reserve_soc,  # v1.6.0 : réserve voulue, None sans réserve
                "user_min_soc": self.orch.user_soc.get("min"),
                "user_max_soc": self.orch.user_soc.get("max"),
                "applied_max_soc": 100 if self.orch.full_charge else self.orch.user_soc.get("max"),
                "full_charge": self.orch.full_charge,
                "gain_threshold": self.orch.gain_threshold,
                "efficiency": round(self.orch.efficiency_used, 3),
                "tariff_ok": self.orch.tariff_ok,
                "tariff_entity": self.orch.tariff_entities.get("prix_actuel"),
                "battery_ok": self.orch.sources_ok,
                "consumption_source": self.orch.consumption_source,
                "window_start": plan.window_start.isoformat() if plan.window_start else None,
                "window_end": plan.window_end.isoformat() if plan.window_end else None,
                "capacity_short": plan.capacity_short,
                "may_not_finish": plan.may_not_finish,
                "import_limit": self.orch.import_limit,
                # v1.3.0
                "battery_control": self.orch.battery_control,
                "ceilings_available": self.orch.ceilings_ok,
                "excluded_power": round(self.orch.excluded_w),
                "full_charge_planned": self.orch.fc_action,
                "full_charge_request": self.orch.fullcharge.request,
                "full_charge_units": self.orch.fc_units,
                "full_charge_late": self.orch.fc_alert,
                **self.orch.full_charge_now_estimate(),
                **self.orch.full_charge_attributes(),  # v1.4.12
                "calibrating": self.orch.calibrating_units,
                "router_priority": self.orch.cfg.get("router_priority"),
                "routers": self.orch.router_status,
                # v1.4.0 : usure (C4), provenance (C1/C2), prix de revente (C3)
                "wear": round(self.orch.wear_value, 4),
                "wear_source": self.orch.wear_source,
                "provenance_available": self.orch.provenance_ok,
                "resale_price": self.orch.resale_price,
                # v1.4.0 (P1) : nuit sur batterie quand le soleil de demain suffit
                "night_on_battery": plan.night_on_battery,
                "night_floor_soc": plan.night_floor_soc,
                "tomorrow_need_kwh": None if plan.next_peak_need_kwh is None else round(plan.next_peak_need_kwh, 2),
                "tomorrow_overflow_kwh": plan.next_peak_overflow_kwh,
                # v1.4.8 (D4) : énergie gardée pour un jour rouge proche
                "red_day": plan.red_day,
                "red_confirmed": plan.red_confirmed,
                "red_keep_kwh": plan.red_keep_kwh,
                # v1.4.2 : marge automatique (Q3), confiance (Q2), neige (Q5)
                **self.orch.precision_attributes(),
                **self.orch.storage_attributes(),  # v1.6.0 : bloc Stockage et forçages
                **self.orch.ev_attributes(),  # v1.4.11 : charges de voiture connues
                "confidence": self.orch.confidence_attributes(),
                "solar": self.orch.solar_attributes(),
                # v1.4.0 (ex-1.3.7, A3) : plan du jour et du lendemain
                **self._days(plan),
                "hourly_plan": [
                    {
                        "start": sp.start.isoformat(),
                        "mode": sp.mode,
                        "soc": sp.soc,
                        "price": sp.price,
                        "consumption": round(sp.consumption_kwh, 3),
                        "solar": round(sp.solar_kwh, 3),
                        "off_peak": sp.off_peak,
                        "charge": round(sp.charge_kwh, 3),  # v1.4.0 (ex-1.3.7, A3)
                        "floor": sp.floor_soc,  # v1.4.0 (P1)
                    }
                    for sp in plan.steps
                ],
            }
        if key == "board_power":
            kva = self.orch.subscribed_kva
            p = self.orch.board_power_w
            limit = kva * 1000 if kva else None
            return {
                "subscribed_kva": kva,
                "limit_w": limit,
                "margin_w": None if limit is None or p is None else round(limit - p),
                "percent": None if not limit or p is None else round(p / limit * 100, 1),
                "power_entity": self.orch.cfg.get("power_sensor"),
                "loads": self.orch.running_loads(),
                "gauge_warn": self.orch.cfg.get("gauge_warn", 80),
                "gauge_crit": self.orch.cfg.get("gauge_crit", 95),
            }
        if key == "measured_efficiency":
            o = self.orch
            return {
                "measured": o.measured_efficiency is not None,
                # C0 (v1.4.0) : mesuré côté prise ; charge réseau → pack, décharge pack → maison
                "basis": o.efficiency_basis,
                "charge_efficiency": o.eta_charge,
                "discharge_efficiency": o.eta_discharge,
                "measured_raw": o.measured_raw,
                # v1.4.8 (D7) : compteurs côté prise écartés (identiques au pack, hors bornes)
                "ac_rejected": o.measured_raw is not None and not (0.60 <= o.measured_raw <= 0.95),
                "provisional": o.efficiency_provisional,
                "configured": round(o.efficiency, 3),
                # F2 (v1.4.1) : mesure sur cycles (période, énergies, variation du stock)
                "cycles": o.cycle_info,
            }
        if key == "charge_cost_month":
            cc = self.orch.charge_cost
            return {
                "grid_kwh": round(cc.grid_kwh, 3),
                "solar_kwh": round(cc.solar_kwh, 3),
                "average_price": cc.average_price,
                "solar_value": round(cc.solar_value_eur, 2),
            }
        if key == "stock_energy_cost":
            sc, o = self.orch.stock_cost, self.orch
            eta_d = o.eta_discharge or o.efficiency_used ** 0.5
            return {
                "delivered_cost": sc.price_delivered(eta_d),
                "solar_share": sc.solar_share,
                "stock_grid_kwh": None if sc.stock_grid is None else round(sc.stock_grid, 2),
                "stock_solar_kwh": None if sc.stock_solar is None else round(sc.stock_solar, 2),
                "estimated": sc.estimated,
            }
        if key == "forecast_solar":
            return {**_period(plan), **self.orch.solar_attributes()}
        if key == "forecast_consumption":
            return {**_period(plan), "profile_source": self.orch.profile.source}
        if key == "forecast_reliability":
            return {
                "days_of_data": self.orch.profile.days_of_data,
                "profile_source": self.orch.profile.source,  # v1.4.8 (D5)
                "dropped_hours": self.orch.dropped_hours,
            }
        if key == "forecast_confidence":
            return self.orch.confidence_attributes()
        return None

    def _days(self, plan: Plan) -> dict[str, Any]:
        """A3 : `day_start` et `days`, calculés à l'affichage (changer le début de journée
        met les cases à jour sans recalculer le plan)."""
        from homeassistant.util import dt as dt_util

        if not plan.steps:
            return {"day_start": None, "days": []}
        info, summaries = days_of(plan, dt_util.now(), self.orch.day_start, self.orch.day_start_time)
        return {"day_start": info, "days": summaries}


class FullChargeDaysSensor(ChefEntity, SensorEntity):
    """Jours depuis la dernière charge complète d'une batterie (N3)."""

    _attr_native_unit_of_measurement = "d"
    _attr_device_class = SensorDeviceClass.DURATION
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_suggested_display_precision = 0

    def __init__(self, orch: Orchestrator, device_id: str, name: str) -> None:
        super().__init__(orch, "full_charge_days")
        self._device = device_id
        self._attr_unique_id = f"{orch.entry.entry_id}_full_charge_days_{device_id}"
        self._attr_translation_placeholders = {"battery": name}

    @property
    def native_value(self) -> float | None:
        from homeassistant.util import dt as dt_util

        days = self.orch.fullcharge.days(self._device, dt_util.now())
        return None if days is None else round(days, 1)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        fc = self.orch.fullcharge
        last = fc.last(self._device)
        due = fc.calibration_due(self._device)
        return {
            "device_id": self._device,
            "last_full_charge": last.isoformat() if last else None,
            "estimated": self._device in fc.estimated,
            "calibration_expected": due.isoformat() if due else None,
            "calibrating": self._device in self.orch.calibrating_units,
            "threshold_days": self.orch.cfg.get("full_charge_days", 20),
        }
