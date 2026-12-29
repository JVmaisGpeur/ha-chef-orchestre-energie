"""v1.6.0 : forçages demandés par l'utilisateur, prioritaires sur l'automatique (pur Python).

« Charger la batterie » (niveau, départ, puissance) et « Chauffer l'eau » (température,
départ, puissance). SEE tient l'heure de départ et l'arrêt : ils survivent à la fermeture
de la carte et à un redémarrage. La limite du contrat, les limites des batteries et le
thermostat du ballon restent au-dessus.

v1.7.0 : « surplus solaire seulement ». Rien n'est acheté au réseau pour la charge ou la
chauffe ; elle passe avant l'autre usage du surplus et s'arrête au coucher du soleil.

v1.8.0 : « Charger la voiture ». La puissance et les pauses sont décidées dans carcharge.py.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

BATTERY, WATER, CAR = "battery", "water", "car"
KINDS = (BATTERY, WATER, CAR)

LATE_MAX = timedelta(hours=2)  # départ manqué de plus de 2 h : abandonné
PAST_OK = timedelta(minutes=5)  # heure saisie à l'instant
AHEAD_MAX = timedelta(days=7)
SOLAR_LATE_MAX = timedelta(hours=24)  # v1.7.0 : demandé le soir, « surplus solaire » attend le lever du soleil
SOLAR_RUN_MAX = timedelta(hours=18)  # le coucher du soleil arrête avant
GIVE_BACK = timedelta(minutes=5)  # surplus laissé par le ballon : rendu aux batteries
SURPLUS_W = 200.0  # surplus que le ballon devrait prendre
RUN_MAX = {BATTERY: timedelta(hours=24), WATER: timedelta(hours=8), CAR: timedelta(hours=48)}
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
NO_SUN, NOT_TAKEN = "no_sun", "not_taken"  # v1.7.0 : soleil couché, surplus que le ballon ne prend plus
NO_CHARGE, CUT = "no_charge", "cut"  # v1.8.0 : la voiture ne prend rien ; prise coupée ou charge reprise ailleurs
QUIET = (DONE, NO_SUN, NOT_TAKEN, CUT)  # fins normales : montrées dans la carte, sans notification


@dataclass
class Force:
    kind: str
    target: float  # % ou °C
    at: datetime
    power_w: float | None = None  # None : pleine puissance
    device: str | None = None  # routeur pour l'eau, suivi de charge pour la voiture
    solar: bool = False  # v1.7.0 : avec le surplus solaire seulement
    help: bool = False  # v1.8.0 : voiture au surplus, les batteries peuvent aider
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
                solar=bool(data.get("solar")),
                help=bool(data.get("help")),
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
            "solar": self.solar,
            "help": self.help,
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
            "solar": self.solar,
            "help": self.help,
        }

    def gives_back(self, now: datetime) -> bool:
        """Le ballon laisse le surplus depuis 5 minutes : les batteries peuvent le reprendre."""
        return self.idle_since is not None and now - self.idle_since >= GIVE_BACK

    def begin(self, now: datetime, ready: bool, sun: bool) -> tuple[str, str | None] | None:
        """Attente du départ ; None : parti."""
        if self.started is not None:
            return None
        if now < self.at:
            return WAIT, None
        if now - self.at > (SOLAR_LATE_MAX if self.solar else LATE_MAX):
            return STOP, MISSED
        if not ready or (self.solar and not sun):
            return WAIT, None
        self.started = now
        return None

    def step(
        self,
        now: datetime,
        value: float | None,
        *,
        ready: bool = True,
        draw_w: float | None = None,
        over_limit: bool = False,
        sun: bool = True,
        refused: bool = False,
    ) -> tuple[str, str | None]:
        """(décision, raison de fin).

        value : niveau ou température lus ; ready : l'appareil peut être commandé ;
        draw_w : puissance prise par le ballon ou la batterie ; over_limit : la maison dépasse la limite ;
        sun : le soleil est levé ; refused : le ballon ne prend pas le surplus disponible."""
        waiting = self.begin(now, ready and value is not None, sun)
        if waiting is not None:
            return waiting
        if value is None:
            self.mute_since = self.mute_since or now
            if now - self.mute_since >= MUTE_MAX:
                return STOP, MUTE
            return (RUN if self.kind == BATTERY else PAUSE), None
        self.mute_since = None
        if value >= self.target - (LEVEL_TOLERANCE if self.kind == BATTERY else 0.0):
            return STOP, DONE
        if self.solar:
            # Peu de soleil n'est pas une panne : ni limite du contrat ni thermostat déduit de la puissance
            self.paused = False
            if not sun:
                return STOP, NO_SUN
            if now - self.started >= SOLAR_RUN_MAX:
                return STOP, TOO_LONG
            self.idle_since = (self.idle_since or now) if refused else None
            if self.idle_since is not None and now - self.idle_since >= IDLE_MAX:
                return STOP, NOT_TAKEN
            return RUN, None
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
