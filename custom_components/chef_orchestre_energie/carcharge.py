"""v1.8.0 : « Charger la voiture », choix de la puissance et des pauses (pur Python).

La puissance disponible est comparée aux puissances que la voiture sait prendre :
- au surplus solaire : le soleil moins le reste de la maison ;
- sinon : la place qui reste sous la limite du contrat.
On baisse tout de suite, on monte rarement, et une pause dure assez longtemps pour ne pas
allumer et éteindre le chargeur à chaque nuage. L'arrêt en douceur reste au suivi de charge.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

KEEP, START, SET, PAUSE_CAR = "keep", "start", "set", "pause"

START_HOLD = timedelta(minutes=3)  # surplus suffisant pendant ce délai avant de partir
UP_HOLD = timedelta(minutes=5)  # entre un changement et une hausse
LOW_HOLD = timedelta(minutes=3)  # surplus insuffisant : pause
LIMIT_HOLD = timedelta(minutes=1)  # limite du contrat : la pause n'attend pas
OFF_MIN = timedelta(minutes=10)  # durée minimale d'une pause
SETTLE = timedelta(minutes=2)  # le temps que la prise et la voiture suivent
NO_CHARGE = timedelta(minutes=6)  # prise allumée, rien n'est pris : câble débranché ?
MARGIN_W = 100.0  # pour partir ou monter
TOLERANCE_W = 50.0  # pour rester
RESUME_W = 200.0  # place en plus pour reprendre sous la limite du contrat
DEFAULT_W = 2300.0
# « Solaire et batteries » : les batteries aident tant que le soleil restant les remplira ce soir
REFILL_START = 1.0  # kWh de soleil en trop, prévus après le plein des batteries
REFILL_STOP = 0.3
REFILL_SHARE = 0.8  # la prévision est comptée à 80 %
HELP_SOC = 10.0  # points gardés au-dessus du niveau minimum


def available_solar(
    grid_w: float | None, car_w: float, battery_w: float | None, routed_w: float, battery_first: bool
) -> float | None:
    """Soleil moins le reste de la maison (W) ; None sans mesure du réseau.

    battery_w : + en charge, − en décharge. Une décharge n'est pas du soleil : elle est retirée.
    battery_first : la charge des batteries garde sa part."""
    if grid_w is None:
        return None
    battery = battery_w or 0.0
    if battery_first:
        battery = min(0.0, battery)
    return car_w + battery + routed_w - grid_w


def available_contract(grid_w: float | None, car_w: float, battery_w: float | None, limit_w: float | None) -> float | None:
    """Place sous la limite du contrat (W) ; None : limite ou mesure inconnue, rien à surveiller.

    Une batterie en charge cède d'elle-même sa place."""
    if grid_w is None or not limit_w:
        return None
    return limit_w - (grid_w - car_w - max(0.0, battery_w or 0.0))


def refill_spare(steps, now: datetime, capacity_kwh: float, soc: float, eta: float) -> float | None:
    """Soleil prévu en trop d'ici ce soir, une fois les batteries pleines (kWh) ; None sans plan.

    steps : pas du plan (start, consumption_kwh, solar_kwh), sans la voiture."""
    if not steps or capacity_kwh <= 0:
        return None
    length = steps[1].start - steps[0].start if len(steps) > 1 else timedelta(minutes=15)
    net = 0.0
    for step in steps:
        end = step.start + length
        if end <= now or step.start.astimezone(now.tzinfo).date() != now.date():
            continue
        share = min(1.0, (end - now) / length)
        left = step.solar_kwh * REFILL_SHARE - step.consumption_kwh
        net += share * max(0.0, left) * eta
    return round(net - (100.0 - soc) / 100 * capacity_kwh, 3)


def usable(powers: list[float], wish_w: float | None, rated_w: float | None) -> list[float]:
    """Puissances permises, de la plus basse à la plus haute, sans dépasser celle voulue."""
    steps = sorted(float(p) for p in powers if p and p > 0) or [rated_w or DEFAULT_W]
    if wish_w is None:
        return steps
    return [p for p in steps if p <= wish_w * 1.02] or steps[:1]


