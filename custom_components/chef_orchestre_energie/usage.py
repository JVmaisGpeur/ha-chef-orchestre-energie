"""v1.4.5 (U2, U4) : « Je cuisine » – un usage annoncé pour ce soir ou demain soir.

Module de calcul pur (sans Home Assistant), testé à part. L'annonce ajoute une quantité à
la consommation prévue du soir ; le planificateur décide ensuite comme d'habitude, donc
jamais de charge au prix fort.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

EVENING_START = 18
EVENING_HOURS = range(EVENING_START, 23)  # heures apprises
LOADED_KWH = 1.0  # une heure à 1 kWh ou plus : soir chargé
LEARN_MIN = 5  # soirs chargés, et autres soirs, nécessaires pour apprendre
LEARN_DAYS = 28
DEFAULT_KWH = 1.5
MIN_KWH, MAX_KWH = 0.1, 20.0
HISTORY_DAYS = 60

PLANNED, TOO_LATE, OFF_PEAK, DONE = "planned", "too_late", "off_peak", "done"
SOURCE_PROFILE, SOURCE_ANNOUNCED = "profile", "announced"


@dataclass
class Learned:
    kwh: float = DEFAULT_KWH
    weights: dict[int, float] = field(default_factory=lambda: {h: 1.0 for h in EVENING_HOURS})
    evenings: int = 0
    loaded: int = 0

    @property
    def known(self) -> bool:
        return self.loaded >= LEARN_MIN and self.evenings - self.loaded >= LEARN_MIN


def learn(evenings: list[list[float]]) -> Learned:
    """Quantité et heures de la cuisson : soirs chargés comparés aux autres.

    `evenings` : pour chaque soir complet, la consommation de chaque heure d'EVENING_HOURS.
    """
    loaded = [e for e in evenings if max(e) >= LOADED_KWH]
    calm = [e for e in evenings if max(e) < LOADED_KWH]
    out = Learned(evenings=len(evenings), loaded=len(loaded))
    if not out.known:
        return out
    diff = [
        sum(e[i] for e in loaded) / len(loaded) - sum(e[i] for e in calm) / len(calm)
        for i in range(len(EVENING_HOURS))
    ]
    out.kwh = round(min(MAX_KWH, max(MIN_KWH, sum(diff))), 2)
    if any(d > 0 for d in diff):
        out.weights = {h: round(max(0.0, d), 4) for h, d in zip(EVENING_HOURS, diff)}
    return out


@dataclass
class Announcement:
    kwh: float | None = None  # None : quantité apprise
    power_w: float | None = None  # puissance de l'usage, si elle est connue


class Usages:
    def __init__(self, data: dict | None = None) -> None:
        data = data or {}
        self.plans: dict[str, Announcement] = {
            d: Announcement(a.get("kwh"), a.get("power_w")) for d, a in (data.get("plans") or {}).items()
        }
        self.history: list[str] = list(data.get("history") or [])
        self.learned = Learned()

    def dump(self) -> dict:
        return {
            "plans": {d: {"kwh": a.kwh, "power_w": a.power_w} for d, a in self.plans.items()},
            "history": self.history,
        }

    def announce(self, day: date, kwh: float | None = None, power_w: float | None = None) -> None:
        key = day.isoformat()
        self.plans[key] = Announcement(kwh, power_w)
        if key not in self.history:
            self.history = sorted([*self.history, key])[-HISTORY_DAYS:]

    def cancel(self, day: date) -> None:
        key = day.isoformat()
        self.plans.pop(key, None)
        self.history = [d for d in self.history if d != key]

    def prune(self, today: date) -> None:
        """Expiration : une annonce ne vaut que pour son soir."""
        self.plans = {d: a for d, a in self.plans.items() if d >= today.isoformat()}

    def was_announced(self, day: date) -> bool:
        return day.isoformat() in self.history


@dataclass
class Evening:
    state: str
    asked_kwh: float  # quantité annoncée, en entier
    extra_kwh: float  # ajoutée à la consommation prévue (marge du soir déduite)
    capped: bool  # une part dépasse la puissance des batteries


def apply(
    steps: list, local: list[datetime], day: date, ann: Announcement, learned: Learned,
    margin: float, max_discharge_w: float, step_h: float,
) -> Evening:
    """Ajoute l'usage annoncé aux pas du soir de `day` (modifie `steps`).

    - La marge de prudence (fraction) multiplie ensuite tout le besoin : pour que le soir
      compte le plus grand des deux (annonce ou marge) et jamais la somme, la part que la
      marge ajoute déjà est déduite.
    - Ce que les batteries ne peuvent pas fournir n'est pas ajouté : le stocker ne servirait
      à rien, le réseau complétera.
    """
    asked = ann.kwh if ann.kwh is not None else learned.kwh
    evening = [k for k, t in enumerate(local) if t.date() == day and t.hour >= EVENING_START]
    idx = [k for k in evening if not steps[k].off_peak]
    if not idx:
        return Evening(OFF_PEAK if evening else DONE, round(asked, 2), 0.0, False)
    late = not any(steps[k].off_peak for k in range(idx[0]))
    total = sum(learned.weights.values()) or 1.0
    per_hour = {h: w / total for h, w in learned.weights.items()}
    # Soir déjà commencé : seule la part des heures restantes est ajoutée
    share = [per_hour.get(local[k].hour, 0.0) * step_h for k in idx]
    covered = 1.0
    if ann.power_w and ann.power_w > max_discharge_w > 0:
        covered = max_discharge_w / ann.power_w
    capped = covered < 1.0
    nets = [max(0.0, steps[k].consumption_kwh - steps[k].solar_kwh) for k in idx]
    wanted = [asked * covered * s for s in share]
    # Part déjà apportée par la marge sur ces heures
    already = margin * sum(nets)
    ratio = max(0.0, sum(wanted) - already) / (1 + margin) / sum(wanted) if sum(wanted) > 0 else 0.0
    added = 0.0
    for k, net, w in zip(idx, nets, wanted):
        room = max(0.0, max_discharge_w / 1000 * step_h / (1 + margin) - net)
        extra = min(w * ratio, room)
        capped = capped or w * ratio - room > 0.01
        steps[k].consumption_kwh += extra
        added += extra
    return Evening(TOO_LATE if late else PLANNED, round(asked, 2), round(added, 3), capped)


def target_day(now: datetime, when: str) -> date:
    return now.date() + timedelta(days=1 if when == "tomorrow" else 0)
