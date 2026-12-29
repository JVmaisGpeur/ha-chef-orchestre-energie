"""v1.8.0 : « Charger la voiture » (partie Home Assistant).

SEE ne touche ni à la prise ni à la voiture : il passe par le suivi de recharge VE (≥ 1.7.0),
qui tient le niveau voulu, l'arrêt en douceur et la coupure de secours. Les règles de puissance
et de pause sont dans carcharge.py. Une charge n'est lancée que si l'utilisateur la demande.
"""

from __future__ import annotations

from datetime import datetime, timedelta
import logging
from typing import Any

from homeassistant.util import dt as dt_util

from . import carcharge, forcing, sources as src
from .carcharge import CarPilot
from .const import CONF_LOADS, EV_CAR_KEYS, EV_DOMAIN, LOAD_BATTERY, LOAD_POWER_SENSOR
from .forcing import BATTERY, CAR, PAUSE, RUN, STOP, Force
from .fullcharge import ACTION_NOW
from .levels import PEAK_SHARE
from .planner import MODE_SMART

_LOGGER = logging.getLogger(__name__)

EV_START, EV_STOP, EV_POWER = "start_charge", "stop_charge", "set_charge_power"
# États du routeur où l'eau prend du surplus, que la voiture peut reprendre
ROUTER_SUN = ("routing", "spare", "forced_sun")
CAR_ON_W = 100.0