@dataclass
class CarPilot:
    """Ce que SEE a demandé à la voiture."""

    on: bool = False
    power_w: float | None = None
    changed: datetime | None = None
    seen: bool = False  # la voiture a chargé depuis le dernier départ
    good_since: datetime | None = None
    low_since: datetime | None = None
    idle_since: datetime | None = None
    failed_since: datetime | None = None  # ordre de départ refusé par le suivi
    helped: bool = False  # les batteries aident en ce moment

    @classmethod
    def load(cls, data: dict | None) -> CarPilot:
        if not isinstance(data, dict):
            return cls()
        try:
            changed = data.get("changed")
            return cls(
                on=bool(data.get("on")),
                power_w=float(data["power_w"]) if data.get("power_w") else None,
                changed=datetime.fromisoformat(changed) if changed else None,
                seen=bool(data.get("seen")),
            )
        except (TypeError, ValueError):
            return cls()

    def dump(self) -> dict:
        return {
            "on": self.on, "power_w": self.power_w, "seen": self.seen,
            "changed": self.changed.isoformat() if self.changed else None,
        }

    def settled(self, now: datetime) -> bool:
        return self.changed is None or now - self.changed >= SETTLE

    def switch(self, now: datetime, on: bool, power_w: float | None = None) -> None:
        if on != self.on:
            self.seen = False
        self.on, self.power_w, self.changed = on, power_w if on else None, now
        self.good_since = self.low_since = self.idle_since = None

    def refused(self, now: datetime) -> None:
        """Le suivi n'a pas lancé la charge : nouvel essai à la minute suivante."""
        failed = self.failed_since or now
        self.switch(now, False)
        self.changed, self.failed_since = None, failed

    def idle(self, now: datetime, charging: bool) -> bool:
        """Prise allumée et rien n'est pris depuis trop longtemps."""
        if charging:
            self.seen, self.idle_since = True, None
            return False
        self.idle_since = self.idle_since or now
        return now - self.idle_since >= NO_CHARGE

    def decide(self, now: datetime, avail_w: float | None, steps: list[float], solar: bool) -> tuple[str, float | None]:
        """(action, puissance à la prise)."""
        if avail_w is None and not solar:
            avail_w = float("inf")
        room = avail_w if avail_w is not None else 0.0
        return self._running(now, room, steps, solar) if self.on else self._waiting(now, room, steps, solar)

    def _waiting(self, now: datetime, room: float, steps: list[float], solar: bool) -> tuple[str, float | None]:
        margin = MARGIN_W if solar else (RESUME_W if self.changed else 0.0)
        fit = max((p for p in steps if p <= room - margin), default=None)
        if fit is None:
            self.good_since = None
            return KEEP, None
        self.good_since = self.good_since or now
        if self.changed is not None and now - self.changed < OFF_MIN:
            return KEEP, None
        if solar and now - self.good_since < START_HOLD:
            return KEEP, None
        return START, fit

    def _running(self, now: datetime, room: float, steps: list[float], solar: bool) -> tuple[str, float | None]:
        if self.changed is not None and now - self.changed < (SETTLE if solar else LIMIT_HOLD):
            return KEEP, None  # les mesures ne suivent pas encore
        # Palier en cours : le plus proche, les puissances apprises bougent un peu
        current = min(steps, key=lambda p: abs(p - (self.power_w or steps[-1])))
        if room < steps[0] - TOLERANCE_W:
            self.low_since = self.low_since or now
            if now - self.low_since >= (LOW_HOLD if solar else LIMIT_HOLD):
                return PAUSE_CAR, None
            return (SET, steps[0]) if current > steps[0] else (KEEP, None)
        self.low_since = None
        if room < current - TOLERANCE_W:
            return SET, max(p for p in steps if p <= room + TOLERANCE_W)
        higher = max((p for p in steps if p <= room - MARGIN_W), default=current)
        if higher > current and (self.changed is None or now - self.changed >= UP_HOLD):
            return SET, higher
        return KEEP, None
