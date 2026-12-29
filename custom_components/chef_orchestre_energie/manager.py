"""Chef d'orchestre : lit les sources, calcule le plan, pilote la batterie."""

from __future__ import annotations

import copy

from collections import defaultdict
from dataclasses import replace
from collections.abc import Callable
from datetime import datetime, time, timedelta
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.event import (
    async_call_later,
    async_track_state_change_event,
    async_track_time_change,
    async_track_time_interval,
)
from homeassistant.helpers.storage import Store
from homeassistant.helpers.translation import async_get_translations
from homeassistant.util import dt as dt_util

from . import sources as src
from . import ev as ev_logic
from .const import (
    EV_DOMAIN,
    EV_KEYS,
    LOAD_KIND,
    BATTERY_DOMAIN,
    BATTERY_KEYS,
    BATTERY_MIN_VERSION,
    CONF_BATTERY_DEVICE,
    CONF_DAILY_KWH,
    CONF_EFFICIENCY,
    CONF_FINISH_ADVANCE,
    CONF_GAIN_THRESHOLD,
    CONF_GRID_EXPORT,
    CONF_GRID_IMPORT,
    CONF_HISTORY_WEEKS,
    CONF_HOUSE_SENSOR,
    CONF_LOADS,
    CONF_MARGIN,
    CONF_NOTIFY_LEVEL,
    CONF_NOTIFY_SERVICE,
    CONF_PROFILE,
    CONF_AUTO_START,
    CONF_FULL_CHARGE_AUTO,
    CONF_FULL_CHARGE_DAYS,
    CONF_ROUTER_DAILY_KWH,
    CONF_ROUTER_SHIFT,
    CONF_CHARGE_TIMING,
    CONF_ROUTER_PRIORITY,
    CONF_ROUTERS,
    CONF_SUMMER_SOC,
    CEILING_KEYS,
    LOAD_BATTERY,
    LOAD_ROUTER,
    ROUTER_CONTROLLED_KEYS,
    ROUTER_DOMAIN,
    ROUTER_KEYS,
    ROUTER_RENEW_MIN,
    ROUTER_REQUIRED,
    UNIT_CAL_KEYS,
    CONF_POWER_SENSOR,
    CONF_NIGHT_ON_BATTERY,
    CONF_NIGHT_RESERVE,
    CONF_SOLAR_ACTUAL,
    CONF_SOLAR_CORRECTION,
    CONF_SOLAR_ENTRIES,
    CONF_SUBSCRIBED_KVA,
    CONF_TARIFF_ENTRY,
    CONF_TEMPO_ASSUMPTION,
    CONF_THREE_PHASE,
    CONF_WEAR,
    CONF_WEAR_SOURCE,
    CONTROL_INTERVAL_S,
    CONTROLLER_NAME,
    OLD_NAME,
    OLD_RESERVE_SOC,
    EXTERNAL_CONTROL_RENEW_MIN,
    EXTERNAL_CONTROL_SERVICE,
    INTERFACE_VERSION,
    UNIT_SOC_BOUNDS,
    UNIT_SOC_KEYS,
    DEFAULT_RESERVE_SOC,
    DEFAULTS,
    DOMAIN,
    CYCLE_EFFICIENCY_DAYS,
    EFFICIENCY_DAYS,
    ENERGY_COUNTER_KEYS,
    PAYBACK_DOMAIN,
    PAYBACK_WEAR_KEY,
    PROVENANCE_REQUIRED,
    TARIFF_OPTIONAL_KEYS,
    HORIZON_HOURS,
    LOAD_ENERGY_SENSOR,
    LOAD_NAME,
    LOAD_POWER,
    LOAD_POWER_SENSOR,
    LOAD_STATE_ENTITY,
    LOAD_THRESHOLD,
    LOAD_WINDOW,
    PLAN_INTERVAL_MIN,
    PROFILES,
    SOLAR_FACTOR_DAYS,
    STEP_MINUTES,
    STORE_VERSION,
    TARIFF_CARD_KEYS,
    TARIFF_DOMAIN,
    TARIFF_KEYS,
    TARIFF_MIN_VERSION,
    TARIFF_REQUIRED,
)
from .consumption import (
    ConsumptionProfile,
    ac_efficiency,
    cycle_measure,
    cycle_thresholds,
    hourly_changes,
    house_balance,
    measured_efficiency,
    within_efficiency_bounds,
)
from .costs import ChargeCost, StockCost, value_slices, weighted_wear
from .forecast import recent_solar_mean
from .days import DAY_STARTS, DEFAULT_DAY_START, DEFAULT_DAY_TIME
from .fullcharge import (
    ACTION_NOW,
    ACTION_SCHEDULED,
    ACTION_SUN,
    ACTION_TONIGHT,
    CALIBRATION_DAYS,
    FULL_SOC,
    FullChargeTracker,
)
from .router_logic import (
    chef_alerts_hygiene,
    hygiene_due as hygiene_due_from,
    window_passed,
    merged_on_slot,
    solar_spare,
    OUTLOOK_HEAT,
    OUTLOOK_HOT,
    NightStep,
    RouterDecision,
    RouterInputs,
    RouterLogic,
    choose_heat_window,
    combine,
    next_on_slot,
    on_slot_outlook,
    solar_request,
)
from .planner import (
    MODE_GRID_CHARGE,
    MODE_OFF,
    MODE_SMART,
    MODE_SMART_CHARGE,
    PLAN_CHARGE,
    PLAN_IDLE,
    PLAN_MISSING_DATA,
    PLAN_NOT_PROFITABLE,
    PLAN_SUSPENDED,
    REASON_MISSING_DATA,
    Battery,
    Override,
    Plan,
    Settings,
    Step,
    apply_full_charge,
    compute_plan,
    peak_need,
    red_hold_floors,
    daylight_overflow,
    import_limit_w,
    spread_power_w,
    wants_full_charge,
)
from .messenger import Messenger
from .messages import message_kind
from .precision import PrecisionMixin
from .storage_control import StorageMixin
from .soc_keeper import VERSION as KEEPER_VERSION, SocKeeper, Target
from .timeline import (
    RED,
    at,
    next_red_day,
    parse_tempo_days,
    fill_unknown_prices,
    in_window,
    parse_segments,
    parse_window,
    segment_for_step,
    spread,
    step_starts,
)

_LOGGER = logging.getLogger(__name__)
STEP = timedelta(minutes=STEP_MINUTES)


