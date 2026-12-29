"""v1.6.0 : bloc Stockage et forçages de la carte SEE (partie Home Assistant).

Réserve, niveau maximum, puissances voulues, protection du contrat, « Charger la batterie »
et « Chauffer l'eau ». Les règles sont dans levels.py et forcing.py ; ce module les relie
aux entités de Zendure Local et du routeur F1ATB. Rien n'est écrit dans les batteries.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime
import logging
from typing import TYPE_CHECKING, Any

from homeassistant.exceptions import ServiceValidationError
from homeassistant.util import dt as dt_util

from . import forcing, sources as src
from .car_control import CarMixin
from .carcharge import CarPilot
from .const import (
    BATTERY_DOMAIN,
    CARD_DEVICES_MAX,
    CONF_BATTERY_DEVICE,
    CONF_LOADS,
    CONF_THREE_PHASE,
    DOMAIN,
    LOAD_BATTERY,
    LOAD_ROUTER,
    POWER_MIN_KEYS,
)
from .forcing import BATTERY, CAR, PAUSE, RUN, STOP, WAIT, WATER, Force
from .fullcharge import ACTION_NOW, ACTION_TONIGHT
from .levels import (
    LEVEL_FULL,
    PEAK_SHARE,
    Levels,
    contract_peak_w,
    evening_reset,
    level_reached,
    ordered,
)
from .planner import MODE_GRID_CHARGE, REASON_RESERVE, apply_full_charge
from .router_logic import RouterDecision

if TYPE_CHECKING:
    from .planner import Battery, Plan, Settings, Step

_LOGGER = logging.getLogger(__name__)

# États affichés du routeur pendant un forçage
R_FORCED, R_FORCED_PAUSE = "forced_heat", "forced_pause"
WATER_HEATER = "water_heater"


class StorageMixin(CarMixin):
    """Ajouté à SEE (manager.Orchestrator)."""

    def _storage_init(self) -> None:
        self.levels = Levels()
        self.forces: dict[str, Force] = {}
        self.force_state: dict[str, str] = {}
        self.force_last: dict[str, dict[str, Any]] = {}  # dernière fin, pour la carte
        self.force_return = False  # charge demandée finie : mode et puissance à rendre, même sans plan
        self._solar_first = False  # v1.7.0 : batterie limitée pour l'eau ou la voiture, à rendre même sans plan
        self._force_notes: list[tuple[str, str]] = []  # (genre, raison) à annoncer
        self.card_devices: list[str] = []
        self.level_hold = False  # niveau maximum atteint : charge arrêtée
        self.min_entities: dict[str, str] = {}  # puissances minimales (Zendure ≥ 1.9.0)
        self.peak_entity: str | None = None  # puissance maximale au compteur (Zendure ≥ 1.8.0)
        self.peak_written: float | None = None  # valeur posée par SEE, à remettre à 0
        self.peak_state = "off"
        self.opening_memo: dict[str, dict[str, Any]] = {}  # routeur → ouverture d'origine
        self._physical_charge_w: float | None = None
        self._car_init()

    def _storage_restore(self, data: dict) -> None:
        self.levels = Levels.load(data.get("levels"))
        for raw in data.get("forces") or []:
            force = Force.load(raw)
            if force is not None:
                self.forces[force.kind] = force
                self._solar_first = self._solar_first or (force.solar and force.kind != BATTERY)
        self.card_devices = [d for d in data.get("card_devices") or [] if isinstance(d, str)][:CARD_DEVICES_MAX]
        if CAR in self.forces:
            self.car_pilot = CarPilot.load(data.get("car_pilot"))
        self.peak_written = data.get("peak_written")
        self.force_return = bool(data.get("force_return"))
        self.opening_memo = {k: dict(v) for k, v in (data.get("opening_memo") or {}).items() if isinstance(v, dict)}

    def _storage_dump(self) -> dict:
        return {
            "levels": self.levels.dump(),
            "forces": [f.dump() for f in self.forces.values()],
            "car_pilot": self.car_pilot.dump() if CAR in self.forces else None,
            "card_devices": self.card_devices,
            "peak_written": self.peak_written,
            "force_return": self.force_return,
            "opening_memo": self.opening_memo,
        }

    def _storage_sources(self) -> None:
        """Entités facultatives de Zendure Local, cherchées avec les autres sources."""
        found = src.find_entities(
            self.hass, BATTERY_DOMAIN, POWER_MIN_KEYS + ("peak_limit",), device_id=self.cfg[CONF_BATTERY_DEVICE]
        )
        self.peak_entity = found.pop("peak_limit", None)
        self.min_entities = found

    # ------------------------------------------------------------ réglages
    @staticmethod
    def _refuse(key: str) -> ServiceValidationError:
        return ServiceValidationError(translation_domain=DOMAIN, translation_key=key)

    async def _storage_changed(self) -> None:
        self._save()
        await self.async_update_plan()

    async def async_set_reserve(self, on: bool) -> None:
        if on and self.reserve_soc >= self.levels.level_max and self.levels.level_max < LEVEL_FULL:
            raise self._refuse("level_order")
        self.levels.reserve_on = on
        await self._storage_changed()

    async def async_set_reserve_soc(self, value: float) -> None:
        value = max(0.0, min(LEVEL_FULL, float(value)))
        if self.levels.reserve_on and value >= self.levels.level_max and self.levels.level_max < LEVEL_FULL:
            raise self._refuse("level_order")
        self.reserve_soc = value
        await self._storage_changed()

    async def async_set_level_max(self, value: float) -> None:
        value = max(0.0, min(LEVEL_FULL, float(value)))
        if self.levels.reserve_on and value <= self.reserve_soc and value < LEVEL_FULL:
            raise self._refuse("level_order")
        self.levels.level_max = value
        self.levels.level_max_until = None
        if value < LEVEL_FULL:
            self.levels.level_max_until = evening_reset(dt_util.now(), self._off_peak_starts())
        await self._storage_changed()

    def _off_peak_starts(self) -> list[datetime]:
        steps = self.plan.steps if self.plan else []
        return [
            dt_util.as_local(b.start) for a, b in zip(steps, steps[1:]) if b.off_peak and not a.off_peak
        ]

    def power_top(self, key: str) -> float | None:
        """Plus forte valeur possible d'une puissance ; None : pas réglable avec ce Zendure Local."""
        side = "charge_power_limit" if key.startswith("charge") else "discharge_power_limit"
        if not self.ceilings_ok or (key in POWER_MIN_KEYS and key not in self.min_entities):
            return None
        return self._entity_max(self.ceiling_entities.get(side))

    def power_setting(self, key: str) -> float | None:
        """Valeur affichée : 0 W pour un minimum sans effet, le maximum pour « aucune limite »."""
        top, value = self.power_top(key), getattr(self.levels, key)
        if top is None:
            return None
        if value is None:
            return 0.0 if key in POWER_MIN_KEYS else top
        return min(value, top)

    async def async_set_power(self, key: str, value: float) -> None:
        top = self.power_top(key)
        is_min = key in POWER_MIN_KEYS
        chosen: float | None = max(0.0, float(value))
        if (is_min and chosen <= 0) or (not is_min and top is not None and chosen >= top):
            chosen = None
        side = key.rsplit("_", 1)[0]
        low = chosen if is_min else getattr(self.levels, f"{side}_min")
        high = getattr(self.levels, f"{side}_max") if is_min else chosen
        if not ordered(low, high if high is not None else top):
            raise self._refuse("power_order")
        setattr(self.levels, key, chosen)
        await self._storage_changed()

    async def async_set_card_devices(self, devices: list[str]) -> None:
        self.card_devices = list(dict.fromkeys(devices))[:CARD_DEVICES_MAX]
        self._save()
        self._notify_listeners()

    # ------------------------------------------------------------ ce que le plan doit savoir
    def _storage_settings(self, settings: Settings, calibrating: bool) -> Settings:
        lv = self.levels
        plan = self.plan
        return replace(
            settings,
            reserve_soc=self.reserve_soc if lv.reserve_on and not calibrating else None,
            reserve_charging=bool(
                self._battery_mode == MODE_GRID_CHARGE and plan is not None and plan.reason == REASON_RESERVE
            ),
            level_max=lv.level_max if lv.level_max < LEVEL_FULL and not calibrating else None,
            level_max_until=lv.level_max_until,
        )

    def _limit_battery(self, battery: Battery) -> Battery:
        """Puissances maximales voulues, comptées dans le plan."""
        self._physical_charge_w = battery.max_charge_w
        lv = self.levels
        if not self.ceilings_ok:
            return battery
        return replace(
            battery,
            max_charge_w=min(battery.max_charge_w, lv.charge_power_max or battery.max_charge_w),
            max_discharge_w=min(battery.max_discharge_w, lv.discharge_power_max or battery.max_discharge_w),
        )

    def _apply_force_to_plan(self, plan: Plan, steps: list[Step], battery: Battery, settings: Settings, now: datetime) -> None:
        """Montre la charge demandée dans le plan, avec sa fin et son coût."""
        force = self.forces.get(BATTERY)
        plan.forced = None
        if force is None or force.solar or not plan.steps:
            return  # surplus solaire : rien n'est acheté, le plan ne change pas
        top = self._physical_charge_w or battery.max_charge_w
        running = self.force_state.get(BATTERY) == RUN
        plan.forced = apply_full_charge(
            plan, steps, replace(battery, max_charge_w=top), settings,
            now if running else max(now, force.at), min(force.power_w or top, top),
            running_now=running, target_soc=force.target,
        )

    @property
    def battery_soc(self) -> float | None:
        return src.state_float(self.hass, self.battery_entities.get("electric_level"))

    @property
    def below_min(self) -> bool:
        """Batterie sous son SOC minimum : le soleil va d'abord aux batteries."""
        soc, low = self.battery_soc, self.user_soc.get("min")
        return self.e2_ok and soc is not None and low is not None and soc < low - 0.5

    def _update_level_hold(self) -> bool:
        """Niveau maximum atteint ? Une charge demandée ou une calibration passe avant lui."""
        exempt = (
            self.force_state.get(BATTERY) == RUN
            or self.fc_action in (ACTION_NOW, ACTION_TONIGHT)
            or bool(self.calibrating_units)
        )
        self.level_hold = not exempt and self.ceilings_ok and level_reached(
            self.battery_soc, self.levels.level_max, self.level_hold
        )
        return self.level_hold

    # ------------------------------------------------------------ limite du contrat
    async def _async_sync_peak(self, release: bool = False) -> None:
        """Réserve sur Oui : Zendure écrête au-delà du contrat, sans toucher au choix de l'utilisateur."""
        eid = self.peak_entity
        if eid is None:
            self.peak_state = "unavailable" if self.levels.reserve_on else "off"
            return
        state = self.hass.states.get(eid)
        current = src.state_float(self.hass, eid)
        if state is None or current is None:
            return
        wanted = None
        if self.levels.reserve_on and not release:
            if not self.subscribed_kva:
                self.peak_state = "unavailable"
                return  # contrat pas encore lu (redémarrage) : la limite posée reste
            wanted = contract_peak_w(
                self.subscribed_kva,
                bool(self.cfg[CONF_THREE_PHASE]),
                state.attributes.get("measured_on"),
                self._entity_max(eid) or 0.0,
            )
        ours = self.peak_written is not None and abs(current - self.peak_written) < 1
        if self.peak_written is not None and not ours and current > 0:
            self.peak_written = None  # l'utilisateur a mis sa propre valeur
            self._save()
        if wanted is None:
            if ours:
                await self._write_entity(eid, 0.0)
            if self.peak_written is not None:
                self.peak_written = None
                self._save()
            self.peak_state = "unavailable" if self.levels.reserve_on and not release else "off"
            return
        if current > 0 and not ours:
            self.peak_state = "user"
            return
        if abs(current - wanted) >= 1:
            # Notée avant l'écriture : un arrêt juste après laisse de quoi la retirer
            self.peak_written = wanted
            self._save()
            await self._write_entity(eid, wanted)
        self.peak_state = "on"

    async def _write_entity(self, entity_id: str, value: float) -> bool:
        try:
            await self.hass.services.async_call(
                "number", "set_value", {"entity_id": entity_id, "value": value}, blocking=True
            )
            return True
        except Exception as err:  # noqa: BLE001
            _LOGGER.warning("%s non réglé : %s", entity_id, err)
            return False

    # ------------------------------------------------------------ forçages : demandes
    def _start_time(self, at: datetime | None) -> datetime:
        now = dt_util.now()
        try:
            return forcing.check_start(dt_util.as_local(at) if at is not None else None, now)
        except ValueError as err:
            raise self._refuse("force_bad_time") from err

    @property
    def force_level_max(self) -> float:
        return self.user_soc.get("max") or LEVEL_FULL

    async def async_force_charge(
        self, target: float, at: datetime | None = None, power_w: float | None = None, solar: bool = False
    ) -> None:
        """« Charger la batterie » : prioritaire, jusqu'au niveau voulu ; solar : avec le surplus seulement."""
        if not self.battery_piloted:
            raise self._refuse("force_needs_battery_control")
        start = self._start_time(at)
        target = min(float(target), self.force_level_max)
        soc = self.battery_soc
        if start <= dt_util.now() and soc is not None and soc >= target - forcing.LEVEL_TOLERANCE:
            raise self._refuse("force_already_there")
        top = self._entity_max(self.ceiling_entities.get("charge_power_limit")) if self.ceilings_ok else None
        if top is None or (power_w is not None and power_w >= top):
            power_w = None
        self.forces[BATTERY] = Force(BATTERY, target, start, power_w, solar=solar)
        await self._async_force_changed()

    def heaters(self) -> list[dict[str, Any]]:
        """Chauffe-eau qui peuvent être forcés, pour la carte."""
        out = []
        for r in self.routers:
            if r.get("usage", WATER_HEATER) != WATER_HEATER:
                continue
            dev = r["device_id"]
            ents = self.router_entities.get(dev, {})
            out.append({
                "device_id": dev,
                "name": r.get("name") or src.device_name(self.hass, dev),
                "power_w": self._router_power_w(dev, ents),
                "power_adjustable": self._opening_entity(dev) is not None,
                "temperature": src.state_float(self.hass, ents.get("water_temperature")),
                "controlled": self.auto_control and self.router_control.get(dev, True),
            })
        return out

    async def async_force_heating(
        self, target: float, at: datetime | None = None, power_w: float | None = None, device_id: str | None = None,
        solar: bool = False,
    ) -> None:
        """« Chauffer l'eau » : prioritaire, jusqu'à la température voulue."""
        heaters = self.heaters()
        heater = next((h for h in heaters if h["device_id"] == device_id), None) if device_id else (
            heaters[0] if heaters else None
        )
        if heater is None:
            raise self._refuse("force_no_router")
        if not heater["controlled"]:
            raise self._refuse("force_needs_router_control")
        if heater["temperature"] is None:
            raise self._refuse("force_no_temperature")
        start = self._start_time(at)
        if start <= dt_util.now() and heater["temperature"] >= target:
            raise self._refuse("force_already_there")
        # Surplus solaire : le routeur suit lui-même le surplus, aucune puissance à régler
        if solar or not heater["power_adjustable"] or forcing.opening_for(power_w, heater["power_w"]) is None:
            power_w = None
        old = self.forces.get(WATER)
        self.forces[WATER] = Force(WATER, float(target), start, power_w, heater["device_id"], solar=solar)
        if old is not None and old.device in self.opening_memo:
            await self._async_restore_opening(old.device)
        await self._async_force_changed()

    async def async_cancel_forcing(self, kinds: list[str] | None = None) -> None:
        for kind in kinds or list(self.forces):
            await self._async_end_force(kind, None)
        await self._storage_changed()

    async def _async_force_changed(self) -> None:
        await self._store.async_save(self._dump())
        await self.async_update_plan()

    # ------------------------------------------------------------ forçages : suivi
    def _sun_up(self) -> bool:
        from homeassistant.helpers.sun import is_up

        return bool(is_up(self.hass))

    def _surplus_refused(self, dev: str) -> bool:
        """v1.7.0 : du surplus attend et le ballon ne le prend pas (thermostat, limite du routeur, planning)."""
        dec = self.router_decisions.get(dev)
        if dec is None or not dec.solar:
            return False
        ents = self.router_entities.get(dev, {})
        if src.state_str(self.hass, ents.get("status")) == "solar_target":
            return True
        draw, grid = src.power_w(self.hass, ents.get("routed_power")), self.board_power_w
        if draw is None or grid is None:
            return False
        charge = src.state_float(self.hass, self.battery_entities.get("battery_power")) or 0.0
        return draw < forcing.IDLE_W and max(0.0, -grid) + max(0.0, charge) > forcing.SURPLUS_W

    def _water_ready(self, dev: str | None) -> bool:
        ents = self.router_entities.get(dev or "", {})
        connected = src.state_str(self.hass, ents.get("connected"))
        online = connected == "on" if ents.get("connected") else bool(ents)
        return online and src.state_str(self.hass, ents.get("control_enabled")) != "off"

    def _heater_waits(self, dev: str, heater_w: float, paused: bool) -> bool:
        """Contrat presque atteint : la chauffe attend. Une charge en cours cède d'elle-même sa place."""
        limit = (self.subscribed_kva or 0) * 1000 * PEAK_SHARE
        grid = self.board_power_w
        if paused and grid is not None:
            grid -= max(0.0, src.state_float(self.hass, self.battery_entities.get("battery_power")) or 0.0)
        return forcing.over_limit(grid, limit, heater_w, paused)

    async def _async_step_forces(self, now: datetime) -> bool:
        """Fait avancer les forçages ; True si l'un d'eux a démarré, s'est arrêté ou mis en pause."""
        changed = False
        for kind, force in list(self.forces.items()):
            if self.forces.get(kind) is not force:
                continue  # remplacé ou annulé pendant l'attente d'un ordre
            if kind == CAR:
                state, reason = await self._async_step_car(force, now)
                if self.forces.get(kind) is not force:
                    changed = True
                    continue
            elif kind == BATTERY:
                if not self.battery_piloted:
                    await self._async_end_force(kind, None)
                    changed = True
                    continue
                power = src.state_float(self.hass, self.battery_entities.get("battery_power"))
                state, reason = force.step(
                    now, self.battery_soc, ready=self.sources_ok, draw_w=power,
                    sun=not force.solar or self._sun_up(),
                )
            else:
                dev = force.device or ""
                if not (self.auto_control and self.router_control.get(dev, False)):
                    await self._async_end_force(kind, None)
                    changed = True
                    continue
                ents = self.router_entities.get(dev, {})
                ready = self._water_ready(dev)
                heater = force.power_w or self._router_power_w(dev, ents) or 2000.0
                state, reason = force.step(
                    now,
                    src.state_float(self.hass, ents.get("water_temperature")) if ready else None,
                    ready=ready,
                    draw_w=src.power_w(self.hass, ents.get("routed_power")),
                    over_limit=not force.solar and self._heater_waits(dev, heater, force.paused),
                    sun=not force.solar or self._sun_up(),
                    refused=force.solar and self._surplus_refused(dev),
                )
            if state == STOP:
                await self._async_end_force(kind, reason)
                changed = True
            elif self.force_state.get(kind) != state:
                self.force_state[kind] = state
                changed = changed or state != WAIT
                self._save()
        return changed

    async def _async_end_force(self, kind: str, reason: str | None) -> None:
        """Fin d'un forçage : SEE reprend la gestion automatique. reason None : demandé par l'utilisateur."""
        force = self.forces.pop(kind, None)
        self.force_state.pop(kind, None)
        if force is None:
            return
        self.force_last[kind] = {
            "reason": reason or "cancelled", "at": dt_util.now().isoformat(), "target": force.target, "solar": force.solar,
        }
        if reason is not None and reason not in forcing.QUIET:
            self._force_notes.append((kind, reason))
        if kind == WATER and force.device:
            await self._async_restore_opening(force.device)
        if kind == BATTERY and force.started is not None:
            self.force_return = True
        if kind == CAR:
            await self._async_end_car(force, reason)
        self._save()

    async def _async_notify_forces(self) -> None:
        notes, self._force_notes = self._force_notes, []
        for kind, reason in notes:
            key = reason if reason in (forcing.MISSED, forcing.THERMOSTAT) else "stopped"
            suffix = "" if key == forcing.THERMOSTAT else f"_{kind}"
            await self._async_send(f"notify_force_{key}{suffix}", {})

    def _running(self, kind: str, solar: bool) -> Force | None:
        force = self.forces.get(kind)
        return force if force is not None and force.solar == solar and self.force_state.get(kind) == RUN else None

    @property
    def battery_forced(self) -> Force | None:
        """Charge demandée en cours, réseau compris."""
        return self._running(BATTERY, False)

    @property
    def battery_solar(self) -> Force | None:
        """v1.7.0 : charge demandée en cours, avec le surplus solaire seulement."""
        return self._running(BATTERY, True)

    def water_solar(self, dev: str) -> Force | None:
        """v1.7.0 : chauffe demandée en cours pour ce routeur, avec le surplus solaire seulement."""
        force = self._running(WATER, True)
        return force if force is not None and force.device == dev else None

    def _water_decision(self, dev: str) -> RouterDecision | None:
        """Consigne du routeur pendant « Chauffer l'eau » ; None : gestion automatique."""
        force = self.forces.get(WATER)
        state = self.force_state.get(WATER)
        if force is None or force.device != dev or state not in (RUN, PAUSE):
            return None
        if state == PAUSE:
            return RouterDecision(True, R_FORCED_PAUSE)
        if force.solar:
            return None  # décidé avec le surplus : router_logic.solar_request
        # Les batteries ne paient pas la chauffe : déjà fait si le ballon est un appareil exclu
        excluded = any(
            l.get(LOAD_ROUTER) == dev and not l.get(LOAD_BATTERY, True) for l in self.cfg.get(CONF_LOADS) or []
        )
        return RouterDecision(False, R_FORCED, no_discharge=not excluded, force=True)

    # ------------------------------------------------------------ puissance de chauffe
    def _opening_entity(self, dev: str) -> str | None:
        eid = self.router_entities.get(dev, {}).get("force_opening")
        return eid if eid and src.state_float(self.hass, eid) is not None else None

    async def _async_apply_opening(self, dev: str) -> None:
        """Baisse « Ouverture si forcée » pour la puissance voulue ; l'origine est notée avant."""
        force = self.forces.get(WATER)
        if force is None or force.power_w is None or dev in self.opening_memo:
            return
        eid = self._opening_entity(dev)
        original = src.state_float(self.hass, eid)
        value = forcing.opening_for(force.power_w, self._router_power_w(dev, self.router_entities.get(dev, {})))
        if eid is None or original is None or value is None or value >= original:
            return
        self.opening_memo[dev] = {"entity_id": eid, "original": original, "written": float(value)}
        await self._store.async_save(self._dump())
        if not await self._write_entity(eid, float(value)):
            self.opening_memo.pop(dev, None)
            self._save()

    async def _async_restore_opening(self, dev: str) -> bool:
        """Remet l'ouverture d'origine, sauf si l'utilisateur l'a changée entre-temps."""
        memo = self.opening_memo.get(dev)
        if memo is None:
            return True
        current = src.state_float(self.hass, memo["entity_id"])
        if current is None:
            return False  # routeur absent : nouvel essai à la minute suivante
        if abs(current - memo["written"]) < 1 and not await self._write_entity(memo["entity_id"], memo["original"]):
            return False
        self.opening_memo.pop(dev, None)
        self._save()
        return True

    async def _async_check_openings(self) -> None:
        """Ouverture restée baissée après un forçage terminé (routeur éteint, redémarrage)."""
        force = self.forces.get(WATER)
        for dev in list(self.opening_memo):
            if force is None or force.device != dev or force.started is None:
                await self._async_restore_opening(dev)

    # ------------------------------------------------------------ attributs pour la carte
    def storage_attributes(self) -> dict[str, Any]:
        lv, plan = self.levels, self.plan
        forced = getattr(plan, "forced", None) if plan else None
        out: dict[str, Any] = {}
        for kind in forcing.KINDS:
            force = self.forces.get(kind)
            out[kind] = None if force is None else force.public()
        if out[BATTERY] is not None and forced is not None:
            out[BATTERY].update(
                end=forced.end.isoformat(), kwh=forced.grid_kwh, cost=forced.cost, peak_kwh=forced.peak_kwh
            )
        car = self.car_attributes()
        if out[CAR] is not None:
            out[CAR].update(car["forcing"])
        return {
            "cars": car["cars"],  # v1.8.0
            "storage": {
                "reserve_on": lv.reserve_on,
                "reserve_soc": self.reserve_soc,
                "level_max": lv.level_max,
                "level_max_until": lv.level_max_until.isoformat() if lv.level_max_until else None,
                "level_reached": self.level_hold,
                "below_min": self.below_min,
                "force_level_max": self.force_level_max,
                "sun_up": self._sun_up(),  # v1.7.0
                "contract_guard": self.peak_state,
                "contract_limit": self.peak_written if self.peak_state == "on" else None,
                "power_min_available": all(k in self.min_entities for k in POWER_MIN_KEYS),
            },
            "forcing": out,
            "forcing_last": self.force_last,
            "heaters": self.heaters(),
            "card_devices": self.card_devices,
        }
