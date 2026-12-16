"""v1.4.2 : journal des prévisions, indice de confiance, marge automatique, ombres apprises.

Module de calcul pur (sans Home Assistant), testé à part.

- Q1 : chaque soir, le Chef garde ce qu'il prévoit pour la journée suivante ; la nuit
  suivante, il le compare au réel.
- Q2 : indice de confiance d'après les erreurs réellement constatées.
- Q3 : marge de prudence (kWh) = erreur que N jours sur 100 n'ont pas dépassée, N calculé
  chaque soir d'après le coût d'un manque et le coût d'un surplus.
- Q4 : niveau du solaire (réel ÷ prévu) et masque d'ombre heure par heure.
- D3 (v1.4.8) : prévision solaire mélangée à la moyenne réelle des derniers jours, avec un
  poids mesuré sur le journal ; lecture du soir lissée (médiane des 3 dernières lectures).
- D6 (v1.4.8) : le journal est migré version par version ; ce qui se relit dans les
  statistiques (réel heure par heure) est reconstruit au lieu d'être perdu.
- N2 (v1.4.9) : sauts de compteur écartés, neige sans effet sur les panneaux, journées
  « Je cuisine » gardées, prévisions effacées rejouées, raisons des journées écartées.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from statistics import median

JOURNAL_DAYS = 400
JOURNAL_VERSION = 4  # v1.4.10 : heure manquante complétée (v1.4.9 : sauts écartés)
REBUILD_RECENT_DAYS = 35  # v1.4.10 : journées encore dans les statistiques lues chaque nuit
MAX_HOUR_KWH = 36.0  # N2a : au-delà, une heure est un saut de compteur (même règle que le profil)
SNOW_CLEAR_SHARE = 0.8  # N2c : neige sans effet si les panneaux ont produit 80 % de la prévision brute
COMPARABLE_DAYS = 30
LEARNING_DAYS = 14  # en deçà : note « apprentissage », marge fixe

# Q2 : seuils de la note (validés le 29/11/2026)
RELIABLE_SHARE, RELIABLE_KWH = 0.15, 0.5
UNCERTAIN_SHARE, UNCERTAIN_KWH = 0.35, 1.5
NOTE_LEARNING, NOTE_RELIABLE, NOTE_MEDIUM, NOTE_UNCERTAIN = "learning", "reliable", "medium", "uncertain"
NOTES = [NOTE_LEARNING, NOTE_RELIABLE, NOTE_MEDIUM, NOTE_UNCERTAIN]

# Q3 : part des jours couverts
COVERAGE_MIN, COVERAGE_MAX = 0.30, 0.95
PROFILE_SHIFT = {"cautious": 0.10, "balanced": 0.0, "economical": -0.10}
MARGIN_CAP = 2.0  # marge au plus 200 % du besoin
REASON_STOCK, REASON_SOLAR = "stock", "solar"

# Q4 : niveau et ombres
LEVEL_MIN, LEVEL_MAX = 0.3, 2.0
LEVEL_NOTICE_HIGH, LEVEL_NOTICE_LOW = 1.3, 0.7
LEVEL_NOTICE_DAYS = 30
LEVEL_ALERT_DAYS = 7
LEVEL_NOTICE_CHANGE = 0.30
SHADE_MIN, SHADE_MAX = 0.1, 1.5
SHADE_SUNNY = 0.6  # jour retenu : production ≥ 60 % de la prévision corrigée
SHADE_MIN_DAYS = 10
SHADE_MIN_HOUR_SHARE = 0.05  # heures où l'on attend moins de 5 % de la puissance crête : ignorées
SHADE_SHOW = 0.20  # ligne « Ombres apprises » quand une heure perd plus de 20 %

# D3 (v1.4.8) : mélange avec la moyenne récente
BLEND_MEAN_DAYS = 7  # moyenne réelle des 7 derniers jours comparables
BLEND_MEAN_MIN = 3  # au moins 3 jours pour faire une moyenne
BLEND_ERROR_DAYS = 14  # poids mesuré sur les 14 derniers jours
BLEND_LEARN_DAYS = 7  # en deçà : apprentissage, poids fixe
BLEND_W_MIN, BLEND_W_LEARNING = 0.3, 0.5
BLEND_W_STEP = 0.05
SMOOTH_READS = 3  # médiane des 3 dernières lectures de la prévision


def season(d: date) -> str:
    return "winter" if d.month in (11, 12, 1, 2, 3) else "summer"


def quantile(values: list[float], q: float) -> float:
    v = sorted(values)
    if not v:
        return 0.0
    i = (len(v) - 1) * q
    lo, hi = int(i), min(int(i) + 1, len(v) - 1)
    return v[lo] + (v[hi] - v[lo]) * (i - lo)


# ------------------------------------------------------------------ Q1 : journal
@dataclass
class DayRecord:
    """Une journée : le prévu (le soir d'avant) et le réel (la nuit d'après)."""

    day: str  # AAAA-MM-JJ
    day_type: str = ""
    consumption_prev: float | None = None
    solar_prev: float | None = None  # prévision corrigée (niveau × ombres)
    solar_raw: float | None = None  # prévision brute du service
    solar_hours_raw: list[float] | None = None  # 24 valeurs, heure locale
    need_prev: float | None = None  # besoin des heures pleines prévu (kWh, maison)
    hp_hours: list[int] | None = None  # heures pleines de la journée
    consumption_real: float | None = None
    solar_real: float | None = None
    solar_blend: float | None = None  # v1.4.8 (D3) : valeur mélangée utilisée par le plan
    solar_hours_real: list[float] | None = None
    need_real: float | None = None
    snow: bool = False
    announced: bool = False  # v1.4.5 : « Je cuisine »
    # N2d (v1.4.9) : énergie annoncée (« Je cuisine », en entier). La prévision du soir est
    # enregistrée AVANT les annonces : elle ne la contient jamais.
    extra_real: float | None = None
    replayed: bool = False  # N2e : prévision de consommation rejouée après coup
    closed: bool = False

    def dump(self) -> dict:
        return {k: v for k, v in self.__dict__.items() if not (v is None or v is False or v == "")}  # 0 est une valeur

    @classmethod
    def load(cls, data: dict) -> DayRecord:
        known = {k: data[k] for k in cls.__dataclass_fields__ if k in data}
        return cls(**known)

    @property
    def need_error(self) -> float | None:
        """Réel − prévu ; le réel d'une journée « Je cuisine » sans l'énergie annoncée (N2d)."""
        if self.need_prev is None or self.need_real is None:
            return None
        if self.announced and self.extra_real is None:
            return None  # annoncée avant la v1.4.9 : part annoncée inconnue
        extra = (self.extra_real or 0.0) if self.announced else 0.0
        return max(0.0, self.need_real - extra) - self.need_prev

    @property
    def snow_covered(self) -> bool:
        """N2c : neige marquée ET production faible. Si les panneaux ont produit au moins
        80 % de la prévision brute, la neige ne les a pas couverts."""
        if not self.snow:
            return False
        if self.solar_real is not None and self.solar_raw and self.solar_real >= SNOW_CLEAR_SHARE * self.solar_raw:
            return False
        return True

    @property
    def excluded_reason(self) -> str | None:
        """N2f : pourquoi une journée fermée n'est pas comparable (None : comparable)."""
        if not self.closed:
            return None
        if not self.hp_hours:
            return "weekend"
        if self.snow_covered:
            return "snow"
        if self.need_prev is None:
            return "no_forecast"
        if self.need_real is None:
            return "incomplete"
        if self.need_error is None:
            return "announced"
        return None

    @property
    def usable(self) -> bool:
        """Journée comparable : prévue, réelle, sans neige sur les panneaux, avec des heures
        pleines (un week-end tout en heures creuses aurait une erreur de 0 qui ne prouve rien)."""
        return self.closed and self.excluded_reason is None


