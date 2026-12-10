"""v1.4.11 : charges de voiture connues du suivi de charge (programmées ou en cours).

Module de calcul pur (sans Home Assistant), testé à part. Le suivi de charge publie, pour
chaque voiture, l'heure de début d'une charge programmée et ses estimations (énergie,
durée, puissance, heure de fin) ; pour une charge en cours, l'énergie et la durée restantes.
Le Chef en fait une puissance par pas de temps, puis l'ajoute au plan :

- en heures creuses, comme un gros consommateur (`loads_w`) : elle compte dans le
  soutirage (la charge des batteries ne dépasse pas la puissance visée) et la nuit sur
  batterie ne vide pas les batteries dans la voiture au prix creux ;
- en heures pleines, dans la consommation prévue, pour la part que les batteries peuvent
  fournir : l'énergie est réservée à cette heure-là. Le reste vient du réseau et ne compte
  que dans le soutirage.

Sans suivi de charge, la liste est vide et rien ne change.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

DEFAULT_POWER_W = 2300.0  # prise classique 10 A, si la puissance n'est pas encore apprise
DEFAULT_HOURS = 4.0  # durée supposée si ni l'énergie ni l'heure de fin ne sont connues
MAX_HOURS = 24.0

SCHEDULED, CHARGING = "scheduled", "charging"


@dataclass
class EvCharge:
    """Une charge de voiture connue, en heures absolues."""

    source: str  # entité lue
    kind: str  # SCHEDULED ou CHARGING
    start: datetime
    end: datetime
    power_w: float
    energy_kwh: float | None  # None : inconnue (fenêtre supposée)
    estimated: bool  # vrai si la fin est une hypothèse (énergie inconnue, pas d'heure de fin)


def _num(value) -> float | None:
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    return v if v == v else None  # NaN


def window(
    source: str, kind: str, start: datetime, end: datetime | None,
    energy_kwh: float | None, power_w: float | None, minutes: float | None = None,
) -> EvCharge | None:
    """Fenêtre de charge : de `start` jusqu'à la fin estimée, jamais après l'heure de fin."""
    energy = energy_kwh if energy_kwh is not None and energy_kwh >= 0 else None
    if power_w and power_w > 0:
        power = power_w
    elif energy and minutes and minutes > 0:
        power = energy * 1000 / (minutes / 60)
    else:
        power = DEFAULT_POWER_W
    estimated = False
    if minutes is not None and minutes > 0:
        finish = start + timedelta(minutes=minutes)
    elif energy is not None:
        finish = start + timedelta(hours=energy * 1000 / power)
    elif end is not None:
        finish = end
    else:
        finish = start + timedelta(hours=DEFAULT_HOURS)
        estimated = True
    if end is not None:
        finish = min(finish, end)
    finish = min(finish, start + timedelta(hours=MAX_HOURS))
    if finish <= start or energy == 0:
        return None
    return EvCharge(source, kind, start, finish, round(power, 1), energy, estimated)


def from_scheduled(source: str, state: str | None, attrs: dict, parse) -> EvCharge | None:
    """Capteur `depart_programme` du suivi de charge (≥ 1.5.0). `parse` lit une date ISO."""
    start = parse(state) if state not in (None, "", "unknown", "unavailable") else None
    if start is None:
        return None
    end = parse(attrs.get("end_time")) if attrs.get("end_time") else None
    return window(
        source, SCHEDULED, start, end,
        _num(attrs.get("energy_kwh")), _num(attrs.get("power_w")), _num(attrs.get("duration_min")),
    )


def from_charging(
    source: str, now: datetime, energy_kwh, minutes, stop_at: datetime | None, power_w,
) -> EvCharge | None:
    """Charge en cours : énergie et durée restantes (`energie_restante`, `duree_restante`),
    arrêt programmé (`arret_programme`), puissance de la prise."""
    return window(source, CHARGING, now, stop_at, _num(energy_kwh), _num(power_w), _num(minutes))


def watts_by_step(charges: list[EvCharge], starts: list[datetime], step_h: float) -> list[float]:
    """Puissance moyenne des charges sur chaque pas (W), au prorata du temps couvert."""
    out = []
    step = timedelta(hours=step_h)
    for t in starts:
        w = 0.0
        for c in charges:
            overlap = (min(t + step, c.end) - max(t, c.start)).total_seconds()
            if overlap > 0:
                w += c.power_w * overlap / step.total_seconds()
        out.append(w)
    return out


@dataclass
class EvApplied:
    battery_kwh: float  # ajoutée à la consommation prévue (heures pleines, fournie par les batteries)
    grid_kwh: float  # comptée dans le soutirage seulement
    loads_w: list[float]  # puissance ajoutée à loads_w, pas par pas


def apply(steps: list, watts: list[float], margin: float, max_discharge_w: float, step_h: float) -> EvApplied:
    """Ajoute les charges au plan (modifie `steps`, sauf `loads_w`, rendu à part).

    La marge de prudence multiplie ensuite le besoin des heures pleines : l'énergie de la
    voiture est connue, elle est donc divisée d'avance par (1 + marge), comme pour « Je cuisine »."""
    battery = grid = 0.0
    loads = [0.0] * len(steps)
    for k, (st, w) in enumerate(zip(steps, watts)):
        if w <= 0:
            continue
        kwh = w / 1000 * step_h
        if st.off_peak:
            loads[k] = w
            grid += kwh
            continue
        net = max(0.0, st.consumption_kwh - st.solar_kwh)
        # Le soleil du pas couvre d'abord la voiture
        sun = max(0.0, st.solar_kwh - st.consumption_kwh)
        need = max(0.0, kwh - sun)
        room = max(0.0, max_discharge_w / 1000 * step_h / (1 + margin) - net)
        part = min(need / (1 + margin), room)
        st.consumption_kwh += part + min(kwh, sun)
        battery += part * (1 + margin)
        rest = max(0.0, need - part * (1 + margin))
        loads[k] = rest / step_h * 1000
        grid += rest
    return EvApplied(round(battery, 3), round(grid, 3), loads)
