"""v1.6.0 : forçages demandés par l'utilisateur, prioritaires sur l'automatique (pur Python).

« Charger la batterie » (niveau, départ, puissance) et « Chauffer l'eau » (température,
départ, puissance). SEE tient l'heure de départ et l'arrêt : ils survivent à la fermeture
de la carte et à un redémarrage. La limite du contrat, les limites des batteries et le
thermostat du ballon restent au-dessus.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

BATTERY, WATER = "battery", "water"
KINDS = (BATTERY, WATER)

LATE_MAX = timedelta(hours=2)  # départ manqué de plus de 2 h : abandonné
PAST_OK = timedelta(minutes=5)  # heure saisie à l'instant
AHEAD_MAX = timedelta(days=7)
RUN_MAX = {BATTERY: timedelta(hours=24), WATER: timedelta(hours=8)}
MUTE_MAX = timedelta(minutes=10)  # sonde ou batterie muette : on ne force pas à l'aveugle
IDLE_MAX = timedelta(minutes=20)  # ballon qui ne prend plus rien : son thermostat a coupé
IDLE_W = 100.0
WATER_MIN_C, WATER_MAX_C = 30.0, 65.0
RESUME_MARGIN_W = 200.0
LEVEL_TOLERANCE = 0.5  # point de niveau
LEVEL_NEAR = 2.0  # une batterie du groupe peut finir un peu avant les autres

# Décisions
WAIT, RUN, PAUSE, STOP = "wait", "run", "pause", "stop"
# Raisons de fin
DONE, MISSED, MUTE, THERMOSTAT, TOO_LONG = "done", "missed", "mute", "thermostat", "too_long"


@dataclass
class Force:
    kind: str
    target: float  # % ou °C
    at: datetime
    power_w: float | None = None  # None : pleine puissance
    device: str | None = None  # routeur, pour l'eau
    started: datetime | None = None
    mute_since: datetime | None = None
    idle_since: datetime | None = None
    paused: bool = False

    @classmethod
    def load(cls, data: dict | None) -> Force | None:
        if not isinstance(data, dict) or data.get("kind") not in KINDS:
            return None
        try:
            started = data.get("started")
            return cls(
                kind=data["kind"],
                target=float(data["target"]),
                at=datetime.fromisoformat(data["at"]),
                power_w=float(data["power_w"]) if data.get("power_w") else None,
                device=data.get("device"),
                started=datetime.fromisoformat(started) if started else None,
            )
        except (KeyError, TypeError, ValueError):
            return None

    def dump(self) -> dict:
        return {
            "kind": self.kind,
            "target": self.target,
            "at": self.at.isoformat(),
            "power_w": self.power_w,
            "device": self.device,
            "started": self.started.isoformat() if self.started else None,
        }

    def public(self) -> dict:
        """Ce que la carte montre."""
        return {
            "target": self.target,
            "at": self.at.isoformat(),
            "power_w": self.power_w,
            "device_id": self.device,
            "running": self.started is not None,
            "paused": self.paused,
        }

    def step(
        self,
        now: datetime,
        value: float | None,
        *,
        ready: bool = True,
        draw_w: float | None = None,
        over_limit: bool = False,
    ) -> tuple[str, str | None]:
        """(décision, raison de fin).

        value : niveau ou température lus ; ready : l'appareil peut être commandé ;
        draw_w : puissance prise par le ballon ou la batterie ; over_limit : la maison dépasse la limite."""
        if self.started is None:
            if now < self.at:
                return WAIT, None
            if now - self.at > LATE_MAX:
                return STOP, MISSED
            if not ready or value is None:
                return WAIT, None
            self.started = now
        if value is None:
            self.mute_since = self.mute_since or now
            if now - self.mute_since >= MUTE_MAX:
                return STOP, MUTE
            return (RUN if self.kind == BATTERY else PAUSE), None
        self.mute_since = None
        if value >= self.target - (LEVEL_TOLERANCE if self.kind == BATTERY else 0.0):
            return STOP, DONE
        if now - self.started >= RUN_MAX[self.kind]:
            return STOP, TOO_LONG
        self.paused = over_limit
        if over_limit:
            self.idle_since = None
            return PAUSE, None
        near = self.kind == WATER or value >= self.target - LEVEL_NEAR
        if near and draw_w is not None and draw_w < IDLE_W:
            self.idle_since = self.idle_since or now
            if now - self.idle_since >= IDLE_MAX:
                return STOP, THERMOSTAT if self.kind == WATER else DONE
        else:
            self.idle_since = None
        return RUN, None


def check_start(at: datetime | None, now: datetime) -> datetime:
    """Départ demandé, ou ValueError s'il est passé ou à plus de 7 jours."""
    if at is None:
        return now
    if at < now - PAST_OK or at > now + AHEAD_MAX:
        raise ValueError(at)
    return max(at, now)


def over_limit(grid_w: float | None, limit_w: float | None, heater_w: float, paused: bool) -> bool:
    """La chauffe doit-elle attendre pour ne pas dépasser la limite du contrat ?"""
    if grid_w is None or not limit_w:
        return False
    if paused:  # reprise seulement s'il y a la place pour le ballon
        return grid_w + heater_w > limit_w - RESUME_MARGIN_W
    return grid_w > limit_w


def opening_for(power_w: float | None, heater_w: float | None, lowest: float = 5.0) -> int | None:
    """« Ouverture si forcée » (%) pour la puissance voulue ; None : pleine puissance."""
    if power_w is None or not heater_w or power_w >= heater_w:
        return None
    return int(round(max(lowest, min(100.0, power_w / heater_w * 100))))