def need_from_hours(consumption: list[float], solar: list[float], hp_hours: list[int]) -> float:
    """Besoin des heures pleines : ce que la maison demande au-delà du soleil."""
    return sum(max(0.0, consumption[h] - solar[h]) for h in hp_hours if 0 <= h < len(consumption))


class Journal:
    def __init__(self, data: dict | None = None) -> None:
        data = data or {}
        self.days: dict[str, DayRecord] = {
            k: DayRecord.load(v) for k, v in (data.get("days") or {}).items()
        }
        self.masks: dict[str, list[float]] = dict(data.get("masks") or {})  # mois "MM" → 24 coefficients
        self.levels: dict[str, float] = dict(data.get("levels") or {})  # jour → niveau du solaire
        self.notice_dismissed: float | None = data.get("notice_dismissed")
        self.peak_kwh: float = float(data.get("peak_kwh") or 0.0)
        # D6 (v1.4.8) : journées dont le réel est à relire dans les statistiques
        self.rebuild: set[str] = {k for k in data.get("rebuild") or [] if k in self.days}
        self.migrated: list[str] = []  # migrations faites à ce chargement (diagnostics)
        version = int(data.get("version") or 1) if data else JOURNAL_VERSION
        for v in range(version, JOURNAL_VERSION):
            MIGRATIONS[v](self)
            self.migrated.append(f"{v}->{v + 1}")

    def dump(self) -> dict:
        return {
            "version": JOURNAL_VERSION,
            "days": {k: v.dump() for k, v in sorted(self.days.items())},
            "masks": self.masks,
            "levels": dict(sorted(self.levels.items())[-60:]),
            "notice_dismissed": self.notice_dismissed,
            "peak_kwh": round(self.peak_kwh, 3),
            "rebuild": sorted(self.rebuild),
        }

    def _trim(self) -> None:
        for k in sorted(self.days)[:-JOURNAL_DAYS]:
            del self.days[k]

    def record_forecast(
        self,
        day: date,
        *,
        day_type: str,
        consumption: float,
        solar: float,
        solar_raw: float,
        solar_hours_raw: list[float],
        need: float,
        hp_hours: list[int],
        solar_blend: float | None = None,
    ) -> None:
        """Le soir : la prévision de la journée suivante (la dernière du soir l'emporte)."""
        key = day.isoformat()
        rec = self.days.get(key) or DayRecord(key)
        if rec.closed:
            return
        rec.day_type = day_type
        rec.consumption_prev = round(consumption, 3)
        rec.solar_prev = round(solar, 3)
        rec.solar_raw = round(solar_raw, 3)
        rec.solar_blend = None if solar_blend is None else round(solar_blend, 3)
        rec.solar_hours_raw = [round(v, 3) for v in solar_hours_raw]
        rec.need_prev = round(need, 3)
        rec.hp_hours = list(hp_hours)
        rec.replayed = False
        self.days[key] = rec
        self.peak_kwh = max(self.peak_kwh, _plausible_max(solar_hours_raw))
        self._trim()

    def close_day(
        self,
        day: date,
        *,
        consumption_hours: list[float] | None,
        solar_hours: list[float] | None,
        snow: bool = False,
        announced: bool = False,
    ) -> DayRecord | None:
        """La nuit suivante : le réel. Une journée sans données complètes reste ouverte."""
        rec = self.days.get(day.isoformat())
        if rec is None or rec.closed:
            return None
        if consumption_hours is None or len(consumption_hours) < 23:
            return None
        sol = solar_hours if solar_hours is not None else [0.0] * len(consumption_hours)
        rec.consumption_real = round(sum(consumption_hours), 3)
        if solar_hours is not None:
            rec.solar_real = round(sum(solar_hours), 3)
            rec.solar_hours_real = [round(v, 3) for v in solar_hours]
            self.peak_kwh = max(self.peak_kwh, _plausible_max(solar_hours))
        rec.need_real = round(need_from_hours(consumption_hours, sol, rec.hp_hours or []), 3)
        rec.snow = snow
        rec.announced = announced
        rec.closed = True
        return rec

    def rebuild_day(self, day: date, *, consumption_hours: list[float] | None, solar_hours: list[float] | None) -> bool:
        """D6 : relit le réel d'une journée fermée dans les statistiques. True si c'est fait."""
        key = day.isoformat()
        rec = self.days.get(key)
        if rec is None:
            self.rebuild.discard(key)
            return False
        if consumption_hours is None or len(consumption_hours) < 23:
            return False
        sol = solar_hours if solar_hours is not None else [0.0] * len(consumption_hours)
        rec.consumption_real = round(sum(consumption_hours), 3)
        if solar_hours is not None:
            rec.solar_real = round(sum(solar_hours), 3)
            rec.solar_hours_real = [round(v, 3) for v in solar_hours]
        rec.need_real = round(need_from_hours(consumption_hours, sol, rec.hp_hours or []), 3)
        self.rebuild.discard(key)
        return True

    def set_extra_real(self, day: date, kwh: float | None) -> None:
        """N2d : énergie annoncée (« Je cuisine ») ajoutée au plan de cette journée."""
        rec = self.days.get(day.isoformat())
        if rec is not None and not rec.closed:
            rec.extra_real = None if kwh is None else round(kwh, 3)

    def replay_candidates(self) -> list[DayRecord]:
        """N2e : journées fermées dont la prévision de consommation a été effacée, mais qui
        ont leurs heures pleines et la prévision solaire du soir."""
        return [
            r for _k, r in sorted(self.days.items())
            if r.closed and r.hp_hours and r.need_prev is None and r.need_real is not None
            and r.solar_hours_raw and len(r.solar_hours_raw) == 24
        ]

    def excluded(self, for_day: date) -> dict[str, int]:
        """N2f : journées fermées de la saison non comparables, par raison."""
        s = season(for_day)
        out: dict[str, int] = {}
        for k, r in self.days.items():
            if k >= for_day.isoformat() or season(date.fromisoformat(k)) != s:
                continue
            reason = r.excluded_reason
            if reason:
                out[reason] = out.get(reason, 0) + 1
        return out

    # -------------------------------------------------------------- erreurs
    def comparable(self, for_day: date, n: int = COMPARABLE_DAYS) -> list[DayRecord]:
        s = season(for_day)
        recs = [r for k, r in sorted(self.days.items()) if r.usable and season(date.fromisoformat(k)) == s
                and k < for_day.isoformat()]
        return recs[-n:]

    def need_errors(self, for_day: date) -> list[float]:
        return [r.need_error for r in self.comparable(for_day) if r.need_error is not None]