class CarMixin:
    """Ajouté à SEE avec StorageMixin, qui tient la liste des demandes."""

    def _car_init(self) -> None:
        self.car_pilot = CarPilot()
        self._car_per_point: dict[str, float] = {}  # kWh à la prise par point de niveau

    # ------------------------------------------------------------ voitures connues
    def cars(self) -> list[dict[str, Any]]:
        """Voitures que le suivi de recharge sait démarrer et arrêter, pour la carte."""
        if not self.hass.services.has_service(EV_DOMAIN, EV_STOP):
            return []  # suivi absent, ou plus ancien que la 1.7.0
        out = []
        for ids in src.ev_vehicles(self.hass, EV_DOMAIN, EV_CAR_KEYS):
            main = self.hass.states.get(ids.get("en_charge", ""))
            a = main.attributes if main is not None else {}
            if not a.get("plug_switch_entity"):
                continue
            out.append(self._car(ids, main, a))
        return out

    def _car(self, ids: dict[str, str], main: Any, a: Any) -> dict[str, Any]:
        eid = ids["en_charge"]
        soc = src.state_float(self.hass, ids.get("niveau_batterie"))
        kwh, minutes = (src.state_float(self.hass, ids.get(k)) for k in ("energie_restante", "duree_restante"))
        charging = main.state == "on"
        goal = a.get("target_soc") or (100.0 if charging else a.get("default_target"))
        if soc is not None and goal and kwh and goal - soc >= 3:
            self._car_per_point[eid] = round(kwh / (goal - soc), 3)
        plug = a.get("plug_switch_entity")
        return {
            "entity_id": eid,
            "name": a.get("display_name") or eid,
            "online": main.state in ("on", "off"),
            "soc": soc,
            "has_soc": bool(a.get("has_soc")),
            "plugged": a.get("plugged"),
            "charging": charging,
            "plug": src.state_str(self.hass, plug),
            "stopping": bool(a.get("stopping")),
            "powers": list(a.get("charge_powers") or []),
            # Puissance habituelle, déduite des estimations du suivi
            "power_w": round(kwh * 60000 / minutes) if kwh and minutes else None,
            "now_w": src.power_w(self.hass, a.get("plug_power_entity")),
            "power_entity": a.get("plug_power_entity"),
            "minutes_left": minutes if charging else None,
            "kwh_per_point": self._car_per_point.get(eid),
        }

    def _find_car(self, entity_id: str | None) -> dict[str, Any] | None:
        cars = self.cars()
        if entity_id is None:
            return cars[0] if cars else None
        return next((c for c in cars if c["entity_id"] == entity_id), None)

    # ------------------------------------------------------------ demande
    async def async_force_car(
        self, target: float, at: datetime | None = None, power_w: float | None = None,
        entity_id: str | None = None, solar: bool = False, battery_help: bool = False,
    ) -> None:
        """« Charger la voiture » : jusqu'au niveau voulu ; solar : avec le surplus seulement ;
        battery_help : avec le surplus et les batteries, jusqu'à leur niveau minimum."""
        solar = solar or battery_help
        car = self._find_car(entity_id)
        if car is None:
            raise self._refuse("force_no_car")
        if not car["online"]:
            raise self._refuse("force_car_silent")
        start = self._start_time(at)
        target = min(100.0, float(target))
        if target < 100 and not car["has_soc"]:
            raise self._refuse("force_car_no_level")
        if start <= dt_util.now() and car["soc"] is not None and car["soc"] >= target:
            raise self._refuse("force_already_there")
        if solar and not car["powers"]:
            raise self._refuse("force_car_no_power")
        if not car["powers"] or (power_w is not None and power_w >= max(car["powers"])):
            power_w = None
        old = self.forces.get(CAR)
        if old is not None and old.device != car["entity_id"]:
            await self._async_end_force(CAR, None)  # une seule voiture à la fois
        self.car_pilot = CarPilot()
        self.forces[CAR] = Force(CAR, target, start, power_w, car["entity_id"], solar=solar, help=battery_help)
        await self._async_force_changed()

    # ------------------------------------------------------------ suivi, à chaque minute
    async def _async_step_car(self, force: Force, now: datetime) -> tuple[str, str | None]:
        """(décision, raison de fin). Donne aussi ses ordres au suivi de charge."""
        car = self._find_car(force.device)
        ready = car is not None and car["online"]
        sun = not force.solar or self._sun_up() or self.car_on_battery
        first = force.started is None
        waiting = force.begin(now, ready, sun)
        if waiting is not None:
            return waiting
        if not ready:
            force.mute_since = force.mute_since or now
            if now - force.mute_since >= forcing.MUTE_MAX:
                return STOP, forcing.MUTE
            return self.force_state.get(CAR, PAUSE), None
        force.mute_since = None
        pilot = self.car_pilot
        if car["soc"] is not None and car["soc"] >= force.target:
            return STOP, forcing.DONE
        if not sun:
            return STOP, forcing.NO_SUN
        if now - force.started >= (forcing.SOLAR_RUN_MAX if force.solar else forcing.RUN_MAX[CAR]):
            return STOP, forcing.TOO_LONG
        steps = carcharge.usable(car["powers"], force.power_w, car["power_w"])
        room = self._car_room(force, car)
        if first and car["charging"]:
            # Déjà en charge : elle est reprise telle quelle, avec le niveau et la puissance voulus
            fit = [p for p in steps if room is None or p <= room]
            await self._async_car_start(force, car, now, max(fit, default=steps[0]))
        elif pilot.settled(now) and not car["stopping"]:
            ended = self._car_ended(force, car, now)
            if ended is not None:
                return STOP, ended
        if pilot.failed_since is not None and now - pilot.failed_since >= carcharge.NO_CHARGE:
            return STOP, forcing.NO_CHARGE
        action, watts = pilot.decide(now, room, steps, force.solar)
        if action == carcharge.START:
            await self._async_car_start(force, car, now, watts)
        elif action == carcharge.PAUSE_CAR:
            await self._async_car_stop(force, now)
        elif action == carcharge.SET:
            before = pilot.power_w
            pilot.power_w, pilot.changed = watts, now
            if not await self._async_ev(EV_POWER, {"entity_id": car["entity_id"], "power": watts}):
                pilot.power_w = before  # refusé : la voiture prend toujours autant, nouvel essai ensuite
            self._save()
        force.paused = not pilot.on
        return (RUN if pilot.on else PAUSE), None

    def _car_ended(self, force: Force, car: dict[str, Any], now: datetime) -> str | None:
        """La charge s'est finie sans SEE ?"""
        pilot = self.car_pilot
        if not pilot.on:
            # Pause : quelqu'un a relancé la charge ailleurs, SEE la lui laisse
            return forcing.CUT if pilot.changed is not None and car["plug"] == "on" and car["charging"] else None
        if car["plug"] == "off":
            near = car["soc"] is not None and car["soc"] >= force.target - forcing.LEVEL_TOLERANCE
            return forcing.DONE if near else forcing.CUT
        if not pilot.idle(now, car["charging"]):
            return None
        # La voiture s'est arrêtée d'elle-même : normal pour une charge complète
        return forcing.DONE if pilot.seen and force.target >= 100 else forcing.NO_CHARGE

    def _car_room(self, force: Force, car: dict[str, Any]) -> float | None:
        """Puissance que la voiture peut prendre (W)."""
        grid, drawn = self.board_power_w, car["now_w"] or 0.0
        battery = src.state_float(self.hass, self.battery_entities.get("battery_power"))
        if not force.solar:
            return carcharge.available_contract(grid, drawn, battery, (self.subscribed_kva or 0) * 1000 * PEAK_SHARE)
        routed = sum(
            r.get("routed_power") or 0.0 for r in self.router_status if r.get("state") in ROUTER_SUN and not r.get("on_slot")
        )
        room = carcharge.available_solar(grid, drawn, battery, routed, self.below_min or self.battery_asked)
        helping = self._battery_help_w(force)
        self.car_pilot.helped = helping > 0
        return room if room is None else room + helping

    def _battery_help_w(self, force: Force) -> float:
        """Puissance que les batteries peuvent donner à la voiture ; 0 : aucune."""
        b = self.battery_entities
        if not self.car_on_battery or src.state_str(self.hass, b.get("operating_mode")) != MODE_SMART:
            return 0.0
        limits = (src.state_float(self.hass, b.get("max_discharge_power")),
                  src.state_float(self.hass, self.ceiling_entities.get("discharge_power_limit")))
        return min((w for w in limits if w is not None), default=0.0)

    @property
    def car_on_battery(self) -> bool:
        """« Solaire et batteries » en cours : choix de l'utilisateur, il passe avant le plan.

        Seules limites : le niveau minimum, la réserve si elle est active, et une charge des
        batteries demandée en même temps."""
        force = self.forces.get(CAR)
        if force is None or not force.help or dt_util.now() < force.at:
            return False
        if self.battery_asked or self.below_min or self.fc_action == ACTION_NOW:
            return False
        soc = src.state_float(self.hass, self.battery_entities.get("electric_level"))
        floor = max(self.user_soc.get("min") or 0.0, self.reserve_soc if self.levels.reserve_on else 0.0)
        margin = carcharge.HELP_STOP if self.car_pilot.helped else carcharge.HELP_START
        return soc is not None and soc >= floor + margin

    @property
    def battery_asked(self) -> bool:
        """Batterie demandée aussi : elle garde le surplus qu'elle prend."""
        return BATTERY in self.forces and self.force_state.get(BATTERY) == RUN

    # ------------------------------------------------------------ ordres au suivi de charge
    async def _async_ev(self, service: str, data: dict[str, Any]) -> bool:
        try:
            await self.hass.services.async_call(EV_DOMAIN, service, data, blocking=True)
            return True
        except Exception as err:  # noqa: BLE001 - la prochaine minute réessaie ou abandonne
            _LOGGER.warning("Charge de la voiture : %s refusé (%s)", service, err)
            return False

    async def _async_car_start(self, force: Force, car: dict[str, Any], now: datetime, watts: float) -> None:
        pilot = self.car_pilot
        pilot.switch(now, True, watts)  # noté avant l'ordre : un autre passage ne relance pas
        data = {"entity_id": car["entity_id"], "target_soc": force.target}
        if car["powers"] and (force.power_w is not None or force.solar or watts < max(car["powers"])):
            data["power"] = watts
        await self._store.async_save(self._dump())
        if await self._async_ev(EV_START, data):
            pilot.failed_since = None
        else:
            pilot.refused(now)

    async def _async_car_stop(self, force: Force, now: datetime) -> None:
        """Arrêt en douceur ; jamais deux fois : un second ordre couperait la prise tout de suite."""
        car = self._find_car(force.device)
        self.car_pilot.switch(now, False)
        self._save()
        if car is not None and car["plug"] != "off" and not car["stopping"]:
            await self._async_ev(EV_STOP, {"entity_id": car["entity_id"]})

    async def _async_end_car(self, force: Force, reason: str | None) -> None:
        """Fin de la demande : la voiture est arrêtée, sauf si la charge appartient à quelqu'un d'autre."""
        full = reason == forcing.DONE and force.target >= 100  # prise laissée : équilibrage des cellules
        if self.car_pilot.on and reason != forcing.CUT and not full:
            await self._async_car_stop(force, dt_util.now())
        self.car_pilot = CarPilot()

    # ------------------------------------------------------------ batteries, plan et carte
    def car_solar_w(self) -> float:
        """Puissance que les batteries ne doivent pas couvrir : la voiture au surplus solaire."""
        force = self.forces.get(CAR)
        if force is None or not force.solar or not self.car_pilot.on or self.car_pilot.helped:
            return 0.0
        car = self._find_car(force.device)
        if car is None:
            return 0.0
        for load in self.cfg.get(CONF_LOADS) or []:
            if not load.get(LOAD_BATTERY, True) and load.get(LOAD_POWER_SENSOR) == car["power_entity"]:
                return 0.0  # déjà comptée parmi les appareils exclus
        drawn = car["now_w"] or 0.0
        return drawn if drawn > CAR_ON_W else self.car_pilot.power_w or 0.0

    def car_planned(self) -> tuple[str, datetime, float | None, float | None] | None:
        """Charge prévue par le bouton, pour le plan : (voiture, départ, kWh, W)."""
        force = self.forces.get(CAR)
        if force is None or force.started is not None or force.solar:
            return None
        car = self._find_car(force.device)
        if car is None:
            return None
        per, soc = car["kwh_per_point"], car["soc"]
        kwh = max(0.0, force.target - soc) * per if per and soc is not None else None
        known = [w for w in (force.power_w, car["power_w"]) if w]
        return force.device or "", force.at, kwh, min(known) if known else None

    @property
    def car_solar_device(self) -> str | None:
        """Voiture chargée au surplus : rien à réserver pour elle dans le plan."""
        force = self.forces.get(CAR)
        return force.device if force is not None and force.solar and force.started is not None else None

    def car_attributes(self) -> dict[str, Any]:
        hidden = ("power_entity", "stopping", "plug", "minutes_left", "now_w")
        cars = self.cars()
        force = self.forces.get(CAR)
        car = next((c for c in cars if force is not None and c["entity_id"] == force.device), None)
        extra: dict[str, Any] = {}
        if force is not None and self.car_pilot.on:
            extra["power_now"] = self.car_pilot.power_w
            extra["helped"] = self.car_pilot.helped
            if car is not None and car["minutes_left"] and not force.solar:
                end = dt_util.now() + timedelta(minutes=car["minutes_left"])
                # Au quart d'heure : la fenêtre ouverte n'est pas refaite à chaque minute
                extra["end"] = end.replace(minute=end.minute // 15 * 15, second=0, microsecond=0).isoformat()
        return {"cars": [{k: v for k, v in c.items() if k not in hidden} for c in cars], "forcing": extra}


async def async_stop_removed(hass: Any, data: dict | None) -> None:
    """SEE supprimé pendant une charge au surplus : elle continuerait au réseau, elle est arrêtée."""
    if not isinstance(data, dict) or not (data.get("car_pilot") or {}).get("on"):
        return
    for raw in data.get("forces") or []:
        force = Force.load(raw)
        if force is None or force.kind != CAR or not force.solar or not force.device:
            continue
        state = hass.states.get(force.device)
        if state is None or state.state != "on" or state.attributes.get("stopping"):
            continue
        try:
            await hass.services.async_call(EV_DOMAIN, EV_STOP, {"entity_id": force.device}, blocking=True)
        except Exception as err:  # noqa: BLE001 - la suppression va à son terme
            _LOGGER.warning("Charge de la voiture non arrêtée : %s", err)
