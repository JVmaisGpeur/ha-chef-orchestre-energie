"""v1.6.0 : réserve, niveau maximum et puissances voulus (pur Python).

Ces réglages ne touchent jamais au SOC min ni au SOC max écrits dans les batteries :
SEE agit par le mode, par les plafonds de puissance et par le plan de la nuit.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time, timedelta

LEVEL_FULL = 100.0
EVENING_FROM, EVENING_TO = 18, 6  # début des heures creuses « du soir » cherché entre 18 h et 6 h
DEFAULT_RESET = time(23, 0)
RESET_ADVANCE = timedelta(minutes=5)
LEVEL_RELEASE = 2.0  # points sous le niveau maximum avant de recharger (pas de va-et-vient)
PEAK_SHARE = 0.95  # du contrat : le compteur compte des VA, la mesure est en W
PEAK_STEP_W = 100

# Réglages de puissance (clé → plafond de Zendure qui donne le maximum possible)
POWER_KEYS = ("charge_power_min", "charge_power_max", "discharge_power_min", "discharge_power_max")


@dataclass
class Levels:
    """Réglages du bloc Stockage. Puissances None : aucune limite."""

    reserve_on: bool = False
    level_max: float = LEVEL_FULL
    level_max_until: datetime | None = None
    charge_power_min: float | None = None
    charge_power_max: float | None = None
    discharge_power_min: float | None = None
    discharge_power_max: float | None = None

    @classmethod
    def load(cls, data: dict | None) -> Levels:
        data = data if isinstance(data, dict) else {}
        out = cls(reserve_on=bool(data.get("reserve_on", False)))
        for key in POWER_KEYS:
            value = data.get(key)
            if isinstance(value, (int, float)) and value > 0:
                setattr(out, key, float(value))
        try:
            until = datetime.fromisoformat(data.get("level_max_until") or "")
        except (TypeError, ValueError):
            until = None
        level = data.get("level_max")
        if until is not None and isinstance(level, (int, float)) and 0 < level < LEVEL_FULL:
            out.level_max, out.level_max_until = float(level), until
        return out

    def dump(self) -> dict:
        return {
            "reserve_on": self.reserve_on,
            "level_max": self.level_max,
            "level_max_until": self.level_max_until.isoformat() if self.level_max_until else None,
            **{k: getattr(self, k) for k in POWER_KEYS},
        }

    def expire(self, now: datetime) -> bool:
        """Remet le niveau maximum à 100 % à l'heure prévue. True s'il vient de changer."""
        if self.level_max >= LEVEL_FULL or (self.level_max_until is not None and now < self.level_max_until):
            return False
        self.level_max, self.level_max_until = LEVEL_FULL, None
        return True


def evening_reset(now: datetime, off_peak_starts: list[datetime]) -> datetime:
    """Prochain retour du niveau maximum à 100 % : 5 minutes avant les heures creuses du soir.

    `now` et `off_peak_starts` en heure locale. Des heures creuses de l'après-midi ne
    comptent pas (le soleil brille encore). Sans début le soir (offre Base, week-end entier
    en heures creuses) : 23 h."""
    for offset in (-1, 0, 1):
        day = now.date() + timedelta(days=offset)
        lo = datetime.combine(day, time(EVENING_FROM), tzinfo=now.tzinfo)
        hi = datetime.combine(day + timedelta(days=1), time(EVENING_TO), tzinfo=now.tzinfo)
        starts = [t for t in off_peak_starts if lo <= t < hi]
        at = (min(starts) if starts else datetime.combine(day, DEFAULT_RESET, tzinfo=now.tzinfo)) - RESET_ADVANCE
        if at > now:
            return at
    return now + timedelta(days=1)  # jamais atteint


def level_reached(soc: float | None, level_max: float, holding: bool) -> bool:
    """La charge doit-elle être arrêtée ? `holding` : elle l'était déjà."""
    if soc is None or level_max >= LEVEL_FULL:
        return False
    return soc >= level_max - (LEVEL_RELEASE if holding else 0.0)


def contract_peak_w(kva: float | None, three_phase: bool, measured_on: str | None, top: float) -> float | None:
    """Puissance maximale au compteur à donner à Zendure pour ne pas dépasser le contrat.

    None : contrat inconnu, trop grand pour l'entité, ou triphasé suivi au total (la limite
    d'une phase ne peut pas être surveillée)."""
    if not kva or (three_phase and measured_on != "phase"):
        return None
    watts = kva * 1000 / (3 if three_phase else 1) * PEAK_SHARE
    value = float(int(watts // PEAK_STEP_W) * PEAK_STEP_W)
    return value if 0 < value <= top else None


def ordered(low: float | None, high: float | None) -> bool:
    """Un minimum doit rester plus petit que le maximum."""
    return low is None or high is None or low < high