def _migrate_1_to_2(journal: Journal) -> None:
    """v1.4.4 : prévisions de consommation fausses (heures décalées d'une heure).

    Les prévisions passées ne se refont pas : effacées. Le réel heure par heure se relit
    dans les statistiques : journées marquées « à reconstruire » (D6, v1.4.8) au lieu
    d'être perdues. Les totaux solaires de la journée, justes, restent pour le niveau.
    """
    for key, rec in journal.days.items():
        rec.consumption_prev = rec.need_prev = None
        if rec.closed:
            rec.need_real = None
            rec.solar_hours_real = None
            journal.rebuild.add(key)
    journal.masks = {}  # recalculés à partir des heures reconstruites


def _plausible_max(values: list[float] | None) -> float:
    return max((v for v in values or [] if v <= MAX_HOUR_KWH), default=0.0)


def _migrate_2_to_3(journal: Journal) -> None:
    """v1.4.9 (N2b) : un saut de compteur (plus de 36 kWh en une heure) a pu être compté
    comme réel. Ces journées sont relues dans les statistiques, où le saut est désormais
    écarté ; le pic de production est recalculé sur les seules valeurs plausibles."""
    peak = 0.0
    for key, rec in journal.days.items():
        bad = any(v > MAX_HOUR_KWH for v in rec.solar_hours_real or []) or any(
            v is not None and v > MAX_HOUR_KWH * 24 for v in (rec.consumption_real, rec.solar_real)
        )
        if bad and rec.closed:
            rec.consumption_real = rec.solar_real = rec.need_real = None
            rec.solar_hours_real = None
            journal.rebuild.add(key)
        peak = max(peak, _plausible_max(rec.solar_hours_raw), _plausible_max(rec.solar_hours_real))
    journal.peak_kwh = peak


