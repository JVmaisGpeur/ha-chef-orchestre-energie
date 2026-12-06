"""Profil de consommation appris (Python pur, sans Home Assistant).

La consommation de la maison est apprise heure par heure, séparément pour trois
types de jour : semaine, samedi, dimanche et jours fériés. La valeur retenue
pour une heure est la médiane des dernières semaines, qui résiste mieux qu'une
moyenne aux journées exceptionnelles.

v1.4.8 (D5) : dès 3 jours complets, la moyenne réelle remplace la valeur saisie à
l'installation, en attendant les 7 jours du profil appris.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta
from statistics import median

WEEKDAY = "weekday"
SATURDAY = "saturday"
SUNDAY = "sunday"  # dimanche et jours fériés
DAY_TYPES = (WEEKDAY, SATURDAY, SUNDAY)

RELIABILITY_LOW = "low"
RELIABILITY_MEDIUM = "medium"
RELIABILITY_GOOD = "good"
RELIABILITIES = [RELIABILITY_LOW, RELIABILITY_MEDIUM, RELIABILITY_GOOD]
EARLY_DAYS = 3  # D5 (v1.4.8) : jours complets avant de quitter la valeur saisie
LEARNED_DAYS = 7  # profil appris heure par heure

# Forme type d'une journée de maison (part de la consommation par heure, somme = 1).
# Sert tant qu'il n'y a pas assez d'historique.
DEFAULT_SHAPE = [
    0.030, 0.026, 0.025, 0.025, 0.026, 0.030,  # 0 h - 5 h
    0.040, 0.048, 0.045, 0.040, 0.038, 0.042,  # 6 h - 11 h
    0.048, 0.044, 0.038, 0.036, 0.040, 0.050,  # 12 h - 17 h
    0.065, 0.070, 0.065, 0.055, 0.045, 0.039,  # 18 h - 23 h
]
_total = sum(DEFAULT_SHAPE)
DEFAULT_SHAPE = [v / _total for v in DEFAULT_SHAPE]


def easter(year: int) -> date:
    """Dimanche de Pâques (algorithme de Meeus/Jones/Butcher)."""
    a = year % 19
    b, c = divmod(year, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month, day = divmod(h + l - 7 * m + 114, 31)
    return date(year, month, day + 1)


def french_holidays(year: int) -> set[date]:
    p = easter(year)
    return {
        date(year, 1, 1),
        p + timedelta(days=1),  # lundi de Pâques
        date(year, 5, 1),
        date(year, 5, 8),
        p + timedelta(days=39),  # Ascension
        p + timedelta(days=50),  # lundi de Pentecôte
        date(year, 7, 14),
        date(year, 8, 15),
        date(year, 11, 1),
        date(year, 11, 11),
        date(year, 12, 25),
    }


def day_type(d: date) -> str:
    if d in french_holidays(d.year) or d.weekday() == 6:
        return SUNDAY
    if d.weekday() == 5:
        return SATURDAY
    return WEEKDAY


# N2a (v1.4.9) : au-delà, une valeur horaire est un saut du compteur (remise à zéro puis
# retour au total, changement d'unité), pas une énergie réelle
MAX_HOUR_KWH = 36.0


class ConsumptionProfile:
    """Consommation prévue (kWh) pour chaque heure, selon le type de jour."""

    def __init__(self, daily_kwh_fallback: float = 10.0) -> None:
        self.daily_kwh_fallback = daily_kwh_fallback
        self.hourly: dict[str, list[float | None]] = {t: [None] * 24 for t in DAY_TYPES}
        self.days_of_data = 0
        self.early_daily: float | None = None  # D5 : moyenne des jours complets (3 à 6 jours)
        self.early_shape: list[float] = list(DEFAULT_SHAPE)

    def learn(self, samples: list[tuple[datetime, float]], weeks: int = 4) -> None:
        """Apprend à partir de valeurs horaires (début d'heure en heure locale, kWh).

        Seules les `weeks` dernières semaines sont gardées. Les valeurs négatives
        ou aberrantes (plus de 36 kWh en une heure) sont ignorées.
        """
        self.early_daily = None
        self.early_shape = list(DEFAULT_SHAPE)
        if not samples:
            self.days_of_data = 0
            self.hourly = {t: [None] * 24 for t in DAY_TYPES}
            return
        last = max(ts for ts, _ in samples)
        since = last - timedelta(weeks=weeks)
        buckets: dict[tuple[str, int], list[float]] = defaultdict(list)
        hours: dict[date, set[int]] = defaultdict(set)
        totals: dict[date, float] = defaultdict(float)
        for ts, kwh in samples:
            if ts <= since or kwh is None or kwh < 0 or kwh > MAX_HOUR_KWH:
                continue
            buckets[(day_type(ts.date()), ts.hour)].append(kwh)
            hours[ts.date()].add(ts.hour)
            totals[ts.date()] += kwh
        # v1.4.8 (D5) : seules les journées complètes comptent (pas la journée en cours)
        complete = [d for d, h in hours.items() if len(h) >= 23 and d < last.date()]
        self.days_of_data = len(complete)
        self.hourly = {t: [None] * 24 for t in DAY_TYPES}
        for (t, h), values in buckets.items():
            self.hourly[t][h] = median(values)
        if EARLY_DAYS <= len(complete) < LEARNED_DAYS:
            self.early_daily = sum(totals[d] for d in complete) / len(complete)
            shape = [self.hourly[WEEKDAY][h] for h in range(24)]
            if any(v is None for v in shape):
                shape = [self.hourly[day_type(complete[-1])][h] for h in range(24)]
            if all(v is not None for v in shape) and sum(shape) > 0:
                total = sum(shape)
                self.early_shape = [v / total for v in shape]

    @property
    def source(self) -> str:
        """« entered » (valeur saisie), « early » (moyenne de 3 à 6 jours) ou « learned »."""
        if self.days_of_data >= LEARNED_DAYS:
            return "learned"
        return "early" if self.early_daily is not None else "entered"

    @property
    def reliability(self) -> str:
        if self.days_of_data < 7:
            return RELIABILITY_LOW
        if self.days_of_data < 21:
            return RELIABILITY_MEDIUM
        return RELIABILITY_GOOD

    def hour_kwh(self, when: datetime) -> float:
        """Consommation prévue pour l'heure qui contient `when`."""
        fallback = self.daily_kwh_fallback * DEFAULT_SHAPE[when.hour]
        if self.days_of_data < LEARNED_DAYS:
            if self.early_daily is not None:  # D5 : moyenne réelle, forme réelle si connue
                return self.early_daily * self.early_shape[when.hour]
            return fallback
        t = day_type(when.date())
        v = self.hourly[t][when.hour]
        if v is None:
            # Type de jour pas encore vu : on prend la semaine, sinon la forme type
            v = self.hourly[WEEKDAY][when.hour]
        return fallback if v is None else v

    def day_kwh(self, d: date, tz) -> float:
        start = datetime(d.year, d.month, d.day, tzinfo=tz)
        return sum(self.hour_kwh(start + timedelta(hours=h)) for h in range(24))


def hourly_changes(points: list[tuple[datetime, float]]) -> list[tuple[datetime, float]]:
    """Transforme des relevés cumulés (début d'heure, total kWh) en consommations horaires.

    Home Assistant range sous « 4 h » le total atteint à la FIN de l'heure de 4 h : l'écart
    avec le relevé précédent est l'énergie de 4 h à 5 h (v1.4.4 ; avant, elle était comptée
    à 3 h et tout le profil avait une heure d'avance).
    Une remise à zéro du compteur (total qui baisse) est ignorée, comme un saut de plus de
    36 kWh en une heure (N2a, v1.4.9) : l'heure manque au lieu d'être fausse.
    """
    out = []
    prev = None
    for ts, total in sorted(points):
        if prev is not None and total is not None and prev[1] is not None:
            diff = total - prev[1]
            if 0 <= diff <= MAX_HOUR_KWH:
                out.append((ts, round(diff, 6)))
        prev = (ts, total)
    return out


def house_balance(
    changes: dict[str, dict[datetime, float]], flows: dict[str, list[str]]
) -> tuple[dict[datetime, float], int]:
    """Consommation de la maison par heure, et nombre d'heures écartées (v1.4.4).

    Réseau + solaire + décharge − charge − injection. Une heure où l'un de ces compteurs
    n'a pas de relevé est écartée : un compteur de batterie installé il y a une semaine ne
    doit pas faire croire que la maison ne consommait rien les soirs d'avant. Un compteur
    sans aucun relevé sur la période est ignoré.
    """
    known = {k: [s for s in sids if changes.get(s)] for k, sids in flows.items()}
    required = [s for sids in known.values() for s in sids]
    out: dict[datetime, float] = {}
    dropped = 0
    for ts in sorted({t for s in known.get("import", []) for t in changes[s]}):
        if any(ts not in changes[s] for s in required):
            dropped += 1
            continue
        out[ts] = sum(
            sign * changes[s][ts]
            for key, sign in (("import", 1), ("export", -1), ("solar", 1), ("charge", -1), ("discharge", 1))
            for s in known.get(key, [])
        )
    return out, dropped


def correction_factor(pairs: list[tuple[float, float]]) -> float:
    """Rapport production réelle / prévue sur les jours fournis, borné entre 0,5 et 1,5.

    `pairs` = (prévu kWh, réel kWh). Les jours où l'on prévoyait moins de 0,5 kWh
    sont ignorés.
    """
    kept = [(f, r) for f, r in pairs if f is not None and r is not None and f >= 0.5]
    if len(kept) < 3:
        return 1.0
    total_f = sum(f for f, _ in kept)
    total_r = sum(r for _, r in kept)
    if total_f <= 0:
        return 1.0
    return round(min(1.5, max(0.5, total_r / total_f)), 3)


def measured_efficiency(charged_kwh: float, discharged_kwh: float, default: float) -> float:
    """Rendement aller-retour mesuré, si assez d'énergie a transité (≥ 5 kWh)."""
    if charged_kwh is None or discharged_kwh is None or charged_kwh < 5:
        return default
    return round(min(0.98, max(0.6, discharged_kwh / charged_kwh)), 3)


EFFICIENCY_BOUNDS = (0.60, 0.95)  # C0 (v1.4.0) : hors de ces bornes, le rendement saisi reste


def ac_efficiency(
    grid_in: dict, charged: dict, discharged: dict, home_out: dict, min_kwh: float = 5.0
) -> tuple[float | None, float | None, float | None]:
    """C0 : rendement aller-retour mesuré côté prise, (η, η_c, η_d), non borné.

    η_c = énergie entrée dans le pack ÷ énergie entrée côté AC (réseau → pack) ;
    η_d = énergie sortie vers la maison ÷ énergie sortie du pack (pack → maison).
    Chaque argument : {heure: kWh}. Sur un modèle à entrées PV en courant continu, le
    pack reçoit aussi le solaire et la maison aussi : seules comptent les heures où le
    pack n'a pas reçu plus que l'entrée AC (charge) et où la maison n'a pas reçu plus que
    la sortie du pack (décharge). None si moins de `min_kwh` ont transité.
    """
    c_in = c_out = 0.0
    for ts, ac in grid_in.items():
        pack = charged.get(ts, 0.0)
        if ac > 0 and 0 < pack <= ac:
            c_in += ac
            c_out += pack
    d_in = d_out = 0.0
    for ts, pack in discharged.items():
        home = home_out.get(ts, 0.0)
        if pack > 0 and 0 < home <= pack:
            d_in += pack
            d_out += home
    eta_c = round(c_out / c_in, 3) if c_in >= min_kwh else None
    eta_d = round(d_out / d_in, 3) if d_in >= min_kwh else None
    eta = round(eta_c * eta_d, 3) if eta_c is not None and eta_d is not None else None
    return eta, eta_c, eta_d


CYCLE_MIN = 3  # cycles complets d'énergie chargée, au minimum (F2, v1.4.1)
CYCLE_MIN_KWH = 10.0
CYCLE_MAX_STOCK_SHARE = 0.25  # variation du stock au plus un quart de l'énergie chargée


def cycle_efficiency(charged: float, delivered: float, stock_change: float, capacity: float) -> float | None:
    """F2 (v1.4.1) : rendement aller-retour sur une période, corrigé de la variation du stock.

    (énergie rendue + variation du stock) ÷ énergie chargée : une batterie qui finit la
    période plus vide qu'au début a rendu une énergie qu'elle n'a pas rechargée, qui ne
    doit pas compter comme rendue sans perte. Variation du stock = (niveau à la fin −
    niveau au début) × capacité utile. None : trop peu de cycles, ou stock trop changeant.
    """
    if capacity <= 0 or charged < max(CYCLE_MIN * capacity, CYCLE_MIN_KWH):
        return None
    if abs(stock_change) > CYCLE_MAX_STOCK_SHARE * charged:
        return None
    return round((delivered + stock_change) / charged, 3)


CYCLE_PROVISIONAL = 1.5  # D7 (v1.4.8) : mesure « provisoire » dès 1,5 cycle
CYCLE_PROVISIONAL_STOCK_SHARE = 0.15  # et une variation du stock d'au plus 15 %


def cycle_thresholds(capacity: float) -> tuple[float, float]:
    """Énergie chargée pour une mesure provisoire, puis pour une mesure ordinaire (kWh)."""
    return max(CYCLE_PROVISIONAL * capacity, CYCLE_MIN_KWH), max(CYCLE_MIN * capacity, CYCLE_MIN_KWH)


def cycle_measure(
    charged: float, delivered: float, stock_change: float, capacity: float
) -> tuple[float | None, bool]:
    """D7 : (rendement, provisoire). Dès 1,5 cycle, mesure provisoire si le stock a peu
    changé (15 % au plus) ; dès 3 cycles, mesure ordinaire (25 % au plus)."""
    if capacity <= 0:
        return None, False
    provisional, full = cycle_thresholds(capacity)
    if charged >= full:
        return cycle_efficiency(charged, delivered, stock_change, capacity), False
    if charged >= provisional and abs(stock_change) <= CYCLE_PROVISIONAL_STOCK_SHARE * charged:
        return round((delivered + stock_change) / charged, 3), True
    return None, False


def within_efficiency_bounds(eta: float | None) -> bool:
    return eta is not None and EFFICIENCY_BOUNDS[0] <= eta <= EFFICIENCY_BOUNDS[1]


ENERGY_FACTORS = {"wh": 0.001, "kwh": 1.0, "mwh": 1000.0, "gwh": 1_000_000.0}


def energy_factor(unit: str | None) -> float:
    """Facteur pour convertir une énergie en kWh (Enphase compte en MWh, d'autres en Wh)."""
    return ENERGY_FACTORS.get((unit or "kWh").strip().lower(), 1.0)


def energy_dashboard_stats(prefs: dict | None) -> dict[str, list[str]]:
    """Compteurs déclarés dans le tableau Énergie (D10).

    Accepte l'ancien format (grid → flow_from/flow_to) et le format à plat.
    Retourne {"import": [...], "export": [...], "solar": [...], "charge": [...], "discharge": [...]}.
    """
    out: dict[str, list[str]] = {k: [] for k in ("import", "export", "solar", "charge", "discharge")}
    for src_ in (prefs or {}).get("energy_sources") or []:
        kind = src_.get("type")
        if kind == "grid":
            for f in src_.get("flow_from") or []:
                if f.get("stat_energy_from"):
                    out["import"].append(f["stat_energy_from"])
            for f in src_.get("flow_to") or []:
                if f.get("stat_energy_to"):
                    out["export"].append(f["stat_energy_to"])
            if src_.get("stat_energy_from"):
                out["import"].append(src_["stat_energy_from"])
            if src_.get("stat_energy_to"):
                out["export"].append(src_["stat_energy_to"])
        elif kind == "solar" and src_.get("stat_energy_from"):
            out["solar"].append(src_["stat_energy_from"])
        elif kind == "battery":
            if src_.get("stat_energy_from"):
                out["discharge"].append(src_["stat_energy_from"])
            if src_.get("stat_energy_to"):
                out["charge"].append(src_["stat_energy_to"])
    return out


def replay_hours(
    samples: list[tuple[datetime, float]], day_start: datetime, weeks: int, daily_kwh_fallback: float
) -> list[float]:
    """N2e (v1.4.9) : consommation que le Chef aurait prévue pour la journée qui commence à
    `day_start` (heure locale), en n'apprenant que sur les données d'AVANT cette journée."""
    profile = ConsumptionProfile(daily_kwh_fallback)
    profile.learn([(ts, v) for ts, v in samples if ts < day_start], weeks=weeks)
    return [profile.hour_kwh(day_start + timedelta(hours=h)) for h in range(24)]


def fill_missing_hours(values: list[float | None]) -> list[float]:
    """v1.4.10 : une heure sans relevé (saut de compteur écarté, coupure) prend la moyenne de
    ses voisines au lieu de 0 : un 0 ferait croire à une ombre ou à une maison éteinte."""
    out: list[float] = []
    for h, v in enumerate(values):
        if v is not None:
            out.append(v)
            continue
        near = [values[k] for k in (h - 1, h + 1) if 0 <= k < len(values) and values[k] is not None]
        out.append(sum(near) / len(near) if near else 0.0)
    return out