class Orchestrator(StorageMixin, PrecisionMixin):
    """Un Chef d'orchestre par entrée de configuration."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self.cfg: dict[str, Any] = {**DEFAULTS, **entry.data, **entry.options}
        self._store: Store = Store(hass, STORE_VERSION, f"{DOMAIN}.{entry.entry_id}")
        self.profile = ConsumptionProfile(float(self.cfg[CONF_DAILY_KWH]))
        self.plan: Plan | None = None
        # Réglages à chaud (entités), conservés au redémarrage
        self.auto_control = bool(self.cfg.get(CONF_AUTO_START, True))
        self.profile_name: str = self.cfg[CONF_PROFILE]
        self.gain_threshold: float = float(self.cfg[CONF_GAIN_THRESHOLD])
        self.reserve_soc: float = float(self.cfg.get(OLD_RESERVE_SOC, DEFAULT_RESERVE_SOC))
        # SOC min / max de chaque batterie (E2)
        self.keeper = SocKeeper()
        self.units: list[str] = []  # appareils des batteries réelles
        self.units_listener: Callable[[], None] | None = None  # capteurs par batterie (sensor.py)
        self.unit_soc: dict[str, dict[str, str]] = {}  # appareil → {min_soc, soc_set}
        self.e2_ok = False
        self.full_charge = False
        self.user_soc: dict[str, float | None] = {"min": None, "max": None}
        self._last_declare: datetime | None = None
        self.tariff_ok = False
        self.consumption_source = "none"
        self._solar_actual_ids: list[str] = []
        # Appris
        self.efficiency: float = float(self.cfg[CONF_EFFICIENCY]) / 100
        self.measured_efficiency: float | None = None
        # C0 (v1.4.0) : rendements de charge et de décharge côté prise, valeur brute, base
        self.eta_charge: float | None = None
        self.eta_discharge: float | None = None
        self.measured_raw: float | None = None
        self.efficiency_basis = "none"
        self.cycle_info: dict[str, Any] | None = None  # F2 (v1.4.1)
        self.efficiency_provisional = False  # D7 (v1.4.8)
        self.red_info: dict[str, Any] | None = None  # D4 (v1.4.8)
        self.solar_factor = 1.0
        self.dropped_hours = 0  # v1.4.4 : heures sans tous les compteurs, écartées du profil
        self.solar_history: dict[str, float] = {}
        # Suivi
        self.monthly_savings = 0.0
        # v1.4.0 : coût réel de la recharge (C1), coût de l'énergie en stock (C2), usure (C4)
        self.charge_cost = ChargeCost()
        self.stock_cost = StockCost()
        self.provenance: dict[str, list[str]] = {}
        self.provenance_ok = False
        self.provenance_listener: Callable[[], None] | None = None
        self.wear_entities: list[str] = []
        self.wear_value = 0.0
        self.wear_source = "manual"
        self.resale_price: float | None = None
        self._catching_up = False
        # v1.4.0 (ex-1.3.7, A2) : début de la journée du plan, pour les cartes
        self.day_start = DEFAULT_DAY_START
        self.day_start_time = DEFAULT_DAY_TIME
        self._savings_month = ""
        self._last_tick: datetime | None = None
        self.override: dict[str, Any] | None = None
        self._notified: dict[str, str] = {}
        self._watch: dict[str, Any] | None = None
        self._charging_night: str | None = None
        self._last_max_charge: float | None = None
        self._last_solar_ok: datetime | None = None
        self.import_limit: float | None = None
        self.subscribed_kva: float | None = None
        self.sources_ok = False
        self.missing: list[str] = []
        self.tariff_entities: dict[str, str] = {}
        self.battery_entities: dict[str, str] = {}
        self._listeners: list[Callable[[], None]] = []
        self._unsubs: list[Callable[[], None]] = []
        self._pending: Callable[[], None] | None = None
        self._lock_busy = False
        self._replan = False
        # v1.3.0 : choix de ce qui est piloté (N6)
        self.battery_control = True
        self.router_control: dict[str, bool] = {}
        # Charge complète et calibration (N3)
        self.fullcharge = FullChargeTracker()
        self.fc_action: str | None = None
        self.fc_units: list[str] = []
        self.fc_alert = False
        self._fc_notified: str | None = None
        self.fc_power_w: float | None = None  # v1.4.12 : puissance retenue (None = pleine puissance)
        # v1.4.12 : routeurs dont la main est peut-être encore prise sous l'ancien nom
        self._old_name_routers: set[str] = set()
        self.unit_level: dict[str, str] = {}  # appareil → electric_level
        self.unit_cal: dict[str, str] = {}  # appareil → calibrating
        self._history_checked: set[str] = set()
        # Plafonds et puissance à ne pas couvrir (Zendure ≥ 1.6.0, N1/N5)
        self.ceiling_entities: dict[str, str] = {}
        self.ceilings_ok = False
        self._written: dict[str, tuple[float, datetime]] = {}
        self.excluded_w = 0.0
        self._max_cache: dict[str, float] = {}
        self._excluded_pending: Callable[[], None] | None = None
        self._battery_mode: str | None = None  # dernier mode commandé (plafond routeur)
        # Routeurs F1ATB (N5)
        self.routers: list[dict[str, Any]] = list(self.cfg.get(CONF_ROUTERS) or [])
        self.router_entities: dict[str, dict[str, str]] = {}
        self.router_logic: dict[str, RouterLogic] = {}
        self.router_decisions: dict[str, RouterDecision] = {}
        self.router_status: list[dict[str, Any]] = []
        # Prochaine plage ON de chaque routeur et fenêtre de chauffe retenue (v1.3.4)
        self.router_windows: dict[str, dict[str, Any]] = {}
        self._router_heat_done: dict[str, datetime] = {}  # fenêtre déplacée déjà terminée (ballon chaud)
        self.router_daily_kwh: dict[str, float] = {}
        self._router_sent: dict[str, dict[str, Any]] = {}
        self._router_threshold_check: datetime | None = None
        self.tomorrow_surplus_kwh: float | None = None
        self._battery_range_kwh: float | None = None
        # v1.4.6 : hygiène du ballon (C1, C6), soleil au-delà du plan (C7)
        self.router_hygiene: dict[str, bool] = {}
        self._hygiene_checked: dict[str, datetime] = {}
        self.router_spare: float | None = None
        self._hygiene_window: datetime | None = None
        self._suspect_shown: list[str] | None = None  # R2 : réparation « SOC min égal à la réserve » affichée
        self._soc_checked: datetime | None = None  # dernier passage de _async_apply_soc
        # v1.4.11 : charges de voiture connues du suivi (pas → W comptés dans le soutirage)
        self._ev_loads: dict[datetime, float] = {}
        self.ev_charges: list[dict[str, Any]] = []
        # v1.4.2 : journal, confiance, marge automatique, ombres, neige
        self._precision_init()
        # v1.6.0 : réserve, niveaux, puissances et forçages de la carte
        self._storage_init()
        # v1.5.0 : conseil du matin, bilan du mois, dérive, canaux, IA
        self.last_month_savings: dict[str, Any] | None = None
        self.messenger = Messenger(self)

    # ------------------------------------------------------------ cycle de vie
    async def async_start(self) -> None:
        data = await self._store.async_load() or {}
        self._restore(data)
        await self.async_check_sources()
        await self._async_migrate_keeper()
        await self.async_learn()
        await self.async_update_plan()
        hass = self.hass
        self._unsubs += [
            async_track_time_interval(hass, self._plan_tick, timedelta(minutes=PLAN_INTERVAL_MIN)),
            async_track_time_interval(hass, self._control_tick, timedelta(seconds=CONTROL_INTERVAL_S)),
            async_track_time_change(hass, self._learn_tick, hour=0, minute=35, second=0),
        ]
        self._unsubs += self.messenger.start()
        watched = [
            self.tariff_entities.get(k) for k in ("puissance_souscrite", "offre", "tempo_demain")
        ] + [self.battery_entities.get(k) for k in ("usable_capacity", "max_charge_power")]
        for load in self.cfg.get(CONF_LOADS) or []:
            watched += [load.get(LOAD_POWER_SENSOR), load.get(LOAD_STATE_ENTITY)]
        # v1.4.11 : charge de voiture programmée, démarrée ou arrêtée
        for car in src.ev_vehicles(hass, EV_DOMAIN, ("en_charge", "depart_programme")):
            watched += list(car.values())
        watched = [w for w in watched if w]
        if watched:
            self._unsubs.append(async_track_state_change_event(hass, watched, self._on_change))
        # Puissance à ne pas couvrir : suit les consommateurs exclus en direct (N1)
        excl = self._excluded_sources()
        if excl:
            self._unsubs.append(async_track_state_change_event(hass, excl, self._on_excluded_change))
        # v1.4.2 (Q5) : réponse « Neige sur les panneaux ? » depuis la notification
        self._unsubs.append(hass.bus.async_listen("mobile_app_notification_action", self._on_notification_action))
        # Puissance au tableau : affichage en direct, sans recalcul du plan
        if self.cfg.get(CONF_POWER_SENSOR):
            self._unsubs.append(
                async_track_state_change_event(
                    hass, [self.cfg[CONF_POWER_SENSOR]], self._on_power_change
                )
            )

    async def async_stop(self) -> None:
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        if self._pending:
            self._pending()
        if self._excluded_pending:
            self._excluded_pending()
        await self._async_release()
        await self._async_release_routers()
        for dev in list(self.opening_memo):
            await self._async_restore_opening(dev)
        await self.async_save_now()

    async def async_save_now(self) -> None:
        await self._store.async_save(self._dump())

    def add_listener(self, cb: Callable[[], None]) -> Callable[[], None]:
        self._listeners.append(cb)
        return lambda: self._listeners.remove(cb)

    @callback
    def _on_power_change(self, _event: Event) -> None:
        """Puissance au tableau : mise à jour des entités dans la boucle de Home Assistant.

        Un rappel sans @callback (l'ancien lambda) était exécuté dans un autre fil
        et y mettait à jour les entités : Home Assistant le signale comme dangereux.
        """
        self._notify_listeners()

    @callback
    def _on_notification_action(self, event: Event) -> None:
        action = (event.data or {}).get("action")
        if action:
            self.hass.async_create_task(self.async_on_notification_action(action))

    @callback
    def _notify_listeners(self) -> None:
        for cb in list(self._listeners):
            cb()

    # ------------------------------------------------------------ mémoire
    def _restore(self, data: dict) -> None:
        self.auto_control = data.get("auto_control", bool(self.cfg.get(CONF_AUTO_START, True)))
        seen = data.get("options_seen", {})
        # Une valeur changée dans les options l'emporte sur la valeur à chaud
        if seen.get(CONF_PROFILE) == self.cfg[CONF_PROFILE] and data.get("profile") in PROFILES:
            self.profile_name = data["profile"]
        if seen.get(CONF_GAIN_THRESHOLD) == self.cfg[CONF_GAIN_THRESHOLD] and "gain_threshold" in data:
            self.gain_threshold = float(data["gain_threshold"])
        if "reserve_soc" in data:
            self.reserve_soc = float(data["reserve_soc"])
        self.keeper = SocKeeper(data.get("keeper"))
        # Garde-fou R2 : dernière réserve que les versions d'avant la 1.6.0 ont pu écrire
        self.keeper.reserve_setting = float(data.get("old_reserve_soc", self.reserve_soc))
        self._storage_restore(data)
        stored_eff = data.get("measured_efficiency")
        # v1.3.6 mesurait dans le pack (98 %) : une valeur hors bornes n'est pas reprise (C0)
        self.measured_efficiency = stored_eff if within_efficiency_bounds(stored_eff) else None
        self.solar_factor = float(data.get("solar_factor", 1.0))
        self.solar_history = dict(data.get("solar_history", {}))
        self.monthly_savings = float(data.get("monthly_savings", 0.0))
        self._savings_month = data.get("savings_month", "")
        self.charge_cost = ChargeCost.load(data.get("charge_cost"))
        self.stock_cost = StockCost.load(data.get("stock_cost"))
        if data.get("day_start") in DAY_STARTS:
            self.day_start = data["day_start"]
        try:
            self.day_start_time = time.fromisoformat(data.get("day_start_time") or "")
        except ValueError:
            self.day_start_time = DEFAULT_DAY_TIME
        self._notified = dict(data.get("notified", {}))
        self._watch = data.get("watch")
        self._charging_night = data.get("charging_night")
        self.battery_control = bool(data.get("battery_control", True))
        saved = data.get("router_control", {})
        self.router_control = {r["device_id"]: bool(saved.get(r["device_id"], True)) for r in self.routers}
        self.fullcharge = FullChargeTracker(data.get("fullcharge"))
        self._fc_notified = data.get("fc_notified")
        if data and data.get("controller") != CONTROLLER_NAME:
            self._old_name_routers = {r["device_id"] for r in self.routers}
        self._precision_restore(data)
        self.messenger.restore(data)
        self.last_month_savings = data.get("last_month_savings")
        ov = data.get("override")
        if ov and dt_util.parse_datetime(ov.get("until", "")) and dt_util.parse_datetime(
            ov["until"]
        ) > dt_util.now():
            self.override = ov

    def _dump(self) -> dict:
        return {
            "auto_control": self.auto_control,
            "profile": self.profile_name,
            "gain_threshold": self.gain_threshold,
            "reserve_soc": self.reserve_soc,
            "old_reserve_soc": self.keeper.reserve_setting,
            "keeper": self.keeper.dump(),
            "options_seen": {
                CONF_PROFILE: self.cfg[CONF_PROFILE],
                CONF_GAIN_THRESHOLD: self.cfg[CONF_GAIN_THRESHOLD],
            },
            "measured_efficiency": self.measured_efficiency,
            "solar_factor": self.solar_factor,
            "solar_history": self.solar_history,
            "monthly_savings": round(self.monthly_savings, 4),
            "savings_month": self._savings_month,
            "charge_cost": self.charge_cost.dump(),
            "stock_cost": self.stock_cost.dump(),
            "day_start": self.day_start,
            "day_start_time": self.day_start_time.strftime("%H:%M"),
            "notified": self._notified,
            "watch": self._watch,
            "charging_night": self._charging_night,
            "override": self.override,
            "battery_control": self.battery_control,
            "router_control": self.router_control,
            "fullcharge": self.fullcharge.dump(),
            "fc_notified": self._fc_notified,
            "controller": CONTROLLER_NAME,
            **self._precision_dump(),
            **self._storage_dump(),
            **self.messenger.dump(),
            "last_month_savings": self.last_month_savings,
        }

    def _save(self) -> None:
        self._store.async_delay_save(self._dump, 30)

    # ------------------------------------------------------------ réglages à chaud
    async def async_set_day_start(self, choice: str) -> None:
        """A2 : début de la journée du plan ; les cases suivent sans recalculer le plan."""
        if choice in DAY_STARTS:
            self.day_start = choice
            self._save()
            self._notify_listeners()

    async def async_set_day_start_time(self, value: time) -> None:
        self.day_start_time = value.replace(second=0, microsecond=0)
        self._save()
        self._notify_listeners()
    async def async_set_auto_control(self, on: bool) -> None:
        """Interrupteur général : coupé, tout s'arrête ; rallumé, les choix de N6 reviennent."""
        self.auto_control = on
        self._save()
        if not on:
            await self._async_release()
            await self._async_release_routers()
        else:
            self._last_declare = None
            self._router_sent.clear()
        await self.async_update_plan()

    async def async_set_battery_control(self, on: bool) -> None:
        """Pilotage des batteries (N6) : coupé, Zendure reprend la main."""
        self.battery_control = on
        self._save()
        if not on:
            await self._async_release()
        else:
            self._last_declare = None
        await self.async_update_plan()

    async def async_set_router_control(self, device_id: str, on: bool) -> None:
        """Pilotage d'un routeur (N6) : coupé, le routeur revient en autonome."""
        if device_id not in self.router_control:
            return
        self.router_control[device_id] = on
        self._save()
        if not on:
            await self._async_release_routers([device_id])
        await self._async_control_routers(dt_util.now())
        self._notify_listeners()

    async def async_set_full_charge(
        self, request: str, at: datetime | None = None, power_w: float | None = None
    ) -> None:
        """Demande de charge complète (N3) : auto, next_sun, tonight, now, scheduled, skip.

        v1.4.12 : `at` (départ, pour « scheduled » ; sans elle, la date déjà choisie) et
        `power_w` (puissance, gardée pour les charges complètes suivantes)."""
        now = dt_util.now()
        socs = {u: src.state_float(self.hass, self.unit_level.get(u)) for u in self.units}
        when = dt_util.as_local(at) if at is not None else self.fullcharge.at
        try:
            self.fullcharge.set_request(request, self.units, now, socs, when)
        except ValueError as err:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="full_charge_needs_date"
            ) from err
        if power_w is not None:
            self._set_full_charge_power(power_w)
        self._save()
        await self.async_update_plan()

    def _set_full_charge_power(self, power_w: float) -> None:
        """Au maximum de la batterie ou au-delà : pleine puissance (aucun plafond)."""
        top = self.full_charge_power_max
        self.fullcharge.power_w = None if top is not None and power_w >= top else float(power_w)

    async def async_set_full_charge_power(self, power_w: float) -> None:
        self._set_full_charge_power(power_w)
        self._save()
        await self.async_update_plan()

    @property
    def full_charge_power_max(self) -> float | None:
        """Plus forte puissance réglable ; None si Zendure ne permet pas de la limiter (< 1.6.0)."""
        if not self.ceilings_ok:
            return None
        return self._entity_max(self.ceiling_entities.get("charge_power_limit"))

    @property
    def full_charge_power_w(self) -> float | None:
        """Puissance choisie pour la charge complète, None = pleine puissance."""
        top, chosen = self.full_charge_power_max, self.fullcharge.power_w
        if top is None or chosen is None or chosen >= top:
            return None
        return chosen

    @property
    def battery_piloted(self) -> bool:
        return self.auto_control and self.battery_control

    # ------------------------------------------------------------ R2 (v1.3.6) : réglage de l'utilisateur
    def _min_soc_entities(self) -> list[str]:
        return [v["min_soc"] for v in self.unit_soc.values() if v.get("min_soc")]

    async def _async_migrate_keeper(self) -> None:
        """Migration v1.3.6 : SOC min mémorisé égal à la réserve alors que rien n'est posé."""
        keeper = self.keeper
        old_reserve = keeper.reserve_setting or 0.0
        if keeper.version >= KEEPER_VERSION or not self.e2_ok:
            return
        now = dt_util.now()
        entities = self._min_soc_entities()
        histories = {}
        for eid in entities:
            memo = keeper.memo.get(eid)
            if memo is not None and abs(memo - old_reserve) <= 0.5 and eid in keeper.last_write:
                histories[eid] = await src.async_number_history(self.hass, eid, now - timedelta(days=10), now)
        fixes = keeper.migrate(entities, histories, old_reserve)
        for eid, value in fixes:
            if value is None:
                _LOGGER.warning(
                    "SOC min de %s : la valeur mémorisée (%s %%) est celle de la réserve et l'historique ne "
                    "donne pas la valeur d'avant ; choisissez-la dans Réparations",
                    eid, f"{old_reserve:g}",
                )
                continue
            _LOGGER.warning(
                "SOC min de %s : la mémoire de la v1.3.5 gardait la réserve (%s %%) ; "
                "le réglage de l'utilisateur retrouvé (%s %%) est rendu à la batterie",
                eid, f"{old_reserve:g}", f"{value:g}",
            )
            await self._set_soc_entity(eid, value)
            keeper.last_write[eid] = now.isoformat()
        self._keeper_report()
        self._save()

    async def _set_soc_entity(self, entity_id: str, value: float) -> bool:
        try:
            await self.hass.services.async_call(
                "number", "set_value", {"entity_id": entity_id, "value": value}, blocking=True
            )
            return True
        except Exception as err:  # noqa: BLE001
            _LOGGER.warning("SOC de %s non écrit : %s", entity_id, err)
            return False

    def _keeper_report(self) -> None:
        """Journal des valeurs refusées par le garde-fou, et réparation tant qu'il y en a."""
        for kind, eid, value, memo in self.keeper.events:
            if kind == "suspect":
                _LOGGER.warning(
                    "SOC min de %s : %s %% lu, égal à la réserve posée par le Chef d'orchestre ; "
                    "le réglage mémorisé (%s %%) est gardé et rendu",
                    eid, f"{value:g}", f"{memo:g}" if memo is not None else "?",
                )
        self.keeper.events.clear()
        suspect = sorted(self.keeper.suspect)
        if suspect != self._suspect_shown:
            self._suspect_shown = suspect
            full_id = f"{self.entry.entry_id}_user_min_reserve"
            if suspect:
                ir.async_create_issue(
                    self.hass,
                    DOMAIN,
                    full_id,
                    is_fixable=True,
                    severity=ir.IssueSeverity.WARNING,
                    translation_key="user_min_reserve",
                    translation_placeholders={
                        "entities": ", ".join(self._entity_name(e) for e in suspect),
                        "reserve": f"{self.keeper.reserve_setting or 0:g}",
                    },
                    data={"entry_id": self.entry.entry_id},
                )
            else:
                ir.async_delete_issue(self.hass, DOMAIN, full_id)

    def _entity_name(self, entity_id: str) -> str:
        st = self.hass.states.get(entity_id)
        return (st.attributes.get("friendly_name") if st else None) or entity_id

    async def async_set_user_min_soc(self, value: float) -> None:
        """Réparation « SOC min de l'utilisateur égal à la réserve » : la valeur choisie devient le réglage."""
        value = max(0.0, min(50.0, float(value)))
        now = dt_util.now()
        for eid in list(self.keeper.suspect):
            if self.keeper.set_user(eid, value, src.state_float(self.hass, eid)):
                if await self._set_soc_entity(eid, value):
                    self.keeper.last_write[eid] = now.isoformat()
        _LOGGER.info("SOC min de l'utilisateur choisi dans Réparations : %s %%", f"{value:g}")
        self._keeper_report()
        self._save()
        await self.async_update_plan()

    async def async_set_profile(self, name: str) -> None:
        if name in PROFILES:
            self.profile_name = name
            self._save()
            await self.async_update_plan()

    async def async_set_gain_threshold(self, value: float) -> None:
        self.gain_threshold = max(0.0, min(1.0, float(value)))
        self._save()
        await self.async_update_plan()

    async def async_force_night(self, mode: str, target_soc: float | None) -> None:
        plan = self.plan
        end = plan.window_end if plan and plan.window_end else dt_util.now() + timedelta(hours=24)
        self.override = {"mode": mode, "target_soc": target_soc, "until": end.isoformat()}
        self._save()
        await self.async_update_plan()

    @property
    def efficiency_used(self) -> float:
        return self.measured_efficiency or self.efficiency

    # ------------------------------------------------------------ sources
    async def async_check_sources(self) -> None:
        """Vérifie versions et entités des contrats ; lève ou retire les alertes."""
        ok = True
        tariff_good = False
        for domain, minimum, name in (
            (TARIFF_DOMAIN, TARIFF_MIN_VERSION, "ha-tarifs-electricite"),
            (BATTERY_DOMAIN, BATTERY_MIN_VERSION, "ha-zendure-solarflow-local"),
        ):
            found = await src.async_integration_version(self.hass, domain)
            good = src.version_ok(found, minimum)
            self._issue(
                f"version_{domain}",
                not good,
                "integration_version",
                {"name": name, "minimum": minimum, "found": found or "-"},
            )
            if domain == TARIFF_DOMAIN:
                tariff_good = good  # recommandée : son absence n'arrête pas le reste
            else:
                ok &= good

        self.tariff_entities = (
            src.find_entities(
                self.hass,
                TARIFF_DOMAIN,
                TARIFF_KEYS + TARIFF_CARD_KEYS + TARIFF_OPTIONAL_KEYS,
                config_entry_id=self.cfg.get(CONF_TARIFF_ENTRY),
            )
            if self.cfg.get(CONF_TARIFF_ENTRY)
            else {}
        )
        self.battery_entities = src.find_entities(
            self.hass, BATTERY_DOMAIN, BATTERY_KEYS, device_id=self.cfg[CONF_BATTERY_DEVICE]
        )
        self.tariff_ok = tariff_good and all(k in self.tariff_entities for k in TARIFF_REQUIRED)
        missing = [k for k in BATTERY_KEYS if k not in self.battery_entities]
        if tariff_good and self.cfg.get(CONF_TARIFF_ENTRY):
            missing += [k for k in TARIFF_REQUIRED if k not in self.tariff_entities]
        self._issue(
            "missing_entities", bool(missing), "missing_entities", {"keys": ", ".join(missing)}
        )
        ok &= not missing
        self.sources_ok = ok
        # E2 : SOC min / max de chaque batterie réelle
        self.units = src.battery_units(self.hass, self.cfg[CONF_BATTERY_DEVICE])
        if self.units_listener:
            self.units_listener()
        self.unit_soc = {
            dev: src.find_entities(self.hass, BATTERY_DOMAIN, UNIT_SOC_KEYS, device_id=dev)
            for dev in self.units
        }
        self.e2_ok = bool(self.unit_soc) and all(
            len(v) == len(UNIT_SOC_KEYS) for v in self.unit_soc.values()
        )
        self._issue("reserve_unavailable", ok and not self.e2_ok, "reserve_unavailable")
        # N3 : niveau de charge et calibration de chaque batterie
        self.unit_level, self.unit_cal = {}, {}
        for dev in self.units:
            found = src.find_entities(self.hass, BATTERY_DOMAIN, ("electric_level",) + UNIT_CAL_KEYS, device_id=dev)
            if "electric_level" in found:
                self.unit_level[dev] = found["electric_level"]
            if "calibrating" in found:
                self.unit_cal[dev] = found["calibrating"]
        await self._async_init_full_charge()
        # N1/N5 : plafonds et puissance à ne pas couvrir (Zendure ≥ 1.6.0)
        self.ceiling_entities = src.find_entities(
            self.hass, BATTERY_DOMAIN, CEILING_KEYS, device_id=self.cfg[CONF_BATTERY_DEVICE]
        )
        self.ceilings_ok = all(k in self.ceiling_entities for k in CEILING_KEYS)
        self._storage_sources()
        # v1.4.0 : provenance (Zendure ≥ 1.7.0) et usure de la Rentabilité solaire, facultatives
        self.provenance = src.provenance_entities(self.hass, self.cfg[CONF_BATTERY_DEVICE], self.units)
        self.provenance_ok = all(self.provenance.get(k) for k in PROVENANCE_REQUIRED)
        if self.provenance_listener:
            self.provenance_listener()
        self.wear_entities = src.platform_entities(self.hass, PAYBACK_DOMAIN, PAYBACK_WEAR_KEY)
        # N5 : routeurs déclarés
        self.router_entities = {
            r["device_id"]: src.find_entities(self.hass, ROUTER_DOMAIN, ROUTER_KEYS, device_id=r["device_id"])
            for r in self.routers
        }
        for r in self.routers:
            self.router_logic.setdefault(r["device_id"], RouterLogic())
            self.router_control.setdefault(r["device_id"], True)
        configured = {r["device_id"] for r in self.routers}
        seen = set(self.cfg.get("routers_seen") or [])
        new = [name for dev, name in src.router_devices(self.hass) if dev not in configured and dev not in seen]
        self._issue("router_found", bool(new), "router_found", {"routers": ", ".join(new)})
        # D5 (v1.4.8) : un chauffe-eau que les batteries n'alimentent pas doit être retiré du
        # besoin ; sans ligne de consommateur avec son compteur, son énergie y reste comptée
        loads = self.cfg.get(CONF_LOADS) or []
        counted = []
        for r in self.routers:
            lines = [l for l in loads if l.get(LOAD_ROUTER) == r["device_id"]]
            if not lines or any(not l.get(LOAD_BATTERY, True) and not l.get(LOAD_ENERGY_SENSOR) for l in lines):
                counted.append(r.get("name") or src.device_name(self.hass, r["device_id"]))
        self._issue("router_energy_counted", bool(counted), "router_energy_counted", {"routers": ", ".join(counted)})

    async def _async_init_full_charge(self) -> None:
        """Point de départ du compteur : dernière charge à 100 % de l'historique, sinon aujourd'hui."""
        now = dt_util.now()
        for dev, eid in self.unit_level.items():
            if dev in self.fullcharge.last_full or dev in self._history_checked:
                continue
            self._history_checked.add(dev)
            last = await src.async_last_full_charge(
                self.hass, eid, now - timedelta(days=CALIBRATION_DAYS + 5), now, FULL_SOC
            )
            if last is not None:
                self.fullcharge.start(dev, last, estimated=False)
            else:
                self.fullcharge.start(dev, now, estimated=True)
        self._save()

    def _issue(self, issue_id: str, active: bool, key: str, placeholders: dict | None = None) -> None:
        full_id = f"{self.entry.entry_id}_{issue_id}"
        if active:
            ir.async_create_issue(
                self.hass,
                DOMAIN,
                full_id,
                is_fixable=False,
                severity=ir.IssueSeverity.WARNING,
                translation_key=key,
                translation_placeholders=placeholders or {},
            )
        else:
            ir.async_delete_issue(self.hass, DOMAIN, full_id)

    def _battery(self) -> Battery | None:
        e = self.battery_entities
        cap = src.state_float(self.hass, e.get("usable_capacity"))
        soc = src.state_float(self.hass, e.get("electric_level"))
        if not cap or soc is None:
            return None
        avail = src.state_float(self.hass, e.get("available_energy"))
        miss = src.state_float(self.hass, e.get("missing_energy"))
        soc_min = soc - avail / cap * 100 if avail is not None else 10.0
        soc_max = soc + miss / cap * 100 if miss is not None else 100.0
        maxc = src.state_float(self.hass, e.get("max_charge_power"))
        if maxc:
            self._last_max_charge = maxc
        maxc = maxc or self._last_max_charge or 1200.0
        maxd = src.state_float(self.hass, e.get("max_discharge_power")) or maxc
        return Battery(
            capacity_kwh=cap,
            soc=soc,
            soc_min=max(0.0, min(soc, soc_min)),
            soc_max=min(100.0, max(soc, soc_max)),
            max_charge_w=maxc,
            max_discharge_w=maxd,
        )

    def _contract_kva(self) -> float | None:
        kva = src.state_float(self.hass, self.tariff_entities.get("puissance_souscrite"))
        if kva is None and self.cfg.get(CONF_SUBSCRIBED_KVA):
            kva = float(self.cfg[CONF_SUBSCRIBED_KVA])
        return kva

    def _read_contract(self) -> None:
        """v1.6.0 : contrat lu avant tout calcul ; une lecture absente garde la dernière valeur connue.

        La protection du contrat et les forçages en ont besoin même sans tarif ni prévision solaire."""
        kva = self._contract_kva()
        if kva:
            self.subscribed_kva = kva
            margin = max(float(self.cfg[CONF_MARGIN]), 10.0) / 100
            self.import_limit = import_limit_w(kva, margin, bool(self.cfg[CONF_THREE_PHASE]))

    def _subscribed_kva(self) -> float | None:
        kva = self._contract_kva()
        self._issue("subscribed_power", kva is None, "subscribed_power_missing")
        return kva

    def _ev_read(self, now: datetime) -> list[ev_logic.EvCharge]:
        """v1.4.11 : charges programmées ou en cours, lues dans le suivi de charge (facultatif)."""
        charges: list[ev_logic.EvCharge] = []
        for car in src.ev_vehicles(self.hass, EV_DOMAIN, EV_KEYS):
            main = self.hass.states.get(car.get("en_charge", ""))
            if main is None or car["en_charge"] == self.car_solar_device:
                continue  # v1.8.0 : au surplus solaire, rien à réserver
            plan = self.hass.states.get(car.get("depart_programme", ""))
            if plan is not None:
                c = ev_logic.from_scheduled(car["depart_programme"], plan.state, dict(plan.attributes), dt_util.parse_datetime)
                if c is not None and c.end > now:
                    charges.append(c)
            if main.state == "on":
                stop = src.state_str(self.hass, car.get("arret_programme"))
                plug = src.state_float(self.hass, main.attributes.get("plug_power_entity"))
                c = ev_logic.from_charging(
                    car["en_charge"], now,
                    src.state_float(self.hass, car.get("energie_restante")),
                    src.state_float(self.hass, car.get("duree_restante")),
                    dt_util.parse_datetime(stop) if stop else None,
                    plug,
                )
                if c is not None:
                    charges.append(c)
        asked = self.car_planned()  # v1.8.0 : « Charger la voiture », départ choisi
        if asked is not None:
            source, start, kwh, watts = asked
            c = ev_logic.window(source, ev_logic.SCHEDULED, start, None, kwh, watts)
            if c is not None:
                charges.append(c)
        return charges

    def _apply_ev(self, steps: list[Step], battery: Battery, now: datetime, margin_fraction: float) -> None:
        """v1.4.11 : les charges de voiture connues entrent dans le plan (voir ev.py)."""
        self._ev_loads = {}
        self.ev_charges = []
        if not steps:
            return
        charges = self._ev_read(now)
        if not charges:
            return
        step_h = STEP_MINUTES / 60
        starts = [st.start for st in steps]
        watts = ev_logic.watts_by_step(charges, starts, step_h)
        applied = ev_logic.apply(steps, watts, margin_fraction, battery.max_discharge_w, step_h)
        for st, w_raw, w_load in zip(steps, watts, applied.loads_w):
            if w_raw > 0:
                self._ev_loads[st.start] = w_load
                st.loads_w = self._loads_w(st.start, now)
        for c in charges:
            self.ev_charges.append({
                "entity_id": c.source,
                "kind": c.kind,
                "start": dt_util.as_local(c.start).isoformat(),
                "end": dt_util.as_local(c.end).isoformat(),
                "power_w": round(c.power_w),
                "energy_kwh": None if c.energy_kwh is None else round(c.energy_kwh, 2),
                "estimated": c.estimated,
            })
        self.ev_battery_kwh = applied.battery_kwh
        self.ev_grid_kwh = applied.grid_kwh

    def ev_attributes(self) -> dict[str, Any]:
        """v1.4.11 : attributs du plan (vides sans suivi de charge)."""
        if not self.ev_charges:
            return {"ev_charges": []}
        return {
            "ev_charges": self.ev_charges,
            "ev_battery_kwh": getattr(self, "ev_battery_kwh", 0.0),
            "ev_grid_kwh": getattr(self, "ev_grid_kwh", 0.0),
        }

    def _loads_w(self, when: datetime, now: datetime, exclude: str | None = None) -> float:
        # v1.4.11 : une charge de voiture connue du suivi remplace la ligne « voiture » saisie
        ev_w = self._ev_loads.get(when)
        total = ev_w or 0.0
        for load in self.cfg.get(CONF_LOADS) or []:
            if ev_w is not None and load.get(LOAD_KIND) == "ev":
                continue
            power = float(load.get(LOAD_POWER) or 0)
            running = False
            router = load.get(LOAD_ROUTER)
            if router and router == exclude:
                continue
            if router:
                # Un routeur chauffe au surplus solaire : il ne pèse sur le soutirage
                # que pendant sa chauffe sur le réseau, prévue (plage ON ou fenêtre
                # déplacée par le Chef) ou en cours
                w = self.router_windows.get(router)
                heats = w is not None and w["outlook"] == OUTLOOK_HEAT
                # C4 : la chauffe dure le temps estimé, pas toute la plage (sinon la charge étouffe)
                heat_end = None if w is None else (w["end"] if w.get("shifted") else w.get("heat_end", w["end"]))
                if heats and w["start"] <= when < heat_end:
                    total += power
                elif (
                    when < now + STEP
                    and not (heats and w["shifted"])
                    and self._router_on_slot(self.router_entities.get(router, {}))
                ):
                    total += power
                continue
            if when < now + STEP:
                p = src.state_float(self.hass, load.get(LOAD_POWER_SENSOR))
                if p is not None:
                    running = p > float(load.get(LOAD_THRESHOLD) or 100)
                st = src.state_str(self.hass, load.get(LOAD_STATE_ENTITY))
                if st is not None:
                    running = running or st == "on"
            if running or in_window(when, parse_window(load.get(LOAD_WINDOW))):
                total += power
        return total

    # ------------------------------------------------------------ plan
    @callback
    def _on_change(self, _event: Event) -> None:
        if self._pending:
            self._pending()
        self._pending = async_call_later(self.hass, 5, self._delayed_update)

    async def _delayed_update(self, _now=None) -> None:
        self._pending = None
        await self.async_update_plan()

    async def _plan_tick(self, _now=None) -> None:
        if not self.sources_ok:
            # Au démarrage, les autres intégrations peuvent être chargées après nous
            await self.async_check_sources()
        await self.async_update_plan()

    async def _learn_tick(self, _now=None) -> None:
        await self.async_check_sources()
        await self.async_learn()
        await self.async_update_plan()

    async def async_update_plan(self) -> None:
        if self._lock_busy:
            self._replan = True  # v1.4.12 : une demande faite pendant le calcul n'attend plus 15 min
            return
        self._lock_busy = True
        self._replan = False
        try:
            await self._async_step_forces(dt_util.now())
        except Exception:  # noqa: BLE001 - un forçage ne doit jamais arrêter le pilotage
            _LOGGER.exception("Suivi des forçages impossible")
        try:
            self.plan = await self._async_compute()
        except Exception:  # noqa: BLE001 - le pilotage ne doit jamais planter HA
            _LOGGER.exception("Calcul du plan impossible")
            self.missing = ["error"]
            self.plan = Plan(PLAN_MISSING_DATA, REASON_MISSING_DATA)
        finally:
            self._lock_busy = False
        self._notify_listeners()
        if self._replan:
            await self.async_update_plan()
            return
        await self._async_after_plan()
        await self._async_control()

    async def _async_compute(self) -> Plan:
        self.missing = []
        self._read_contract()
        if not self.sources_ok:
            self.missing.append("sources")
            return Plan(PLAN_MISSING_DATA, REASON_MISSING_DATA)
        now = dt_util.now()
        starts = step_starts(now, HORIZON_HOURS, STEP_MINUTES)
        if not self.tariff_ok:
            # Sans Tarifs, la rentabilité n'est pas calculée : jamais de charge réseau
            self.missing.append("tariff")
            return Plan(PLAN_MISSING_DATA, REASON_MISSING_DATA)
        try:
            resp = await src.async_tariff_forecast(
                self.hass, self.cfg[CONF_TARIFF_ENTRY], HORIZON_HOURS
            )
        except Exception as err:  # noqa: BLE001
            _LOGGER.warning("Prévisions tarifaires indisponibles : %s", err)
            self.missing.append("tariff_forecast")
            return Plan(PLAN_MISSING_DATA, REASON_MISSING_DATA)
        segments = parse_segments(resp or {})
        if not segments:
            self.missing.append("tariff_forecast")
            return Plan(PLAN_MISSING_DATA, REASON_MISSING_DATA)
        fill_unknown_prices(
            segments,
            src.tariff_grid(self.hass, self.tariff_entities.get("prix_actuel")),
            self.cfg[CONF_TEMPO_ASSUMPTION],
        )
        periods, read = await src.async_solar_periods(self.hass, self.cfg[CONF_SOLAR_ENTRIES])
        if read:
            self._last_solar_ok = now
        stale = self._last_solar_ok is None or now - self._last_solar_ok > timedelta(hours=24)
        self._issue("no_solar_forecast", stale, "no_solar_forecast")
        p1_wanted = bool(self.cfg.get(CONF_NIGHT_ON_BATTERY, DEFAULTS[CONF_NIGHT_ON_BATTERY]))
        if stale:
            # Sans prévision solaire, pas de charge en heures creuses (E3, états dégradés)
            self.missing.append("solar_forecast")
            plan = Plan(PLAN_MISSING_DATA, REASON_MISSING_DATA)
            plan.night_on_battery = "unavailable" if p1_wanted else "off"
            return plan
        # v1.4.2 : niveau × ombres apprises de l'heure × part comptée pendant la neige (Q4, Q5)
        solar = [v * self.solar_step_factor(t) for v, t in zip(spread(periods, starts, STEP), starts)]
        # v1.4.8 (D3) : lecture lissée et mélange avec la moyenne réelle récente, jour par jour
        factors = self._blend_solar(periods, now)
        solar = [v * factors.get(dt_util.as_local(t).date(), 1.0) for v, t in zip(solar, starts)]
        self._remember_solar(periods)

        battery = self._battery()
        if battery is not None:
            battery = self._limit_battery(battery)  # v1.6.0 : puissances maximales voulues
        kva = self._subscribed_kva()
        if battery is None:
            self.missing.append("battery_state")
        if kva is None:
            self.missing.append("subscribed_power")
        if battery is None or kva is None:
            return Plan(PLAN_MISSING_DATA, REASON_MISSING_DATA)

        steps: list[Step] = []
        per_step = STEP_MINUTES / 60
        for i, t in enumerate(starts):
            seg = segment_for_step(segments, t, STEP)
            if seg is None:
                break  # au-delà de l'horizon des tarifs
            steps.append(
                Step(
                    start=t,
                    consumption_kwh=self.profile.hour_kwh(t) * per_step,
                    solar_kwh=solar[i],
                    price=seg.price,
                    off_peak=seg.off_peak,
                )
            )
        tomorrow = (now + timedelta(days=1)).date()
        self.tomorrow_surplus_kwh = round(
            sum(max(0.0, st.solar_kwh - st.consumption_kwh) for st in steps if dt_util.as_local(st.start).date() == tomorrow),
            2,
        )
        self._battery_range_kwh = battery.range_kwh
        # Chauffe des routeurs prévue cette nuit (plage ON), comptée dans le soutirage
        self._router_plan_windows(now)
        self._ev_loads = {}  # v1.4.11 : recalculé plus bas, après la marge
        for st in steps:
            st.loads_w = self._loads_w(st.start, now)
        # v1.4.2 : journal du soir (Q1) et marge automatique du jour visé (Q3)
        prudence = self._precision_plan_inputs(steps, battery, now, periods)
        self._apply_ev(steps, battery, now, prudence)  # v1.4.11 : charges de voiture connues
        red_hold = self._red_hold(steps, resp or {}, battery, prudence, now)  # v1.4.8 (D4)
        settings = Settings(
            efficiency=self.efficiency_used,
            wear_eur_kwh=self._wear(),
            gain_threshold=self.gain_threshold,
            safety_margin=prudence,
            import_limit_w=self.import_limit,
            finish_advance_min=int(self.cfg[CONF_FINISH_ADVANCE]),
            # P1 : seulement avec une prévision solaire lue à l'instant (sinon la nuit
            # reste comme en v1.3.6 et le plan dit « unavailable »)
            night_on_battery=p1_wanted and read,
            night_reserve_kwh=float(self.cfg.get(CONF_NIGHT_RESERVE, DEFAULTS[CONF_NIGHT_RESERVE])),
            charge_timing=self.cfg.get(CONF_CHARGE_TIMING, DEFAULTS[CONF_CHARGE_TIMING]),
            red_hold=red_hold,
        )
        override = None
        if self.override:
            until = dt_util.parse_datetime(self.override.get("until", ""))
            if until and until > now:
                override = Override(self.override["mode"], self.override.get("target_soc"))
            else:
                self.override = None
                self._save()
        if not steps:
            self.missing.append("tariff_forecast")
        plan = self._plan_with_soc_rules(steps, battery, settings, override)
        if self._router_shift_windows(steps, plan, now):
            # Chauffe déplacée : le plan des batteries est refait avec la nouvelle fenêtre
            for st in steps:
                st.loads_w = self._loads_w(st.start, now)
            plan = self._plan_with_soc_rules(steps, battery, settings, override)
        if plan.state == PLAN_MISSING_DATA and not self.missing:
            self.missing.append("off_peak_price")
        if p1_wanted and (not read or plan.state == PLAN_MISSING_DATA):
            plan.night_on_battery = "unavailable"
        if self.red_info and plan.state != PLAN_MISSING_DATA:
            plan.red_day = self.red_info["day"]
            plan.red_confirmed = self.red_info["confirmed"]
            plan.red_keep_kwh = self.red_info["keep_kwh"]
        if not self.auto_control:
            plan.state = PLAN_SUSPENDED
        return plan

    def _red_hold(self, steps: list[Step], resp: dict, battery: Battery, margin: float, now: datetime) -> list[float | None] | None:
        """D4 (v1.4.8) : énergie gardée pour un jour rouge (confirmé ou probable) dans les
        2 jours ouvrés. Les couleurs viennent de Tarifs ≥ 1.4.0 (`couleurs_tempo`) ; sans
        elles, rien ne change. Un rouge probable ne donne jamais de prix : il sert seulement
        à garder l'énergie des batteries, jamais à charger au réseau."""
        self.red_info = None
        days = parse_tempo_days(resp)
        if not days or not steps:
            return None
        today = dt_util.as_local(now).date()
        found = next_red_day(today, days)
        if found is None:
            return None
        red, confirmed = found
        local_days = [dt_util.as_local(st.start).date() for st in steps]
        end = next((k for k, d in enumerate(local_days) if d >= red), len(steps))
        eff = self.efficiency_used
        need = None
        first_hp = next((k for k in range(end, len(steps)) if local_days[k] == red and not steps[k].off_peak), None)
        last_red = max((k for k, d in enumerate(local_days) if d == red), default=None)
        if first_hp is not None and last_red is not None and last_red == len(steps) - 1:
            first_hp = None  # journée rouge coupée par l'horizon : estimation ci-dessous
        if first_hp is not None:
            need = peak_need(steps, first_hp, Settings(efficiency=eff), battery.range_kwh, battery.max_discharge_w)
        if need is None:
            # Au-delà des prévisions : consommation apprise des heures pleines Tempo (6 h - 22 h)
            # moins la production moyenne récente, côté batterie
            tz = dt_util.get_default_time_zone()
            start = datetime(red.year, red.month, red.day, tzinfo=tz)
            cons = sum(self.profile.hour_kwh(start + timedelta(hours=h)) for h in range(6, 22))
            sol = recent_solar_mean(self.journal, today) or 0.0
            need = max(0.0, cons - sol) / max(eff, 0.3) ** 0.5
        keep = min(need * (1 + margin), battery.range_kwh)
        eligible = [
            not st.off_peak and d < red and days.get(d, (None, False))[0] != RED
            for st, d in zip(steps, local_days)
        ]
        self.red_info = {"day": red.isoformat(), "confirmed": confirmed, "keep_kwh": round(keep, 2)}
        return red_hold_floors(steps, eligible, end, keep, eff, battery.range_kwh)

    def _soc_targets(self) -> list[Target]:
        out: list[Target] = []
        for dev in self.units:
            level = src.state_float(self.hass, self.unit_level.get(dev))
            for key, kind in (("min_soc", "min"), ("soc_set", "max")):
                eid = self.unit_soc.get(dev, {}).get(key)
                if eid:
                    lo, hi = UNIT_SOC_BOUNDS[key]
                    out.append(Target(eid, kind, src.state_float(self.hass, eid), lo, hi, level))
        return out

    def _plan_with_soc_rules(self, steps, battery: Battery, settings, override) -> Plan:
        """Plan avec la réserve voulue (v1.6.0) et la règle du SOC max (D5).

        La simulation part toujours des réglages de l'utilisateur (mémorisés), et
        non des valeurs que le Chef d'orchestre a lui-même écrites.
        """
        self.keeper.new_plan()
        now = dt_util.now()
        calibrating = bool(self.calibrating_units)
        settings = self._storage_settings(settings, calibrating)
        if not self.e2_ok:
            self.full_charge = False
            plan = compute_plan(steps, battery, settings, override)
            action = self._decide_full_charge(
                now, daylight_overflow(plan) >= battery.capacity_kwh * 0.05, plan.window_end
            )
            if action == ACTION_TONIGHT and override is None:
                plan = self._plan_tonight_full(steps, battery, settings)
            self._apply_chosen_charge(plan, steps, battery, settings, now)
            self._apply_force_to_plan(plan, steps, battery, settings, now)
            return plan
        mins, maxs = [], []
        for t in self._soc_targets():
            v = self.keeper.user_value(t)
            if v is not None:
                (mins if t.kind == "min" else maxs).append(v)
        user_min = sum(mins) / len(mins) if mins else battery.soc_min
        user_max = sum(maxs) / len(maxs) if maxs else battery.soc_max
        self.user_soc = {"min": user_min, "max": user_max}
        base = replace(battery, soc_min=user_min, soc_max=user_max, grid_soc_max=user_max)
        # Pendant une calibration : pas de réserve, SOC max à 100 % (N3, d'après le support Zendure)
        plan = compute_plan(steps, base, settings, override)
        self.full_charge = wants_full_charge(plan)
        # N3 : le soleil suffit-il à monter à 100 % sans réseau ?
        need = battery.capacity_kwh * max(0.0, 100.0 - user_max) / 100
        sunny = daylight_overflow(plan) >= max(need, 0.2)
        action = self._decide_full_charge(now, sunny, plan.window_end)
        if action == ACTION_TONIGHT and override is None:
            full = replace(base, soc_max=100.0, grid_soc_max=100.0)
            plan = self._plan_tonight_full(steps, full, settings)
            self.full_charge = True
        elif action in (ACTION_SUN, ACTION_NOW) or calibrating or (self.full_charge and user_max < 100):
            self.full_charge = True
            full = replace(base, soc_max=100.0)
            plan = compute_plan(steps, full, settings, override)
        self._apply_chosen_charge(plan, steps, base, settings, now)
        self._apply_force_to_plan(plan, steps, base, settings, now)
        self._save()
        return plan

    def _plan_tonight_full(self, steps, battery: Battery, settings) -> Plan:
        """Charge complète de cette nuit, à la puissance choisie (v1.4.12).

        Demandée par l'utilisateur : sa puissance est respectée, et le plan dit si la charge ne
        finira pas en heures creuses. Automatique : pleine puissance si la sienne ne suffit pas."""
        charge = Override("charge", 100.0)
        self.fc_power_w = self.full_charge_power_w
        plan = compute_plan(steps, battery, replace(settings, charge_cap_w=self.fc_power_w), charge)
        if self.fc_power_w is not None and plan.may_not_finish and self.fullcharge.request != "tonight":
            self.fc_power_w = None
            plan = compute_plan(steps, battery, settings, charge)
        return plan

    def _apply_chosen_charge(self, plan: Plan, steps, battery: Battery, settings, now: datetime) -> None:
        """v1.4.12 : charge complète immédiate ou à la date choisie, montrée dans le plan."""
        if self.fc_action not in (ACTION_NOW, ACTION_SCHEDULED) or not plan.steps:
            return
        self.fc_power_w = self.full_charge_power_w
        start = now if self.fc_action == ACTION_NOW else max(now, self.fullcharge.at or now)
        plan.full = apply_full_charge(
            plan, steps, battery, settings, start, self.fc_power_w or battery.max_charge_w,
            running_now=self.fc_action == ACTION_NOW,
        )

    @property
    def calibrating_units(self) -> list[str]:
        return [u for u, eid in self.unit_cal.items() if src.state_str(self.hass, eid) == "on"]

    def _decide_full_charge(self, now: datetime, sunny: bool, window_end: datetime | None = None) -> str | None:
        """Charge complète à programmer (N3) : soleil, cette nuit, maintenant ou rien."""
        # Couleur du jour qui suit la nuit de charge : après minuit, c'est aujourd'hui
        key = "tempo_demain"
        if window_end is not None and dt_util.as_local(window_end).date() == dt_util.as_local(now).date():
            key = "tempo_aujourdhui"
        tempo = (src.state_str(self.hass, self.tariff_entities.get(key)) or "").lower()
        tonight_ok = tempo not in ("blanc", "rouge", "white", "red")
        action, units, alert = self.fullcharge.decide(
            self.units,
            now,
            threshold=float(self.cfg[CONF_FULL_CHARGE_DAYS]),
            auto_enabled=bool(self.cfg[CONF_FULL_CHARGE_AUTO]),
            sunny=sunny,
            tonight_ok=tonight_ok,
            ready=self.battery_piloted and self.sources_ok,
        )
        self.fc_power_w = None  # fixée ensuite pour une charge au réseau
        self.fc_action, self.fc_units, self.fc_alert = action, units, alert
        days = self.fullcharge.max_days(self.units, now)
        self._issue("full_charge_late", alert, "full_charge_late", {"days": str(round(days or 0))})
        return action

    def _remember_solar(self, periods) -> None:
        """Garde la prévision de demain faite le soir, pour le facteur de correction."""
        now = dt_util.now()
        if now.hour < 18 or not periods:
            return
        tomorrow = (now + timedelta(days=1)).date()
        total = sum(kwh for s, _e, kwh in periods if dt_util.as_local(s).date() == tomorrow)
        self.solar_history[tomorrow.isoformat()] = round(total, 3)
        keep = sorted(self.solar_history)[-(SOLAR_FACTOR_DAYS + 5):]
        self.solar_history = {k: self.solar_history[k] for k in keep}
        self._save()

    # ------------------------------------------------------------ apprentissage
    async def async_learn(self) -> None:
        try:
            await self._async_learn()
        except Exception:  # noqa: BLE001
            _LOGGER.exception("Apprentissage impossible")
        self._notify_listeners()

    async def _async_learn(self) -> None:
        hass = self.hass
        weeks = int(self.cfg[CONF_HISTORY_WEEKS])
        end = dt_util.now().replace(minute=0, second=0, microsecond=0)
        start = end - timedelta(weeks=weeks, days=1)
        counters = src.counters_for_device(hass, self.cfg[CONF_BATTERY_DEVICE])
        house = self.cfg.get(CONF_HOUSE_SENSOR)
        # N1 : seule l'énergie des consommateurs que les batteries n'alimentent pas
        # sort du besoin à couvrir
        excluded_loads = [l for l in self.cfg.get(CONF_LOADS) or [] if not l.get(LOAD_BATTERY, True)]
        load_energy = [l.get(LOAD_ENERGY_SENSOR) for l in excluded_loads if l.get(LOAD_ENERGY_SENSOR)]
        # Sources de la consommation : capteur maison, sinon compteurs saisis à la main,
        # sinon ceux du tableau Énergie de Home Assistant (D10)
        flows: dict[str, list[str]] = {k: [] for k in ("import", "export", "solar", "charge", "discharge")}
        if not house:
            if self.cfg.get(CONF_GRID_IMPORT):
                flows["import"] = [self.cfg[CONF_GRID_IMPORT]]
                flows["export"] = [x for x in [self.cfg.get(CONF_GRID_EXPORT)] if x]
                flows["solar"] = [x for x in [self.cfg.get(CONF_SOLAR_ACTUAL)] if x]
            else:
                flows = src.energy_dashboard_stats(await src.async_energy_prefs(hass))
            if not flows["charge"] and not flows["discharge"]:
                flows["charge"] = list(counters.get("energy_charged") or [])
                flows["discharge"] = list(counters.get("energy_discharged") or [])
        self.consumption_source = "house" if house else (
            "manual" if self.cfg.get(CONF_GRID_IMPORT) else ("energy_dashboard" if flows["import"] else "none")
        )
        ids = [house] if house else [x for v in flows.values() for x in v]
        ids = [i for i in ids if i] + load_energy
        sums = await src.async_hourly_sums(hass, ids, start, end)
        changes = {sid: dict(hourly_changes(pts)) for sid, pts in sums.items()}

        def series(sid: str | None) -> dict[datetime, float]:
            return changes.get(sid, {}) if sid else {}

        hourly: dict[datetime, float] = defaultdict(float)
        if house:
            for ts, v in series(house).items():
                hourly[ts] += v
        elif flows["import"]:
            balance, self.dropped_hours = house_balance(changes, flows)
            hourly.update(balance)
        for sid in load_energy:
            for ts, v in series(sid).items():
                if ts in hourly:
                    hourly[ts] -= v
        # Besoin quotidien des ballons (N5), d'après leur énergie routée
        for load in excluded_loads:
            dev, sid = load.get(LOAD_ROUTER), load.get(LOAD_ENERGY_SENSOR)
            if dev and sid:
                days: dict = defaultdict(float)
                for ts, v in series(sid).items():
                    days[ts.date()] += v
                # Jours complets seulement : la journée en cours fausserait la moyenne
                recent = sorted(d for d in days if d < end.date())[-7:]
                if recent:
                    self.router_daily_kwh[dev] = round(sum(days[d] for d in recent) / len(recent), 2)
        self._solar_actual_ids = [self.cfg[CONF_SOLAR_ACTUAL]] if self.cfg.get(CONF_SOLAR_ACTUAL) else flows["solar"]
        self.profile.daily_kwh_fallback = float(self.cfg[CONF_DAILY_KWH])
        self.profile.learn(
            [(ts, max(0.0, v)) for ts, v in hourly.items()], weeks=weeks
        )

        # Rendement aller-retour sur 30 jours, mesuré côté prise (C0, v1.4.0)
        e_start = end - timedelta(days=EFFICIENCY_DAYS)
        all_ids = [sid for k in ENERGY_COUNTER_KEYS for sid in counters.get(k) or []]
        ec = await src.async_hourly_sums(hass, all_ids, e_start, end)

        def by_hour(key: str) -> dict[datetime, float]:
            out: dict[datetime, float] = defaultdict(float)
            for sid in counters.get(key) or []:
                for ts, v in hourly_changes(ec.get(sid, [])):
                    out[ts] += v
            return out

        charged, discharged = by_hour("energy_charged"), by_hour("energy_discharged")
        if counters.get("energy_grid_input") and counters.get("energy_output_home"):
            measured, self.eta_charge, self.eta_discharge = ac_efficiency(
                by_hour("energy_grid_input"), charged, discharged, by_hour("energy_output_home")
            )
            self.efficiency_basis = "ac"
        else:  # compteurs côté prise absents : la mesure sur cycles (F2) prend le relais
            measured = None
            self.eta_charge = self.eta_discharge = None
            self.efficiency_basis = "pack"
        self.measured_raw = measured
        self.cycle_info = None
        self.efficiency_provisional = False
        if measured is None or not within_efficiency_bounds(measured):
            # F2 (v1.4.1) : compteurs côté prise identiques à ceux du pack, ou absents :
            # rendement sur 90 jours, corrigé de la variation du stock
            cycles = await self._async_cycle_efficiency(counters, end)
            self.cycle_info = cycles  # D7 (v1.4.8) : énergie comptée, même sans mesure
            if cycles is not None and within_efficiency_bounds(cycles["efficiency"]):
                measured = cycles["efficiency"]
                self.efficiency_basis = "cycles"
                self.efficiency_provisional = bool(cycles.get("provisional"))
            else:
                if measured is not None:
                    _LOGGER.info(
                        "Rendement mesuré de %.0f %% hors des bornes 60-95 %% : rendement saisi (%.0f %%) gardé",
                        measured * 100,
                        self.efficiency * 100,
                    )
                measured = None
        self.measured_efficiency = measured

        # v1.4.2 : réel des journées passées (journal, Q1), niveau du solaire sur 14 jours
        # et ombres apprises (Q4), confiance (Q2)
        actual_ids = self._solar_actual_ids
        solar_series: dict[datetime, float] | None = None
        if actual_ids:
            s_start = end - timedelta(days=SOLAR_FACTOR_DAYS + 1)
            got = await src.async_hourly_sums(hass, actual_ids, s_start, end)
            solar_series = defaultdict(float)
            for pts in got.values():
                for ts, v in hourly_changes(pts):
                    solar_series[ts] += v
        self._precision_learn(dict(hourly), solar_series, end)
        self._save()

    # ------------------------------------------------------------ pilotage
    async def _control_tick(self, _now=None) -> None:
        await self._async_accumulate_savings()
        await self._async_check_end_of_window()
        # v1.6.0 : retour du niveau maximum à 100 %, départ ou fin d'un forçage
        now = dt_util.now()
        if self.levels.expire(now):
            self._save()
            await self.async_update_plan()
            return
        try:
            forced = await self._async_step_forces(now)
        except Exception:  # noqa: BLE001
            _LOGGER.exception("Suivi des forçages impossible")
            forced = False
        if forced:
            await self.async_update_plan()
            return
        if self._observe_full_charge(dt_util.now()):
            await self.async_update_plan()
            return
        # v1.4.12 : l'heure choisie pour la charge complète est arrivée
        fc = self.fullcharge
        if (
            fc.request == "scheduled"
            and not fc.started
            and fc.at is not None
            and dt_util.now() >= fc.at
            and self.battery_piloted
            and self.sources_ok
        ):
            await self.async_update_plan()
            return
        # v1.4.2 (Q5) : signes de neige ; un changement refait le plan
        try:
            snow_changed = await self._async_snow_tick(dt_util.now())
        except Exception:  # noqa: BLE001 - la neige ne doit jamais arrêter le pilotage
            _LOGGER.exception("Détection de la neige impossible")
            snow_changed = False
        if snow_changed:
            await self.async_update_plan()
            return
        await self._async_control()

    def _observe_full_charge(self, now: datetime) -> bool:
        """Note les charges à 100 % (N3). True quand une demande vient de se terminer."""
        done = False
        before = {u: self.fullcharge.last_full.get(u) for u in self.fc_units}
        for dev, eid in self.unit_level.items():
            done |= self.fullcharge.observe(dev, src.state_float(self.hass, eid), now)
        if self.fc_action and any(
            self.fullcharge.last_full.get(u) != before[u] for u in before
        ) and all((self.fullcharge.days(u, now) or 0) < 1 for u in self.fc_units):
            done = True
        self._save()
        return done

    async def _async_control(self) -> None:
        now = dt_util.now()
        if self.auto_control:
            await self._async_control_routers(now)
        await self._async_control_battery(now)
        await self._async_sync_peak(release=not self.battery_piloted)
        await self._async_check_openings()
        await self._async_notify_forces()
        if self._soc_checked != now:
            await self._async_finish_restore(now)
        self._keeper_report()
        await self._async_notify_full_charge()

    async def _async_finish_restore(self, now: datetime) -> None:
        """R2 : pilotage coupé ou plan absent, une restitution peut rester en attente.

        La batterie qui affiche encore la valeur posée reçoit de nouveau la valeur de
        l'utilisateur, au plus une fois toutes les 30 minutes.
        """
        if not self.e2_ok or not (self.keeper.pending or self.keeper.applied):
            return
        before = copy.deepcopy(self.keeper.dump())
        writes = self.keeper.pending_writes(self._soc_targets(), now)
        for entity_id, value in writes:
            await self._set_soc_entity(entity_id, value)
        if self.keeper.dump() != before:
            self._save()
            self._notify_listeners()

    async def _async_control_battery(self, now: datetime) -> None:
        plan = self.plan
        if not self.battery_piloted or plan is None or not self.sources_ok:
            return
        force = self.battery_forced  # v1.6.0 : « Charger la batterie », prioritaire
        blind = plan.state in (PLAN_MISSING_DATA, PLAN_SUSPENDED)
        sunny = self.battery_solar  # v1.7.0 : surplus solaire seulement
        first = any(d.solar for d in self.router_decisions.values()) or self.car_solar_w() > 0
        if blind and force is None and sunny is None and not self.car_on_battery and not self.force_return:
            # v1.7.0 : même sans plan, l'eau ou la voiture au surplus passe avant la batterie, qui le retrouve ensuite
            if first or self._solar_first:
                self._solar_first = first
                await self._async_write_ceilings(now)
            return  # aucune commande : la batterie garde son dernier mode
        # Charge demandée finie sans plan : pas de recharge réseau qui continue toute seule
        mode = MODE_SMART if blind and force is None else plan.mode_at(now)
        if self.fc_action == ACTION_NOW or force is not None:
            mode = MODE_GRID_CHARGE  # charge complète demandée tout de suite (N3)
            sunny = None
        elif sunny is not None and (blind or mode in (None, MODE_OFF, MODE_GRID_CHARGE)):
            mode = MODE_SMART_CHARGE  # stocke le surplus, n'achète rien ; ailleurs, le plan décide de la décharge
        if mode is None and self.car_on_battery:
            mode = MODE_SMART
        if mode is None:
            return
        if mode == MODE_OFF and self.calibrating_units:
            mode = MODE_SMART  # pas de batterie à l'arrêt pendant une calibration
        elif mode == MODE_SMART:
            # P1 : nuit sur batterie, arrêt dès que le niveau atteint le plancher du pas en cours
            floor = plan.floor_at(now)
            soc = src.state_float(self.hass, self.battery_entities.get("electric_level"))
            if floor is not None and soc is not None and soc <= floor:
                mode = MODE_SMART_CHARGE  # ne décharge plus, stocke encore un éventuel surplus
        if self.car_on_battery and mode in (MODE_OFF, MODE_SMART_CHARGE):
            mode = MODE_SMART  # v1.8.0 : « Solaire et batteries » choisi pour la voiture
        night = plan.window_end.isoformat() if plan.window_end else None
        if mode == MODE_GRID_CHARGE:
            if self.fc_action != ACTION_NOW and force is None:  # une charge de jour n'avance pas celle de la nuit
                self._charging_night = night
        elif (
            plan.state == PLAN_CHARGE
            and sunny is None
            and night is not None
            and self._charging_night == night
            and plan.window_start <= now < plan.window_end
        ):
            # Charge déjà commencée cette nuit : le recalcul peut repousser l'heure
            # de début (le SOC a monté), mais on ne s'arrête pas en chemin.
            # La batterie s'arrête seule au SOC cible.
            mode = MODE_GRID_CHARGE
        self._battery_mode = mode
        select_id = self.battery_entities.get("operating_mode")
        current = src.state_str(self.hass, select_id)
        if current == "group":
            # Batterie membre d'un Groupe : c'est le Groupe qu'il faut piloter
            self._issue("member_battery", True, "member_battery")
            return
        self._issue("member_battery", False, "member_battery")
        regulation = src.state_str(self.hass, self.battery_entities.get("regulation_state"))
        self._issue("battery_degraded", regulation == "degraded", "battery_degraded")
        if mode == MODE_GRID_CHARGE:
            await self._set_number("import_limit", self.import_limit)
            target = 100.0 if self.fc_action in (ACTION_NOW, ACTION_TONIGHT) else plan.target_soc
            if force is not None:
                target = force.target
            await self._set_number("charge_target_soc", target)
        if current != mode:
            st = self.hass.states.get(select_id) if select_id else None
            if st is not None and mode in (st.attributes.get("options") or []):
                await self.hass.services.async_call(
                    "select", "select_option", {"entity_id": select_id, "option": mode}, blocking=True
                )
        if force is None:
            self.force_return = False
        await self._async_apply_soc(plan, now)
        self._solar_first = first
        await self._async_write_ceilings(now)
        await self._async_declare(True, now)

    async def _async_apply_soc(self, plan: Plan, now: datetime) -> None:
        """SOC max à 100 % (D5) et retour aux réglages de l'utilisateur, batterie par batterie."""
        if not self.e2_ok:
            return
        self._soc_checked = now
        before = copy.deepcopy(self.keeper.dump())
        writes = self.keeper.writes(self._soc_targets(), now, None, self.full_charge)
        for entity_id, value in writes:
            await self._set_soc_entity(entity_id, value)
        if self.keeper.dump() != before:
            self._save()  # y compris une restitution confirmée (R2)
            self._notify_listeners()

    async def _async_release(self) -> None:
        """Rend leurs réglages aux batteries et retire la déclaration de pilote.

        R2 (v1.3.6) : la restitution reste « en attente » jusqu'à ce que la batterie
        affiche la valeur rendue ; au redémarrage, la valeur posée encore affichée
        n'est donc jamais prise pour le réglage de l'utilisateur.
        """
        for entity_id, value in self.keeper.restore_all(dt_util.now()):
            await self._set_soc_entity(entity_id, value)
        if self.ceilings_ok:
            for key in CEILING_KEYS:
                eid = self.ceiling_entities.get(key)
                value = 0.0 if key == "excluded_power" else self._entity_max(eid)
                if eid and value is not None:
                    try:
                        await self.hass.services.async_call(
                            "number", "set_value", {"entity_id": eid, "value": value}, blocking=True
                        )
                    except Exception as err:  # noqa: BLE001
                        _LOGGER.debug("%s non rendu : %s", eid, err)
            for eid in self.min_entities.values():
                await self._write_entity(eid, 0.0)
        await self._async_sync_peak(release=True)
        self._written.clear()
        self._save()
        await self._async_declare(False, dt_util.now())

    async def _async_declare(self, active: bool, now: datetime) -> None:
        """Déclaration de pilote externe auprès de Zendure Local (≥ 1.4.0, D6).

        Renouvelée toutes les 15 minutes ; sans renouvellement, Zendure Local
        réaffiche seul ses réglages au bout de 30 minutes.
        """
        if not self.hass.services.has_service(BATTERY_DOMAIN, EXTERNAL_CONTROL_SERVICE):
            return
        if active and self._last_declare and now - self._last_declare < timedelta(
            minutes=EXTERNAL_CONTROL_RENEW_MIN
        ):
            return
        for dev in self.battery_device_ids:
            try:
                await self.hass.services.async_call(
                    BATTERY_DOMAIN,
                    EXTERNAL_CONTROL_SERVICE,
                    {
                        "device_id": dev,
                        "active": active,
                        "controller": CONTROLLER_NAME,
                        "controlled_keys": self.controlled_keys(dev),
                    },
                    blocking=True,
                )
            except Exception as err:  # noqa: BLE001
                _LOGGER.debug("Déclaration de pilote refusée pour %s : %s", dev, err)
        self._last_declare = now if active else None

    # ------------------------------------------------------------ interface (E1)
    @property
    def battery_device_ids(self) -> list[str]:
        target = self.cfg[CONF_BATTERY_DEVICE]
        return [target] + [d for d in self.units if d != target]

    @property
    def controlled_device_ids(self) -> list[str]:
        out = self.battery_device_ids if self.battery_control else []
        return out + [d for d in self._router_sent]

    def controlled_keys(self, device_id: str) -> list[str]:
        keys: list[str] = []
        if device_id == self.cfg[CONF_BATTERY_DEVICE]:
            keys += ["operating_mode", "import_limit", "charge_target_soc"]
            if self.ceilings_ok:
                keys += list(CEILING_KEYS) + list(self.min_entities)
        if self.e2_ok and device_id in self.unit_soc:
            keys += list(UNIT_SOC_KEYS)
        return keys

    @property
    def controlled_entities(self) -> list[str]:
        if not self.battery_control:
            return []
        out = [self.battery_entities.get(k) for k in ("operating_mode", "import_limit", "charge_target_soc")]
        if self.ceilings_ok:
            out += [self.ceiling_entities.get(k) for k in CEILING_KEYS] + list(self.min_entities.values())
        if self.e2_ok:
            for dev in self.units:
                out += [self.unit_soc.get(dev, {}).get(k) for k in UNIT_SOC_KEYS]
        return [e for e in out if e]

    @property
    def interface_attributes(self) -> dict[str, Any]:
        return {
            "controlled_device_id": self.cfg[CONF_BATTERY_DEVICE],
            "controlled_device_ids": self.controlled_device_ids,
            "controlled_entities": self.controlled_entities,
            "interface_version": INTERFACE_VERSION,
            # Pour la carte : batteries seules, pilotées ou non (les routeurs n'y figurent pas)
            "battery_device_ids": self.battery_device_ids,
        }

    # ------------------------------------------------------------ puissance à ne pas couvrir (N1)
    def _excluded_loads(self) -> list[dict[str, Any]]:
        return [l for l in self.cfg.get(CONF_LOADS) or [] if not l.get(LOAD_BATTERY, True)]

    def _excluded_sources(self) -> list[str]:
        out = []
        for load in self._excluded_loads():
            out += [load.get(LOAD_POWER_SENSOR), load.get(LOAD_STATE_ENTITY)]
        return [x for x in out if x]

    def _excluded_power_w(self) -> float:
        """Puissance des consommateurs en marche que les batteries ne doivent pas alimenter."""
        total = 0.0
        for load in self._excluded_loads():
            p = src.power_w(self.hass, load.get(LOAD_POWER_SENSOR))
            if p is not None:
                if p > float(load.get(LOAD_THRESHOLD) or (50 if load.get(LOAD_ROUTER) else 100)):
                    total += p
                continue
            if src.state_str(self.hass, load.get(LOAD_STATE_ENTITY)) == "on":
                total += float(load.get(LOAD_POWER) or 0)
        return total

    @callback
    def _on_excluded_change(self, _event: Event) -> None:
        if self._excluded_pending is None:
            self._excluded_pending = async_call_later(self.hass, 10, self._excluded_update)

    async def _excluded_update(self, _now=None) -> None:
        self._excluded_pending = None
        if self.battery_piloted and self.ceilings_ok:
            await self._async_write_ceilings(dt_util.now())

    def _entity_max(self, entity_id: str | None) -> float | None:
        st = self.hass.states.get(entity_id) if entity_id else None
        try:
            value = float(st.attributes.get("max")) if st else None
        except (TypeError, ValueError):
            value = None
        if value is not None:
            self._max_cache[entity_id] = value
        return value if value is not None else self._max_cache.get(entity_id)

    async def _write_key(self, key: str, value: float, now: datetime, *, delta: float) -> None:
        """Écrit un plafond Zendure s'il a assez changé (jamais en flash côté Zendure)."""
        eid = self.ceiling_entities.get(key) or self.min_entities.get(key)
        if eid is None:
            return
        last = self._written.get(key)
        current = src.state_float(self.hass, eid)
        if current is not None and abs(current - value) < 1:
            self._written[key] = (value, now)
            return
        if last and abs(last[0] - value) < delta and now - last[1] < timedelta(minutes=5):
            return
        await self.hass.services.async_call(
            "number", "set_value", {"entity_id": eid, "value": value}, blocking=True
        )
        self._written[key] = (value, now)

    async def _async_write_ceilings(self, now: datetime) -> None:
        """Plafonds de charge / décharge (routeur) et puissance à ne pas couvrir (N1, N5)."""
        if not (self.ceilings_ok and self.battery_piloted):
            return
        # Charge réseau en cours : le plafond « routeur d'abord » est levé
        ceiling, no_discharge = combine(
            list(self.router_decisions.values()), grid_charging=self._battery_mode == MODE_GRID_CHARGE
        )
        if self.calibrating_units:
            no_discharge = False  # jamais de puissance bloquée à 0 W pendant une calibration
        maxc = self._entity_max(self.ceiling_entities.get("charge_power_limit"))
        maxd = self._entity_max(self.ceiling_entities.get("discharge_power_limit"))
        self.excluded_w = self._excluded_power_w() + self.car_solar_w()  # v1.8.0 : voiture au surplus
        lv, force, hold = self.levels, self.battery_forced, self._update_level_hold()
        if force is None and self._battery_mode != MODE_GRID_CHARGE:
            force = self.battery_solar  # v1.7.0 : même règle, puissance choisie avant toute autre limite
        try:
            if maxc is not None:
                value = maxc if ceiling is None else min(maxc, ceiling)
                spread = self._spread_ceiling_w(now)
                if spread is not None:
                    value = min(value, spread)
                if self._battery_mode == MODE_GRID_CHARGE and self.fc_power_w is not None:
                    value = min(value, self.fc_power_w)  # v1.4.12 : puissance choisie
                if force is not None:
                    value = min(maxc, force.power_w or maxc)
                elif hold:
                    value = 0.0  # v1.6.0 : niveau maximum voulu atteint
                else:
                    value = min(value, lv.charge_power_max or value)
                await self._write_key("charge_power_limit", round(value / 10) * 10, now, delta=100)
            if maxd is not None:
                value = 0.0 if no_discharge else min(maxd, lv.discharge_power_max or maxd)
                await self._write_key("discharge_power_limit", value, now, delta=1)
            for key in self.min_entities:
                # Batterie sous son SOC minimum : tout le soleil compte, même une petite puissance
                value = 0.0 if self.below_min and key == "charge_power_min" else getattr(lv, key) or 0.0
                await self._write_key(key, value, now, delta=1)
            await self._write_key("excluded_power", round(self.excluded_w / 10) * 10, now, delta=50)
        except Exception as err:  # noqa: BLE001
            _LOGGER.warning("Plafonds Zendure non écrits : %s", err)

    def _spread_ceiling_w(self, now: datetime) -> float | None:
        """C8 : pendant une charge étalée, puissance qui finit à temps avec 25 % de réserve.

        Un gros consommateur fait baisser la charge (limite de soutirage de Zendure) ;
        au calcul suivant, le temps restant ayant diminué, la puissance remonte."""
        plan = self.plan
        if (
            self._battery_mode != MODE_GRID_CHARGE
            or plan is None
            or plan.charge_power_w is None
            or plan.target_soc is None
            or plan.window_end is None
            or self.fc_action in (ACTION_NOW, ACTION_TONIGHT)
            or self.battery_forced is not None
        ):
            return None
        cap = src.state_float(self.hass, self.battery_entities.get("usable_capacity"))
        soc = src.state_float(self.hass, self.battery_entities.get("electric_level"))
        maxc = src.state_float(self.hass, self.battery_entities.get("max_charge_power")) or self._last_max_charge
        if not cap or soc is None or not maxc:
            return None
        eta = self.efficiency_used ** 0.5
        remaining = max(0.0, (plan.target_soc - soc) / 100 * cap / eta)
        finish = plan.window_end - timedelta(minutes=int(self.cfg[CONF_FINISH_ADVANCE]))
        hours = (finish - now).total_seconds() / 3600
        return round(spread_power_w(remaining, hours, maxc))

    async def _async_hygiene(self, dev: str, ents: dict[str, str], now: datetime) -> bool:
        """C1 : hygiène du ballon à faire ? F1ATB ≥ 1.2.0 le dit ; sinon la sonde, toutes les 10 min."""
        own = src.state_str(self.hass, ents.get("hygiene_due"))
        if own in ("on", "off"):
            self.router_hygiene[dev] = own == "on"
            return self.router_hygiene[dev]
        last = self._hygiene_checked.get(dev)
        if last is None or now - last >= timedelta(minutes=10) or dev not in self.router_hygiene:
            self._hygiene_checked[dev] = now
            temps = await src.async_means(self.hass, ents.get("water_temperature"), now - timedelta(hours=25), now)
            self.router_hygiene[dev] = hygiene_due_from(temps, now)
        return self.router_hygiene[dev]

    def _plan_spare(self, now: datetime) -> float | None:
        """C7 : avance des batteries sur le plan du jour et du lendemain, None sans soleil."""
        plan = self.plan
        cap = src.state_float(self.hass, self.battery_entities.get("usable_capacity"))
        if plan is None or not plan.steps or not cap or plan.soc_min is None:
            return None
        return solar_spare(plan.steps, now, cap, plan.soc_min, self.efficiency_used ** 0.5)

    async def _async_check_hygiene_missed(self, now: datetime) -> None:
        """C6 : à la fin des heures creuses, une alerte si l'hygiène d'un ballon n'est pas faite."""
        plan = self.plan
        fire, self._hygiene_window = window_passed(self._hygiene_window, plan.window_end if plan else None, now)
        if not fire:
            return
        for r in self.routers:
            dev = r["device_id"]
            if r.get("usage", "water_heater") != "water_heater" or not self.router_hygiene.get(dev):
                continue
            ents = self.router_entities.get(dev, {})
            # C10 (v1.4.7) : un routeur qui suit lui-même l'hygiène (F1ATB ≥ 1.2.0) envoie sa propre alerte
            if not chef_alerts_hygiene(src.state_str(self.hass, ents.get("hygiene_due"))):
                continue
            temp = src.state_float(self.hass, ents.get("water_temperature"))
            await self._async_send(
                "notify_hygiene_missed",
                {"name": r.get("name") or "", "temperature": "-" if temp is None else self._fmt_num(temp, 1)},
            )

    # ------------------------------------------------------------ routeurs F1ATB (N5)
    async def _async_control_routers(self, now: datetime) -> None:
        if not self.routers:
            self.router_status = []
            return
        hass = self.hass
        has_service = hass.services.has_service(ROUTER_DOMAIN, EXTERNAL_CONTROL_SERVICE)
        b = self.battery_entities
        bat_w = src.state_float(hass, b.get("battery_power"))
        maxc = src.state_float(hass, b.get("max_charge_power")) or self._last_max_charge or 2400.0
        missing = src.state_float(hass, b.get("missing_energy"))
        soc = src.state_float(hass, b.get("electric_level"))
        grid = src.power_w(hass, self.cfg.get(CONF_POWER_SENSOR))
        priority = self.cfg[CONF_ROUTER_PRIORITY]
        surplus = self.tomorrow_surplus_kwh
        range_kwh = self._battery_range_kwh or 0.0
        self.router_spare = self._plan_spare(now)
        # v1.6.0 : puissance maximale voulue, niveau maximum atteint, batterie sous son minimum
        maxc = min(maxc, self.levels.charge_power_max or maxc)
        full = (missing is not None and missing <= 0.05) or self.level_hold
        if self.below_min:
            priority, full, self.router_spare = "battery_first", False, None
        # v1.7.0 : batterie demandée au surplus solaire, elle passe avant l'eau jusqu'à la puissance choisie
        sun_bat = self.battery_solar
        if sun_bat is not None:
            priority, self.router_spare = "battery_first", None
            maxc = min(maxc, sun_bat.power_w or maxc)
        status = []
        for r in self.routers:
            dev = r["device_id"]
            ents = self.router_entities.get(dev, {})
            connected = src.state_str(hass, ents.get("connected"))
            online = connected == "on" if ents.get("connected") else bool(ents)
            enabled = src.state_str(hass, ents.get("control_enabled")) != "off"
            routed = src.power_w(hass, ents.get("routed_power"))
            load_w = self._router_power_w(dev, ents)
            reached = src.state_str(hass, ents.get("target_reached")) == "on"
            on_slot = self._router_on_slot(ents)
            ballon_sun_ok = self._ballon_sun_ok(dev)
            temperature = src.state_float(hass, ents.get("water_temperature"))
            hygiene = await self._async_hygiene(dev, ents, now) if r.get("usage", "water_heater") == "water_heater" else False
            piloted = (
                self.auto_control and self.router_control.get(dev, True) and online and enabled and has_service
            )
            reason = "offline" if not online else ("display_only" if not enabled else "autonomous")
            # Chauffe déplacée par le Chef (option « Le Chef peut déplacer la chauffe »)
            w = self.router_windows.get(dev)
            shifted = bool(w and w["shifted"] and now < max(w["end"], w["slot_end"]))
            force_heat = False
            if shifted and w["start"] <= now < w["end"]:
                live = on_slot_outlook(temperature, w["t_below"], reached, ballon_sun_ok, hygiene)
                if live != OUTLOOK_HEAT:
                    self._router_heat_done[dev] = w["start"]  # ballon chaud : fenêtre terminée
                force_heat = live == OUTLOOK_HEAT and self._router_heat_done.get(dev) != w["start"]
            asked = self._water_decision(dev) if piloted else None  # v1.6.0 : « Chauffer l'eau »
            if asked is not None:
                self.router_decisions[dev] = asked
                reason = asked.reason
                if asked.force:
                    await self._async_apply_opening(dev)
                await self._async_router_apply(dev, asked, now)
            elif piloted:
                logic = self.router_logic.setdefault(dev, RouterLogic())
                inputs = RouterInputs(
                    now=now,
                    priority=priority,
                    routed_w=routed,
                    load_w=load_w,
                    target_reached=reached,
                    on_slot=on_slot,
                    battery_w=bat_w,
                    max_charge_w=maxc,
                    all_full=full,
                    grid_export=grid is not None and grid < -30,
                    soc=soc,
                    summer_soc=float(self.cfg[CONF_SUMMER_SOC]),
                    batteries_sun_ok=surplus is not None and surplus >= range_kwh,
                    ballon_sun_ok=ballon_sun_ok,
                    force_heat=force_heat,
                    slot_shifted=shifted,
                    hygiene_due=hygiene,
                    spare_kwh=self.router_spare,
                )
                water = self.water_solar(dev)
                if water is not None:  # v1.7.0
                    dec = solar_request(
                        logic, inputs, self.below_min or sun_bat is not None, water.gives_back(now)
                    )
                else:
                    dec = logic.step(inputs)
                self.router_decisions[dev] = dec
                reason = dec.reason
                await self._async_router_apply(dev, dec, now)
            else:
                self.router_decisions.pop(dev, None)
                if dev in self._router_sent:
                    await self._async_release_routers([dev])
            status.append(
                {
                    "device_id": dev,
                    "name": r.get("name") or src.device_name(hass, dev),
                    "usage": r.get("usage", "water_heater"),
                    "online": online,
                    "control_enabled": enabled,
                    "piloted": piloted,
                    "switch_on": self.router_control.get(dev, True),
                    "temperature": temperature,
                    "routed_power": routed,
                    "target_reached": reached,
                    "on_slot": on_slot,
                    "state": reason,
                    "hygiene_due": hygiene,  # v1.4.6 (C1)
                    "spare_kwh": self.router_spare,  # v1.4.6 (C7)
                    "next_on": self._router_next_on(dev, ents, now, temperature, reached, ballon_sun_ok),
                }
            )
        self.router_status = status
        await self._async_check_router_threshold(now)
        await self._async_check_hygiene_missed(now)

    def _router_power_w(self, device_id: str, ents: dict[str, str]) -> float | None:
        """Puissance du ballon : `load_power`, sinon `water_heater_power` (1.1.x), sinon la saisie."""
        for key in ("load_power", "water_heater_power"):
            value = src.power_w(self.hass, ents.get(key))
            if value:
                return value
        return self._router_load_w(device_id)

    def _router_on_slot(self, ents: dict[str, str]) -> bool:
        """Plage ON du planning : `on_slot_active`, sinon le capteur `planning` (1.1.x), sinon `status`.

        `status` passe à « blocked » dès que le Chef verrouille le routeur : il ne
        montre jamais « on_slot » à un routeur verrouillé, qui restait alors bloqué
        toute la plage ON. `planning` donne la plage du planning, verrouillé ou non.
        """
        if ents.get("on_slot_active"):
            return src.state_str(self.hass, ents["on_slot_active"]) == "on"
        if ents.get("planning"):
            return src.state_str(self.hass, ents["planning"]) == "on"
        return src.state_str(self.hass, ents.get("status")) == "on_slot"

    def _ballon_sun_ok(self, dev: str) -> bool:
        """Le soleil de demain suffit-il à chauffer le ballon (après les batteries en « batteries d'abord ») ?"""
        surplus = self.tomorrow_surplus_kwh
        if surplus is None:
            return False
        need = self.router_daily_kwh.get(dev) or float(self.cfg[CONF_ROUTER_DAILY_KWH])
        spare = surplus - ((self._battery_range_kwh or 0.0) if self.cfg[CONF_ROUTER_PRIORITY] == "battery_first" else 0.0)
        return spare >= need

    def _router_slot(self, ents: dict[str, str], now: datetime) -> tuple[datetime, datetime, float | None] | None:
        state = self.hass.states.get(ents["planning"]) if ents.get("planning") else None
        # C4 (v1.4.6) : les plages ON qui se suivent comptent pour une seule
        return merged_on_slot(state.attributes.get("slots") if state else None, now)

    def _router_plan_windows(self, now: datetime) -> None:
        """Prochaine plage ON de chaque routeur et ce que le Chef en fera, avant le plan des batteries.

        Une chauffe déplacée qui a commencé ne bouge plus jusqu'à la fin de la plage
        qu'elle remplace : sinon le ballon pourrait chauffer deux fois.
        """
        out: dict[str, dict[str, Any]] = {}
        for r in self.routers:
            dev = r["device_id"]
            ents = self.router_entities.get(dev, {})
            old = self.router_windows.get(dev)
            if old and old["shifted"] and old["start"] <= now < max(old["end"], old["slot_end"]):
                out[dev] = old
                continue
            slot = self._router_slot(ents, now)
            if slot is None:
                continue
            start, end, t_below = slot
            piloted = self.auto_control and self.router_control.get(dev, True)
            power = self._router_power_w(dev, ents)
            need = self.router_daily_kwh.get(dev) or float(self.cfg[CONF_ROUTER_DAILY_KWH])
            heat_end = end
            if power:
                heat_end = min(end, start + timedelta(hours=need / (power / 1000)) + timedelta(minutes=15))
            out[dev] = {
                "start": start,
                "end": end,
                "heat_end": heat_end,
                "slot_start": start,
                "slot_end": end,
                "t_below": t_below,
                "shifted": False,
                "why": None,
                "previous": old["start"] if old and old["shifted"] else None,
                "outlook": on_slot_outlook(
                    src.state_float(self.hass, ents.get("water_temperature")),
                    t_below,
                    src.state_str(self.hass, ents.get("target_reached")) == "on",
                    piloted and self._ballon_sun_ok(dev),
                    self.router_hygiene.get(dev, True),
                ),
            }
        self.router_windows = out

    def _router_shift_windows(self, steps: list[Step], plan: Plan, now: datetime) -> bool:
        """Option « Le Chef peut déplacer la chauffe » : place chaque chauffe prévue cette nuit.

        La fenêtre garde la durée de la plage ON, reste dans les mêmes heures creuses
        et évite d'abord un dépassement de la puissance souscrite, puis la charge des
        batteries (charge programmée, charge complète, calibration). Renvoie True si
        une fenêtre a changé : le plan des batteries doit alors être refait.
        """
        if not self.cfg.get(CONF_ROUTER_SHIFT) or not self.auto_control or not steps or not self.import_limit:
            return False
        step_h = STEP_MINUTES / 60
        charge = {sp.start: sp.charge_kwh for sp in plan.steps}
        changed = False
        for r in self.routers:
            dev = r["device_id"]
            w = self.router_windows.get(dev)
            if not w or w["outlook"] != OUTLOOK_HEAT or not self.router_control.get(dev, True):
                continue
            if min(w["start"], w["slot_start"]) <= now:
                continue  # plage ou chauffe déjà commencée
            power = self._router_power_w(dev, self.router_entities.get(dev, {}))
            if not power:
                continue
            night = []
            for st in steps:
                charge_w = charge.get(st.start, 0.0) / step_h * 1000
                busy = st.consumption_kwh / step_h * 1000 + self._loads_w(st.start, now, exclude=dev) + charge_w
                night.append(NightStep(st.start, st.off_peak, busy, charge_w > 0))
            start, end, why = choose_heat_window(
                night, STEP, w["slot_start"], w["slot_end"], power, self.import_limit, w.get("previous")
            )
            shifted = why is not None
            if shifted != w["shifted"] or start != w["start"]:
                changed = True
            w.update(start=start, end=end, shifted=shifted, why=why)
        return changed

    def _router_next_on(
        self, dev: str, ents: dict[str, str], now: datetime, temperature: float | None, reached: bool, sun_ok: bool
    ) -> dict[str, Any] | None:
        """Prochaine chauffe en heures creuses et ce que le Chef en fera (commentaire de la carte Énergie)."""
        w = self.router_windows.get(dev)
        if w is None or now >= max(w["end"], w["slot_end"]):
            slot = self._router_slot(ents, now)
            if slot is None:
                return None
            start, end, t_below = slot
            w = {"start": start, "end": end, "slot_start": start, "slot_end": end, "t_below": t_below, "shifted": False, "why": None}
        outlook = on_slot_outlook(temperature, w["t_below"], reached, sun_ok, self.router_hygiene.get(dev, True))
        shifted = w["shifted"] and outlook == OUTLOOK_HEAT
        if shifted and self._router_heat_done.get(dev) == w["start"]:
            outlook, shifted = OUTLOOK_HOT, False
        start, end = (w["start"], w["end"]) if shifted else (w["slot_start"], w["slot_end"])
        return {
            "start": start.isoformat(),
            "end": end.isoformat(),
            "slot_start": w["slot_start"].isoformat(),
            "slot_end": w["slot_end"].isoformat(),
            "t_below": w["t_below"],
            "outlook": outlook,
            "shifted": shifted,
            "why": w["why"] if shifted else None,
        }

    def _router_load_w(self, device_id: str) -> float | None:
        for load in self.cfg.get(CONF_LOADS) or []:
            if load.get(LOAD_ROUTER) == device_id:
                return float(load.get(LOAD_POWER) or 0) or None
        return None

    async def _router_call(self, service: str, data: dict[str, Any]) -> bool:
        try:
            await self.hass.services.async_call(ROUTER_DOMAIN, service, data, blocking=True)
            return True
        except Exception as err:  # noqa: BLE001
            _LOGGER.warning("Routeur %s : %s refusé (%s)", data.get("device_id"), service, err)
            return False

    async def _async_router_apply(self, dev: str, dec: RouterDecision, now: datetime) -> None:
        """Verrouillage : prise de la clé « mode » puis mode « off » en tant que pilote.

        Contrat ha-routeur-f1atb (≥ 1.1.0) : seules `mode`, `boost` et
        `target_temperature` sont acceptées dans `controlled_keys` ; `set_mode`
        doit porter `controller` (sans lui, l'appel est refusé ou change le mode
        de l'utilisateur pour de bon). La prise de main expire seule au bout de
        30 min, d'où le renouvellement toutes les 15 min. Au déverrouillage, la
        main est rendue aussitôt : le routeur reprend le mode de l'utilisateur.

        Chauffe déplacée (v1.3.4) : même prise de main, mode « forced » envoyé
        par le Chef ; le routeur garde sa température de sécurité.
        """
        sent = self._router_sent.get(dev)
        if not dec.lock and not dec.force and not dec.solar:
            if sent:
                await self._async_release_routers([dev], reset_logic=False)
            return
        mode = "forced" if dec.force else "solar" if dec.solar else "off"
        if dev in self._old_name_routers:
            # Le routeur refuse un autre nom tant que l'ancien tient (30 min) : il est rendu d'abord
            self._old_name_routers.discard(dev)
            await self._router_call(
                EXTERNAL_CONTROL_SERVICE, {"device_id": dev, "active": False, "controller": OLD_NAME}
            )
        if sent and sent.get("mode", "off") == mode and now - sent["at"] < timedelta(minutes=ROUTER_RENEW_MIN):
            return
        keys = list(ROUTER_CONTROLLED_KEYS)
        ok = await self._router_call(
            EXTERNAL_CONTROL_SERVICE,
            {"device_id": dev, "active": True, "controller": CONTROLLER_NAME, "controlled_keys": keys},
        )
        if ok:
            ok = await self._router_call(
                "set_mode", {"device_id": dev, "mode": mode, "controller": CONTROLLER_NAME}
            )
        if ok:
            self._router_sent[dev] = {"keys": keys, "lock": dec.lock, "mode": mode, "at": now}

    async def _async_release_routers(self, devices: list[str] | None = None, *, reset_logic: bool = True) -> None:
        for dev in list(devices if devices is not None else self._router_sent):
            if dev in self._router_sent:
                await self._router_call(
                    EXTERNAL_CONTROL_SERVICE,
                    {"device_id": dev, "active": False, "controller": CONTROLLER_NAME},
                )
                self._router_sent.pop(dev, None)
            if reset_logic:
                self.router_decisions.pop(dev, None)
                if dev in self.router_logic:
                    self.router_logic[dev] = RouterLogic()

    async def _async_check_router_threshold(self, now: datetime) -> None:
        """Seuil Pw du routeur au moins 20 W sous la cible des batteries (0 W), chaque heure."""
        if self._router_threshold_check and now - self._router_threshold_check < timedelta(hours=1):
            return
        self._router_threshold_check = now
        bad = []
        for r in self.routers:
            value = src.state_float(self.hass, self.router_entities.get(r["device_id"], {}).get("routing_power_threshold"))
            if value is not None and value > -20:
                bad.append(f"{r.get('name') or r['device_id']} ({value:g} W)")
        self._issue("router_threshold", bool(bad), "router_threshold", {"routers": ", ".join(bad)})

    # ------------------------------------------------------------ charge complète (N3)
    def full_charge_now_estimate(self) -> dict[str, float | None]:
        """Énergie à acheter et coût estimé d'une charge complète immédiate (confirmation de la carte)."""
        e = self.battery_entities
        cap = src.state_float(self.hass, e.get("usable_capacity"))
        soc = src.state_float(self.hass, e.get("electric_level"))
        price = src.state_float(self.hass, self.tariff_entities.get("prix_actuel"))
        if not cap or soc is None:
            return {"full_charge_now_kwh": None, "full_charge_now_cost": None}
        kwh = max(0.0, cap * (100 - soc) / 100) / max(0.5, self.efficiency_used ** 0.5)
        return {
            "full_charge_now_kwh": round(kwh, 2),
            "full_charge_now_cost": round(kwh * price, 2) if price is not None else None,
        }

    def full_charge_attributes(self) -> dict[str, Any]:
        """v1.4.12 : date, puissance et estimation de la charge complète (cartes)."""
        fc, plan = self.fullcharge, self.plan
        full = plan.full if plan else None
        tonight = plan is not None and self.fc_action == ACTION_TONIGHT
        cap = src.state_float(self.hass, self.battery_entities.get("usable_capacity"))
        due = [d for d in (fc.calibration_due(u) for u in self.units) if d is not None]
        end = full.end if full else (plan.charge_end if tonight else None)
        return {
            "full_charge_at": fc.at.isoformat() if fc.at else None,
            "full_charge_power": self.full_charge_power_w,
            "full_charge_power_max": self.full_charge_power_max,
            "full_charge_power_used": self.fc_power_w,
            "full_charge_end": end.isoformat() if end else None,
            "full_charge_kwh": full.grid_kwh if full else (round(plan.grid_energy_kwh, 2) if tonight else None),
            "full_charge_cost": full.cost if full else None,
            "full_charge_peak_kwh": full.peak_kwh if full else None,
            # Énergie à acheter par point de niveau : estimation de la carte avant de valider
            "full_charge_kwh_per_point": round(cap / 100 / max(0.5, self.efficiency_used ** 0.5), 4) if cap else None,
            "full_charge_calibration": min(due).isoformat() if due else None,
        }

    async def _async_notify_full_charge(self) -> None:
        if self.fullcharge.missed:
            self.fullcharge.missed = False
            await self._async_send("notify_full_charge_missed", {})
        action = self.fc_action
        if action not in (ACTION_SUN, ACTION_TONIGHT, ACTION_NOW):
            return
        key = action + "|" + ",".join(sorted(self.fullcharge.last_full.get(u, "") for u in self.fc_units))
        if self._fc_notified == key or self.cfg[CONF_NOTIFY_LEVEL] == "none":
            return
        self._fc_notified = key
        self._save()
        names = ", ".join(src.device_name(self.hass, u) for u in self.fc_units) or "-"
        await self._async_send(f"notify_full_charge_{action}", {"batteries": names})

    # ------------------------------------------------------------ puissance au tableau
    @property
    def board_power_w(self) -> float | None:
        return src.power_w(self.hass, self.cfg.get(CONF_POWER_SENSOR))

    def running_loads(self) -> list[dict[str, Any]]:
        now = dt_util.now()
        out = []
        for load in self.cfg.get(CONF_LOADS) or []:
            p = src.power_w(self.hass, load.get(LOAD_POWER_SENSOR))
            st = src.state_str(self.hass, load.get(LOAD_STATE_ENTITY))
            running = None
            if p is not None:
                running = p > float(load.get(LOAD_THRESHOLD) or 100)
            elif st is not None:
                running = st == "on"
            out.append(
                {
                    "name": load.get(LOAD_NAME),
                    "power_w": float(load.get(LOAD_POWER) or 0),
                    "current_w": p,
                    "running": running,
                    "usual_now": in_window(now, parse_window(load.get(LOAD_WINDOW))),
                    "battery": bool(load.get(LOAD_BATTERY, True)),
                    "router": load.get(LOAD_ROUTER),
                }
            )
        return out

    async def _set_number(self, key: str, value: float | None) -> None:
        entity_id = self.battery_entities.get(key)
        if entity_id is None or value is None:
            return
        current = src.state_float(self.hass, entity_id)
        if current is not None and abs(current - value) < 0.5:
            return
        await self.hass.services.async_call(
            "number", "set_value", {"entity_id": entity_id, "value": value}, blocking=True
        )

    async def _async_cycle_efficiency(self, counters: dict[str, list[str]], end: datetime) -> dict[str, Any] | None:
        """F2 (v1.4.1) : rendement sur 90 jours = (rendu + variation du stock) ÷ chargé.

        Compteurs côté prise s'ils existent, sinon ceux du pack ; stock = niveau de charge
        du groupe × capacité utile, au début et à la fin de la période enregistrée.
        """
        level = self.battery_entities.get("electric_level")
        capacity = src.state_float(self.hass, self.battery_entities.get("usable_capacity"))
        if not level or not capacity:
            return None
        socs = await src.async_hourly_means(self.hass, level, end - timedelta(days=CYCLE_EFFICIENCY_DAYS), end)
        if len(socs) < 48:
            return None
        t0, t1 = min(socs), max(socs)
        if counters.get("energy_grid_input") and counters.get("energy_output_home"):
            key_in, key_out = "energy_grid_input", "energy_output_home"
        else:
            key_in, key_out = "energy_charged", "energy_discharged"
        ids_in, ids_out = list(counters.get(key_in) or []), list(counters.get(key_out) or [])
        if not ids_in or not ids_out:
            return None
        sums = await src.async_hourly_sums(self.hass, ids_in + ids_out, t0, t1 + timedelta(hours=1))

        def total(ids: list[str]) -> float:
            return sum(v for sid in ids for _ts, v in hourly_changes(sums.get(sid, [])))

        charged, delivered = total(ids_in), total(ids_out)
        stock_change = (socs[t1] - socs[t0]) / 100 * capacity
        # D7 (v1.4.8) : mesure provisoire dès 1,5 cycle, ordinaire dès 3 cycles
        eta, provisional = cycle_measure(charged, delivered, stock_change, capacity)
        _first, full = cycle_thresholds(capacity)
        return {
            "efficiency": eta,
            "provisional": provisional,
            "reliable_kwh": round(full, 1),
            "missing_kwh": round(max(0.0, full - charged), 1),
            "since": t0.isoformat(),
            "charged_kwh": round(charged, 1),
            "delivered_kwh": round(delivered, 1),
            "stock_change_kwh": round(stock_change, 2),
            "meters": "ac" if key_in == "energy_grid_input" else "pack",
        }

    def _wear(self) -> float:
        """C4 : usure par kWh restitué, lue dans la Rentabilité solaire si elle est là."""
        manual = float(self.cfg[CONF_WEAR])
        if self.cfg.get(CONF_WEAR_SOURCE, DEFAULTS[CONF_WEAR_SOURCE]) == "solar_payback":
            if not self.wear_entities:  # Rentabilité démarrée, installée ou mise à jour après SEE
                self.wear_entities = src.platform_entities(self.hass, PAYBACK_DOMAIN, PAYBACK_WEAR_KEY)
            values = []
            for eid in self.wear_entities:
                st = self.hass.states.get(eid)
                cap = None
                if st is not None:
                    try:
                        cap = float(st.attributes.get("usable_capacity"))
                    except (TypeError, ValueError):
                        cap = None
                values.append((src.state_float(self.hass, eid), cap))
            wear = weighted_wear(values)
            if wear is not None:
                self.wear_value, self.wear_source = wear, "solar_payback"
                return wear
        self.wear_value, self.wear_source = manual, "manual"
        return manual

    def _off_peak_price(self) -> float | None:
        """Prix moyen des heures creuses de la prochaine nuit, d'après le plan (C2)."""
        plan = self.plan
        if plan is None or plan.window_start is None or plan.window_end is None:
            return None
        prices = [
            sp.price
            for sp in plan.steps
            if plan.window_start <= sp.start < plan.window_end and sp.price is not None
        ]
        return sum(prices) / len(prices) if prices else None

    async def _async_accumulate_savings(self) -> None:
        """Économies du mois : énergie rendue × prix du moment, moins le coût de la recharge.

        Avec les capteurs de provenance de Zendure ≥ 1.7.0 (C1) : le coût de recharge est
        l'énergie réseau réellement chargée × le prix de chaque minute, plus le solaire
        stocké × le prix de revente. Sans eux, la formule de la v1.3.6 reste.
        """
        now = dt_util.now()
        month = now.strftime("%Y-%m")
        if month != self._savings_month:
            if self._savings_month:
                # v1.5.0 : gardé pour le bilan du mois écoulé
                self.last_month_savings = {"month": self._savings_month, "eur": round(self.monthly_savings, 2)}
            self._savings_month, self.monthly_savings = month, 0.0
        last, self._last_tick = self._last_tick, now
        price = src.state_float(self.hass, self.tariff_entities.get("prix_actuel"))
        self.resale_price = src.state_float(self.hass, self.tariff_entities.get("prix_revente"))
        changed = False
        if self.provenance_ok and not self._catching_up:
            changed = await self._async_track_charge_cost(now, price)
        if last is None:
            if changed:
                self._save()
            return
        hours = min((now - last).total_seconds(), 300) / 3600
        power = src.state_float(self.hass, self.battery_entities.get("battery_power"))
        if power is None or price is None:
            if changed:
                self._save()
                self._notify_listeners()
            return
        if power < 0:
            self.monthly_savings += -power / 1000 * hours * price
        elif power > 0 and not self.provenance_ok:
            mode = src.state_str(self.hass, self.battery_entities.get("operating_mode"))
            if mode == MODE_GRID_CHARGE:
                self.monthly_savings -= power / 1000 * hours * price
        self._save()
        self._notify_listeners()

    async def _async_track_charge_cost(self, now: datetime, price: float | None) -> bool:
        """C1 et C2 : coût de la recharge du mois et coût de l'énergie en stock."""
        prov = self.provenance
        grid = src.sum_states(self.hass, prov.get("energy_charged_grid"))
        solar = src.sum_states(self.hass, prov.get("energy_charged_solar"))
        cc = self.charge_cost
        before = cc.last_time
        d_grid, d_solar = cc.deltas(grid, solar)
        resale = self.resale_price
        use_price = price
        gap = (now - before).total_seconds() if before else 0
        if d_grid > 1e-6 and gap > 300:
            # Coupure (redémarrage, Home Assistant arrêté) : rattrapage par tranches de 5 min
            self._catching_up = True
            try:
                cost = await self._async_catch_up_cost(before, now, d_grid, price)
            finally:
                self._catching_up = False
            if cost is not None:
                use_price = cost / d_grid
        g_cost, s_cost = cc.add(now, d_grid, d_solar, use_price, resale)
        self.monthly_savings -= g_cost + s_cost
        # C2 : le coût suit les stocks de Zendure
        s_grid = src.sum_states(self.hass, prov.get("stored_energy_grid"))
        s_solar = src.sum_states(self.hass, prov.get("stored_energy_solar"))
        if s_grid is not None and s_solar is not None:
            sc = self.stock_cost
            if not sc.started:
                sc.start(s_grid, s_solar, self._off_peak_price(), resale)
            else:
                sc.update(s_grid, s_solar, g_cost, s_cost)
            shares = []
            for eid in prov.get("stored_energy_grid") or []:
                st = self.hass.states.get(eid)
                v = st.attributes.get("initial_share") if st else None
                if isinstance(v, (int, float)):
                    shares.append(float(v))
            sc.initial_share = max(shares) / 100 if shares else 0.0
        return bool(d_grid or d_solar or g_cost)

    async def _async_catch_up_cost(
        self, start: datetime, end: datetime, kwh: float, price_now: float | None
    ) -> float | None:
        """Coût de l'énergie chargée pendant une coupure, tranche de 5 minutes par tranche.

        Statistiques à 5 minutes du compteur réseau et historique de l'état de `prix_actuel`.
        Au-delà de leur conservation, le prix de la reprise est pris et le journal le dit.
        """
        ids = self.provenance.get("energy_charged_grid") or []
        sums = await src.async_hourly_sums(self.hass, ids, start, end, period="5minute")
        slices: dict[datetime, float] = defaultdict(float)
        for pts in sums.values():
            for ts, v in hourly_changes(pts):
                slices[ts] += max(0.0, v)
        prices = await src.async_state_history(
            self.hass, self.tariff_entities.get("prix_actuel"), start, end
        )
        seen = sum(slices.values())
        cost, unpriced = value_slices(list(slices.items()), prices, price_now)
        rest = max(0.0, kwh - seen)  # énergie hors des statistiques (trop ancienne, ou pas encore agrégée)
        if rest > 0.01 or unpriced > 0.01:
            if price_now is None:
                return None if seen < 0.01 else (cost / seen) * kwh
            _LOGGER.info(
                "Coût de recharge : %.2f kWh valorisés au prix de la reprise (historique indisponible)",
                rest + unpriced,
            )
        return cost + rest * (price_now or 0.0)

    # ------------------------------------------------------------ notifications
    async def _async_after_plan(self) -> None:
        plan = self.plan
        if plan is None or plan.window_start is None or not self.auto_control:
            return
        now = dt_util.now()
        key = plan.window_end.isoformat()
        level = self.cfg[CONF_NOTIFY_LEVEL]
        if plan.state == PLAN_CHARGE:
            self._watch = {"end": plan.window_end.isoformat(), "target": plan.target_soc}
            self._save()
        if (
            level == "all"
            and self._notified.get("plan") != key
            and plan.window_start - timedelta(hours=1) <= now < plan.window_end
            and plan.state in (PLAN_CHARGE, PLAN_IDLE, PLAN_NOT_PROFITABLE)
        ):
            self._notified["plan"] = key
            await self._async_send_plan(plan)
        if level in ("all", "alerts") and plan.power_alert and self._notified.get("alert") != key:
            if plan.window_start - timedelta(hours=3) <= now < plan.window_end:
                self._notified["alert"] = key
                await self._async_send(
                    "notify_power_alert", {"limit": self._fmt_w(self.import_limit or 0)}
                )
        self._save()

    async def _async_check_end_of_window(self) -> None:
        watch = self._watch
        if not watch:
            return
        end = dt_util.parse_datetime(watch.get("end", ""))
        if end is None or dt_util.now() < end:
            return
        self._watch = None
        self._save()
        soc = src.state_float(self.hass, self.battery_entities.get("electric_level"))
        target = watch.get("target")
        if (
            soc is not None
            and target is not None
            and soc < target - 3
            and self.cfg[CONF_NOTIFY_LEVEL] in ("all", "alerts")
        ):
            await self._async_send(
                "notify_charge_unfinished", {"soc": self._fmt_num(soc, 0), "target": self._fmt_num(target, 0)}
            )

    async def _async_send_plan(self, plan: Plan) -> None:
        if plan.state == PLAN_CHARGE:
            await self._async_send(
                "notify_plan_charge",
                {
                    "energy": self._fmt_kwh(plan.grid_energy_kwh),
                    "soc": self._fmt_num(plan.target_soc or 0, 0),
                    "start": self._fmt_time(plan.charge_start),
                    "gain": self._fmt_eur(plan.forecast_gain_eur),
                },
            )
        elif plan.state == PLAN_NOT_PROFITABLE:
            await self._async_send("notify_plan_not_profitable", {})
        else:
            await self._async_send("notify_plan_idle", {})

    async def _async_send(self, key: str, placeholders: dict[str, str]) -> None:
        service = (self.cfg.get(CONF_NOTIFY_SERVICE) or "").strip()
        if (not service and not self.messenger.sms_target) or self.cfg[CONF_NOTIFY_LEVEL] == "none":
            return
        lang = self.hass.config.language
        texts = await async_get_translations(self.hass, lang, "exceptions", {DOMAIN})
        if not texts and lang != "en":
            texts = await async_get_translations(self.hass, "en", "exceptions", {DOMAIN})
        base = f"component.{DOMAIN}.exceptions"
        message = texts.get(f"{base}.{key}.message", key)
        title = texts.get(f"{base}.notify_title.message", CONTROLLER_NAME)
        try:
            message = message.format(**placeholders)
        except (KeyError, IndexError):
            pass
        # v1.5.0 (I6) : notification, SMS ou les deux, selon le type de message
        await self.messenger.deliver(message_kind(key), title, message)

    # formats selon la langue de Home Assistant
    @property
    def _fr(self) -> bool:
        return (self.hass.config.language or "en").startswith("fr")

    def _fmt_num(self, v: float, digits: int = 1) -> str:
        text = f"{v:.{digits}f}"
        return text.replace(".", ",") if self._fr else text

    def _fmt_kwh(self, v: float) -> str:
        return f"{self._fmt_num(v)} kWh"

    def _fmt_w(self, v: float) -> str:
        return f"{int(round(v))} W"

    def _fmt_eur(self, v: float) -> str:
        return f"{self._fmt_num(v, 2)} €" if self._fr else f"€{v:.2f}"

    def _fmt_time(self, when: datetime | None) -> str:
        if when is None:
            return "-"
        when = dt_util.as_local(when)
        if self._fr:
            return f"{when.hour} h {when.minute:02d}"
        hour12 = when.hour % 12 or 12
        return f"{hour12}:{when.minute:02d} {'AM' if when.hour < 12 else 'PM'}"