def replay_need(rec: DayRecord, consumption_hours: list[float]) -> None:
    """N2e : prévision rejouée. Soleil = prévision brute du soir × niveau gardé ce soir-là
    (prévision corrigée ÷ brute) ; besoin = ce que la maison demande au-delà du soleil
    pendant les heures pleines, comme le plan."""
    raw = rec.solar_hours_raw or [0.0] * 24
    ratio = (rec.solar_prev / rec.solar_raw) if rec.solar_prev is not None and rec.solar_raw else 1.0
    solar = [v * ratio for v in raw]
    rec.consumption_prev = round(sum(consumption_hours), 3)
    rec.need_prev = round(need_from_hours(consumption_hours, solar, rec.hp_hours or []), 3)
    rec.replayed = True


def _migrate_3_to_4(journal: Journal) -> None:
    """v1.4.10 : une heure sans relevé comptait 0 (soleil comme consommation). Les journées
    récentes, encore lisibles dans les statistiques, sont relues ; rien n'est effacé en
    attendant."""
    closed = sorted(k for k, r in journal.days.items() if r.closed)
    journal.rebuild |= set(closed[-REBUILD_RECENT_DAYS:])


# Une fonction par version : MIGRATIONS[v] fait passer le journal de v à v + 1
MIGRATIONS = {1: _migrate_1_to_2, 2: _migrate_2_to_3, 3: _migrate_3_to_4}


# ------------------------------------------------------------------ D3 : solaire mélangé
def _solar_known(rec: DayRecord) -> bool:
    return rec.closed and not rec.snow_covered and rec.solar_real is not None


def recent_solar_mean(journal: Journal, for_day: date, n: int = BLEND_MEAN_DAYS) -> float | None:
    """Production réelle moyenne des n derniers jours comparables avant `for_day`
    (journées complètes, sans neige). None : moins de 3 jours."""
    vals = [r.solar_real for k, r in sorted(journal.days.items()) if k < for_day.isoformat() and _solar_known(r)][-n:]
    if len(vals) < BLEND_MEAN_MIN:
        return None
    return sum(vals) / len(vals)


@dataclass
class Blend:
    weight: float  # part de la prévision corrigée (0,3 à 1)
    days: int  # jours qui ont servi à mesurer le poids
    learning: bool
    error_forecast: float | None  # erreur moyenne de la prévision corrigée (kWh)
    error_mean: float | None  # erreur moyenne de la moyenne récente (kWh)


def blend_weight(journal: Journal, for_day: date) -> Blend:
    """Poids de la prévision : celui qui, sur les 14 derniers jours, aurait donné la plus
    petite erreur moyenne, entre 0,3 et 1 (à égalité, la prévision l'emporte).
    Moins de 7 jours mesurables : 0,5 (apprentissage)."""
    pairs: list[tuple[float, float, float]] = []
    for k, r in sorted(journal.days.items()):
        if k >= for_day.isoformat() or not _solar_known(r) or r.solar_prev is None:
            continue
        naive = recent_solar_mean(journal, date.fromisoformat(k))
        if naive is not None:
            pairs.append((r.solar_prev, naive, r.solar_real))
    pairs = pairs[-BLEND_ERROR_DAYS:]
    if len(pairs) < BLEND_LEARN_DAYS:
        return Blend(BLEND_W_LEARNING, len(pairs), True, None, None)

    def mae(w: float) -> float:
        return sum(abs(w * f + (1 - w) * m - r) for f, m, r in pairs) / len(pairs)

    best_w, best = 1.0, mae(1.0)
    steps = round((1.0 - BLEND_W_MIN) / BLEND_W_STEP)
    for i in range(1, steps + 1):
        w = round(1.0 - i * BLEND_W_STEP, 2)
        e = mae(w)
        if e < best - 1e-9:
            best_w, best = w, e
    return Blend(best_w, len(pairs), False, round(mae(1.0), 2), round(mae(0.0), 2))


def blend(corrected: float, mean: float | None, weight: float) -> float:
    """Solaire utilisé = w × prévision corrigée + (1 − w) × moyenne réelle récente."""
    if mean is None:
        return corrected
    return weight * corrected + (1 - weight) * mean


def smoothed(reads: list[float]) -> float | None:
    """Médiane des 3 dernières lectures : un pic isolé ne change pas la décision."""
    last = [v for v in reads if v is not None][-SMOOTH_READS:]
    return median(last) if last else None


# ------------------------------------------------------------------ Q2 : confiance
@dataclass
class Confidence:
    note: str
    percent: float | None  # 0–100
    error_90: float | None  # kWh
    days: int
    mean_need: float | None
    mean_consumption_error: float | None
    mean_solar_error: float | None


def confidence(journal: Journal, for_day: date) -> Confidence:
    recs = journal.comparable(for_day)
    n = len(recs)
    if n < LEARNING_DAYS:
        return Confidence(NOTE_LEARNING, None, None, n, None, None, None)
    err = [abs(r.need_error) for r in recs]
    e90 = quantile(err, 0.9)
    mean_need = sum(r.need_real for r in recs) / n
    ce = [abs(r.consumption_real - r.consumption_prev) for r in recs
          if r.consumption_real is not None and r.consumption_prev is not None]
    # v1.4.8 (D3) : la confiance juge la valeur que le plan a vraiment utilisée
    se = [abs(r.solar_real - (r.solar_blend if r.solar_blend is not None else r.solar_prev)) for r in recs
          if r.solar_real is not None and (r.solar_blend is not None or r.solar_prev is not None)]
    share = e90 / mean_need if mean_need > 0 else 0.0
    if e90 < RELIABLE_KWH or share < RELIABLE_SHARE:
        note = NOTE_RELIABLE
    elif e90 > UNCERTAIN_KWH and share > UNCERTAIN_SHARE:
        note = NOTE_UNCERTAIN
    else:
        note = NOTE_MEDIUM
    percent = 100.0 if mean_need <= 0 else max(0.0, min(100.0, 100.0 * (1 - share)))
    return Confidence(
        note,
        round(percent, 0),
        round(e90, 2),
        n,
        round(mean_need, 2),
        round(sum(ce) / len(ce), 2) if ce else None,
        round(sum(se) / len(se), 2) if se else None,
    )


# ------------------------------------------------------------------ Q3 : marge automatique
@dataclass
class Margin:
    kwh: float
    fraction: float  # marge ÷ besoin, passée au planificateur
    source: str  # "adaptive" ou "fixed"
    coverage: float | None  # N (0–1)
    reason: str | None  # stock / solar


def coverage(
    peak_price: float,
    charge_price: float,
    efficiency: float,
    resale_price: float,
    battery_fills: bool,
    profile: str,
    wear: float = 0.0,
) -> tuple[float, str]:
    """N = coût du manque ÷ (coût du manque + coût du surplus), décalé par le profil.

    Rendre un kWh use la batterie : l'usure réduit ce que coûte vraiment un manque (v1.4.5)."""
    eff = max(0.5, min(1.0, efficiency))
    shortage = max(0.0, peak_price - charge_price / eff - max(0.0, wear))
    if battery_fills:
        surplus = max(0.0, charge_price / eff - max(0.0, resale_price))
        reason = REASON_SOLAR
    else:
        surplus = max(0.0, charge_price / eff - charge_price)
        reason = REASON_STOCK
    base = shortage / (shortage + surplus) if shortage + surplus > 0 else 0.5
    n = base + PROFILE_SHIFT.get(profile, 0.0)
    return round(min(COVERAGE_MAX, max(COVERAGE_MIN, n)), 3), reason


def margin(
    journal: Journal,
    for_day: date,
    need_kwh: float,
    fixed_fraction: float,
    n: float | None,
    reason: str | None,
) -> Margin:
    """Marge du soir (Q3) ; en apprentissage, la marge fixe du profil (v1.4.1)."""
    errors = journal.need_errors(for_day)
    if len(errors) < LEARNING_DAYS or n is None or need_kwh <= 0:
        return Margin(round(need_kwh * fixed_fraction, 3), fixed_fraction, "fixed", None, None)
    kwh = max(0.0, quantile(errors, n))
    frac = min(MARGIN_CAP, kwh / need_kwh)
    return Margin(round(frac * need_kwh, 3), round(frac, 4), "adaptive", n, reason)


def battery_fills(stock_kwh: float, night_consumption_kwh: float, need_kwh: float,
                  surplus_kwh: float, charge_efficiency: float, usable_kwh: float) -> bool:
    """Le soleil prévu de demain remplirait-il la batterie (stock au lever du jour + surplus) ?"""
    at_sunrise = max(stock_kwh - night_consumption_kwh, need_kwh)
    return at_sunrise + surplus_kwh * charge_efficiency > usable_kwh


# ------------------------------------------------------------------ Q4 : niveau et ombres
def _ratio(pairs: list[tuple[float, float]]) -> float | None:
    total_f = sum(f for f, _ in pairs)
    total_r = sum(r for _, r in pairs)
    if total_f <= 0:
        return None
    return min(LEVEL_MAX, max(LEVEL_MIN, total_r / total_f))


def level_factor(pairs: list[tuple[float, float]]) -> float:
    """Réel ÷ prévu, borné entre 0,3 et 2,0 (v1.4.2, 0,5–1,5 avant).

    v1.4.14 : calculé sur les seuls jours clairs (production ≥ 60 % de la prévision
    corrigée par le niveau de tous les jours, comme le masque d'ombre). Un brouillard
    ou des nuages que la météo n'avait pas vus ne font plus baisser le niveau des jours
    suivants. Moins de 3 jours clairs : tous les jours, comme avant.
    """
    kept = [(f, r) for f, r in pairs if f is not None and r is not None and f >= 0.5]
    if len(kept) < 3:
        return 1.0
    base = _ratio(kept)
    if base is None:
        return 1.0
    clear = [(f, r) for f, r in kept if r >= SHADE_SUNNY * f * base]
    if len(clear) >= 3:
        level = _ratio(clear)
        if level is not None:
            return round(level, 3)
    return round(base, 3)


def shade_mask(journal: Journal, today: date, level: float) -> tuple[list[float] | None, int]:
    """Masque d'ombre (24 coefficients) sur les 30 derniers jours ensoleillés, et leur nombre."""
    recs = [
        r for k, r in sorted(journal.days.items())
        if r.closed and not r.snow_covered and r.solar_hours_raw and r.solar_hours_real
        and len(r.solar_hours_raw) == 24 and len(r.solar_hours_real) == 24
        and k < today.isoformat() and (today - date.fromisoformat(k)).days <= 30
    ]
    sunny = []
    for r in recs:
        prev = sum(r.solar_hours_raw) * level
        if prev > 0 and sum(r.solar_hours_real) >= SHADE_SUNNY * prev:
            sunny.append(r)
    if len(sunny) < SHADE_MIN_DAYS:
        return None, len(sunny)
    peak = journal.peak_kwh or max(max(r.solar_hours_raw) for r in sunny)
    prev_h = [0.0] * 24
    real_h = [0.0] * 24
    for r in sunny:
        for h in range(24):
            if r.solar_hours_raw[h] >= SHADE_MIN_HOUR_SHARE * peak:
                prev_h[h] += r.solar_hours_raw[h]
                real_h[h] += r.solar_hours_real[h]
    tp, tr = sum(prev_h), sum(real_h)
    if tp <= 0 or tr <= 0:
        return None, len(sunny)
    coef = [1.0] * 24
    for h in range(24):
        if prev_h[h] > 0:
            coef[h] = min(SHADE_MAX, max(SHADE_MIN, (real_h[h] / tr) / (prev_h[h] / tp)))
    # le total du jour reste celui du niveau
    weighted = sum(coef[h] * prev_h[h] for h in range(24)) / tp
    if weighted > 0:
        coef = [round(min(SHADE_MAX, max(SHADE_MIN, c / weighted)), 3) for c in coef]
    return coef, len(sunny)


def current_mask(journal: Journal, today: date, level: float) -> tuple[list[float], int, str | None]:
    """Masque à appliquer : celui des 30 derniers jours, sinon celui du même mois (année passée)."""
    mask, days = shade_mask(journal, today, level)
    month = f"{today.month:02d}"
    if mask is not None:
        journal.masks[month] = mask
        return mask, days, month
    stored = journal.masks.get(month)
    if stored and len(stored) == 24:
        return stored, days, month
    return [1.0] * 24, days, None


def shaded_hours(mask: list[float]) -> list[tuple[int, int, int]]:
    """Plages d'heures qui perdent plus de 20 % : [(début, fin, perte en %)]."""
    out: list[tuple[int, int, int]] = []
    h = 0
    while h < 24:
        if mask[h] < 1 - SHADE_SHOW:
            start = h
            losses = []
            while h < 24 and mask[h] < 1 - SHADE_SHOW:
                losses.append(1 - mask[h])
                h += 1
            out.append((start, h, round(100 * sum(losses) / len(losses))))
        else:
            h += 1
    return out


@dataclass
class LevelNotice:
    show: bool  # ligne d'information (masquable)
    alert: bool  # niveau bloqué à une borne pendant 7 jours
    level: float


def level_notice(journal: Journal, today: date, level: float) -> LevelNotice:
    journal.levels[today.isoformat()] = level
    days = [journal.levels[k] for k in sorted(journal.levels) if k <= today.isoformat()]
    last30 = days[-LEVEL_NOTICE_DAYS:]
    out_of_range = len(last30) >= LEVEL_NOTICE_DAYS and all(
        v > LEVEL_NOTICE_HIGH or v < LEVEL_NOTICE_LOW for v in last30
    )
    show = out_of_range
    if show and journal.notice_dismissed:
        show = abs(level / journal.notice_dismissed - 1) > LEVEL_NOTICE_CHANGE
    if not out_of_range:
        journal.notice_dismissed = None  # revenu à la normale : la ligne pourra revenir
    last7 = days[-LEVEL_ALERT_DAYS:]
    alert = len(last7) >= LEVEL_ALERT_DAYS and (
        all(v >= LEVEL_MAX for v in last7) or all(v <= LEVEL_MIN for v in last7)
    )
    return LevelNotice(show, alert, level)
