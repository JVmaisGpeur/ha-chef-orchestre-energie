"""Calcul du plan : faut-il charger cette nuit, combien, quand, et dans quel mode.

Ce module est du Python pur (aucun import de Home Assistant) pour pouvoir être
testé seul. Il travaille sur des pas de temps réguliers (15 min par défaut) qui
couvrent les prochaines 24 à 48 h.

Vocabulaire :
- fenêtre creuse : la prochaine suite continue de pas en heures creuses
  (celle en cours si on y est déjà) ;
- période à couvrir : du bout de cette fenêtre au début de la suivante ;
- énergie batterie : kWh stockés au-dessus du SOC minimum.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
import math

# Modes de ha-zendure-solarflow-local (contrat, interface 1)
MODE_OFF = "off"
MODE_SMART = "smart"
MODE_SMART_CHARGE = "smart_charge"
MODE_GRID_CHARGE = "grid_charge"

# États du plan de la nuit (capteur night_plan)
PLAN_CHARGE = "charge"
PLAN_IDLE = "idle"
PLAN_NOT_PROFITABLE = "not_profitable"
PLAN_NOTHING_TO_COVER = "nothing_to_cover"
PLAN_SUSPENDED = "suspended"
PLAN_MISSING_DATA = "missing_data"
PLAN_STATES = [
    PLAN_CHARGE,
    PLAN_IDLE,
    PLAN_NOT_PROFITABLE,
    PLAN_NOTHING_TO_COVER,
    PLAN_SUSPENDED,
    PLAN_MISSING_DATA,
]

# Raisons (attribut reason, traduites dans l'interface)
REASON_CHARGE_NEEDED = "charge_needed"
REASON_ENOUGH_ENERGY = "enough_energy"
REASON_SOLAR_COVERS = "solar_covers"
REASON_GAIN_TOO_LOW = "gain_too_low"
REASON_NO_PEAK_HOURS = "no_peak_hours"
REASON_NO_OFF_PEAK = "no_off_peak"
REASON_CAPACITY_SHORT = "capacity_short"
REASON_FORCED_CHARGE = "forced_charge"
REASON_FORCED_IDLE = "forced_idle"
REASON_MISSING_DATA = "missing_data"
REASON_RESERVE = "reserve_topup"  # v1.6.0 : complément jusqu'à la réserve voulue
REASON_BELOW_MIN = "below_min"  # v1.6.0 : batterie sous son SOC minimum
REASONS = [
    REASON_CHARGE_NEEDED,
    REASON_ENOUGH_ENERGY,
    REASON_SOLAR_COVERS,
    REASON_GAIN_TOO_LOW,
    REASON_NO_PEAK_HOURS,
    REASON_NO_OFF_PEAK,
    REASON_CAPACITY_SHORT,
    REASON_FORCED_CHARGE,
    REASON_FORCED_IDLE,
    REASON_MISSING_DATA,
    REASON_RESERVE,
    REASON_BELOW_MIN,
]

SOLAR_MIN_KWH = 0.02  # en dessous, on considère qu'il n'y a pas de soleil sur le pas
MIN_CHARGE_KWH = 0.1  # en dessous, la charge ne vaut pas la peine
# v1.6.0 : complément de la réserve lancé à partir de 2 points manquants (pas de petites charges
# répétées), et batterie sous son minimum remontée 2 points au-dessus
RESERVE_GAP = 0.02
BELOW_MIN_MARGIN = 0.02
# v1.4.6 (C8) : charge étalée dès le début des heures creuses
CHARGE_LATE, CHARGE_SPREAD = "late", "spread"
CHARGE_TIMINGS = [CHARGE_SPREAD, CHARGE_LATE]
SPREAD_FACTOR = 1.25  # puissance × 1,25 : du temps gardé en réserve
SPREAD_MIN_W = 600.0  # en dessous, le rendement des batteries chute
LAST_NIGHT_H = 7.0  # week-end : la charge se fait la dernière nuit (23 h → 6 h)


@dataclass
class Step:
    """Un pas de temps à venir."""

    start: datetime
    consumption_kwh: float  # consommation de base prévue (hors gros consommateurs)
    solar_kwh: float  # production solaire prévue
    price: float | None  # €/kWh, None si inconnu
    off_peak: bool  # heures creuses
    loads_w: float = 0.0  # puissance des gros consommateurs attendus


@dataclass
class Battery:
    capacity_kwh: float  # capacité utile (100 % du SOC)
    soc: float  # %
    soc_min: float = 10.0
    soc_max: float = 100.0
    max_charge_w: float = 2400.0
    max_discharge_w: float = 2400.0
    grid_soc_max: float | None = None  # plafond de la charge réseau (SOC max de l'utilisateur)

    @property
    def grid_cap(self) -> float:
        cap = self.soc_max if self.grid_soc_max is None else min(self.soc_max, self.grid_soc_max)
        return max(self.soc_min, cap)

    @property
    def range_kwh(self) -> float:
        return max(0.0, self.capacity_kwh * (self.soc_max - self.soc_min) / 100)

    @property
    def energy_kwh(self) -> float:
        """Énergie au-dessus du SOC minimum."""
        e = self.capacity_kwh * (self.soc - self.soc_min) / 100
        return min(max(0.0, e), self.range_kwh)


@dataclass
class Settings:
    efficiency: float = 0.85  # rendement aller-retour
    wear_eur_kwh: float = 0.0  # usure par kWh restitué
    gain_threshold: float = 0.02  # €/kWh
    safety_margin: float = 0.10  # majoration du besoin des heures rentables
    import_limit_w: float = 9000.0  # soutirage maximal pendant la charge
    finish_advance_min: int = 30  # la charge doit finir avant la fin des HC
    # P1 (v1.4.0) : nuit sur batterie quand le soleil de demain suffit
    night_on_battery: bool = False
    night_reserve_kwh: float = 2.0  # réserve en plus du besoin des prochaines heures pleines
    charge_timing: str = CHARGE_LATE  # v1.4.6 (C8) : « spread » = étalée dès le début des heures creuses
    # v1.4.8 (D4) : énergie (kWh au-dessus du SOC min) gardée à chaque pas d'heures pleines
    # pour un jour rouge proche ; None : pas de réserve sur ce pas
    red_hold: list[float | None] | None = None
    # v1.4.12 : puissance de charge au réseau choisie pour la charge complète ; None : pleine puissance
    charge_cap_w: float | None = None
    # v1.6.0 : réserve voulue (SOC %), jamais écrite dans la batterie ; None : pas de réserve
    reserve_soc: float | None = None
    reserve_charging: bool = False  # charge réseau en cours : elle va jusqu'à la réserve
    # v1.6.0 : niveau où la charge solaire s'arrête (SOC %), jusqu'à `level_max_until`
    level_max: float | None = None
    level_max_until: datetime | None = None


def _reserve_kwh(b: Battery, s: Settings) -> float:
    """Réserve voulue, en kWh au-dessus du SOC minimum de la batterie."""
    if s.reserve_soc is None:
        return 0.0
    return max(0.0, b.capacity_kwh * (min(s.reserve_soc, b.grid_cap) - b.soc_min) / 100)


def _level_kwh(st: Step, b: Battery, s: Settings) -> float:
    """Énergie où la charge solaire s'arrête sur ce pas (niveau maximum voulu)."""
    if s.level_max is None or (s.level_max_until is not None and st.start >= s.level_max_until):
        return b.range_kwh
    return min(b.range_kwh, max(0.0, b.capacity_kwh * (s.level_max - b.soc_min) / 100))


def _grid_w(b: Battery, s: Settings) -> float:
    """Puissance de charge au réseau : celle de la batterie, ou moins si l'utilisateur l'a choisie."""
    return b.max_charge_w if s.charge_cap_w is None else min(b.max_charge_w, s.charge_cap_w)


@dataclass
class Override:
    """Consigne imposée pour une nuit (service force_night)."""

    mode: str  # "charge" ou "idle"
    target_soc: float | None = None


@dataclass
class StepPlan:
    start: datetime
    mode: str
    soc: float  # SOC simulé en fin de pas
    price: float | None
    consumption_kwh: float
    solar_kwh: float
    charge_kwh: float = 0.0  # énergie prise au réseau pour la batterie
    discharge_kwh: float = 0.0  # énergie fournie à la maison par la batterie
    profitable: bool = False
    off_peak: bool = False
    overflow_kwh: float = 0.0  # surplus solaire qui ne rentre plus (batterie pleine)
    floor_soc: float | None = None  # P1 : plancher de la nuit sur batterie sur ce pas (SOC %)
    energy_kwh: float = 0.0  # v1.4.10 : énergie simulée en fin de pas (au-dessus du SOC min), non arrondie


@dataclass
class Plan:
    state: str
    reason: str
    window_start: datetime | None = None
    window_end: datetime | None = None
    cover_end: datetime | None = None  # fin de la période à couvrir
    charge_end: datetime | None = None
    price_gap: float | None = None  # meilleur écart HP − (HC ÷ rendement + usure), €/kWh
    reserve_soc: float | None = None  # v1.6.0 : réserve voulue par l'utilisateur (SOC %)
    soc_min: float | None = None  # SOC minimum utilisé par la simulation
    soc_max: float | None = None  # SOC maximum utilisé par la simulation
    charge_start: datetime | None = None
    target_soc: float | None = None
    energy_to_charge_kwh: float = 0.0  # énergie à stocker dans la batterie
    grid_energy_kwh: float = 0.0  # énergie prise au réseau pour la stocker
    peak_need_kwh: float = 0.0  # besoin des heures pleines rentables
    consumption_kwh: float = 0.0  # consommation prévue sur la période à couvrir
    solar_kwh: float = 0.0  # production prévue sur la période à couvrir
    forecast_gain_eur: float = 0.0
    may_not_finish: bool = False
    charge_power_w: float | None = None  # v1.4.6 (C8) : puissance de charge lissée
    power_alert: bool = False
    capacity_short: bool = False
    # P1 : off (désactivée ou nuit avec charge), active (la batterie alimente la maison
    # en heures creuses), kept (gardée pour les prochaines heures pleines)
    night_on_battery: str = "off"
    night_floor_soc: float | None = None  # plancher au début des prochaines heures creuses
    next_peak_need_kwh: float | None = None  # besoin des prochaines heures pleines (côté batterie)
    next_peak_overflow_kwh: float | None = None  # surplus solaire qui ne rentrera pas dans la batterie
    # v1.4.8 (D4) : énergie gardée pour un jour rouge proche
    red_day: str | None = None  # AAAA-MM-JJ
    red_confirmed: bool | None = None
    red_keep_kwh: float | None = None
    full: FullCharge | None = None  # v1.4.12 : charge complète immédiate ou à la date choisie
    forced: FullCharge | None = None  # v1.6.0 : charge demandée avec « Charger la batterie »
    steps: list[StepPlan] = field(default_factory=list)

    def step_at(self, when: datetime) -> StepPlan | None:
        for sp in self.steps:
            if sp.start <= when < sp.start + _step_len(self.steps):
                return sp
        return None

    def mode_at(self, when: datetime) -> str | None:
        sp = self.step_at(when)
        return sp.mode if sp else None

    def floor_at(self, when: datetime) -> float | None:
        """P1 : plancher de la nuit sur batterie en vigueur à cet instant (SOC %), ou None."""
        sp = self.step_at(when)
        return sp.floor_soc if sp and sp.mode == MODE_SMART else None


def _step_len(steps) -> timedelta:
    if len(steps) >= 2:
        return steps[1].start - steps[0].start
    return timedelta(minutes=15)


# ---------------------------------------------------------------- outils
def find_window(steps: list[Step]) -> tuple[int, int] | None:
    """Indices [début, fin) de la prochaine fenêtre creuse."""
    i = 0
    while i < len(steps) and not steps[i].off_peak:
        i += 1
    if i == len(steps):
        return None
    j = i
    while j < len(steps) and steps[j].off_peak:
        j += 1
    return i, j


def cover_range(steps: list[Step], window_end: int) -> tuple[int, int]:
    """Indices [début, fin) de la période à couvrir après la fenêtre."""
    k = window_end
    while k < len(steps) and not steps[k].off_peak:
        k += 1
    return window_end, k


def peak_need(
    steps: list[Step], start: int, s: Settings, e_range: float, max_discharge_w: float | None = None
) -> float | None:
    """P1 : énergie (côté batterie) qu'il faut au début des heures pleines qui commencent
    à `start` pour ne rien acheter avant les heures creuses suivantes, compte tenu du
    soleil prévu qui recharge la batterie entre-temps. None si aucune heure pleine.
    Ce que la puissance des batteries ne permet pas de fournir n'est pas gardé (v1.4.5, U4)."""
    if start >= len(steps) or steps[start].off_peak:
        return None
    eta = math.sqrt(min(max(s.efficiency, 0.3), 1.0))
    cumul = need = 0.0
    step_h = (steps[1].start - steps[0].start).total_seconds() / 3600 if len(steps) > 1 else 0.25
    k = start
    while k < len(steps) and not steps[k].off_peak:
        net = steps[k].consumption_kwh - steps[k].solar_kwh
        if max_discharge_w:
            net = min(net, max_discharge_w / 1000 * step_h)
        cumul += net / eta if net > 0 else net * eta
        cumul = max(cumul, -e_range)  # la batterie ne stocke pas plus que sa capacité
        need = max(need, cumul)
        k += 1
    return need


def night_floors(
    steps: list[Step], s: Settings, e_range: float, max_discharge_w: float | None = None
) -> list[float | None]:
    """P1 (v1.4.0) : plancher de la nuit sur batterie pour chaque pas en heures creuses.

    Énergie (kWh au-dessus du SOC min) à garder à ce pas : le besoin des prochaines
    heures pleines (+ marge de prudence + réserve), moins le surplus solaire prévu d'ici
    là, qui rechargera la batterie (un samedi matin, le soleil du week-end compte).
    Recalculé à chaque pas : nuit, week-end entier ou jour férié. Si les prévisions
    s'arrêtent avant les prochaines heures pleines (vendredi soir, avant un long week-end
    en heures creuses), seule la réserve est gardée, moins le soleil prévu d'ici là.
    None : pas un pas d'heures creuses.
    """
    eta = math.sqrt(min(max(s.efficiency, 0.3), 1.0))
    floors: list[float | None] = [None] * len(steps)
    for k, st in enumerate(steps):
        if not st.off_peak:
            continue
        p = k + 1
        while p < len(steps) and steps[p].off_peak:
            p += 1
        need = peak_need(steps, p, s, e_range, max_discharge_w)
        if need is None:  # heures pleines au-delà des prévisions : la réserve seule
            keep = s.night_reserve_kwh
        else:
            keep = need * (1 + s.safety_margin) + s.night_reserve_kwh if need > 0 else 0.0
        for j in range(p - 1, k, -1):  # le soleil d'ici là recharge la batterie
            net = steps[j].consumption_kwh - steps[j].solar_kwh
            if net < 0:
                keep = max(0.0, keep + net * eta)
        floors[k] = min(keep, e_range)
    return floors


def solar_room_floors(base: list[StepPlan], b: Battery, s: Settings) -> list[float | None]:
    """N1 (v1.4.9) : énergie à garder à chaque pas d'heures creuses pour que la nuit sur
    batterie ne vide que ce que le soleil ferait déborder.

    `base` : le plan SANS nuit sur batterie. Au pas k, la batterie aurait l'énergie e_k ;
    le surplus solaire qui ne rentrerait pas (débordement) d'ici à ce qu'elle se vide
    d'elle-même est la place qu'il vaut la peine de faire. Au-delà d'une batterie vide,
    la place faite maintenant ne sert plus. Vider davantage, c'est racheter plus tard au
    réseau ce kWh, avec les pertes et l'usure.
    None : pas un pas d'heures creuses.
    """
    eta = math.sqrt(min(max(s.efficiency, 0.3), 1.0))
    cap = b.capacity_kwh
    if not cap:
        return [None] * len(base)
    e0 = min(cap * (b.soc - b.soc_min) / 100, b.range_kwh)
    # v1.4.10 : énergie non arrondie ; avec le SOC arrondi à 0,1 %, le plancher tombait un
    # peu sous l'énergie réelle et le mode changeait à chaque quart d'heure
    energy = [sp.energy_kwh for sp in base]
    out: list[float | None] = [None] * len(base)
    for k, sp in enumerate(base):
        if not sp.off_peak:
            continue
        spill = 0.0
        for j in range(k, len(base)):
            spill += base[j].overflow_kwh
            if energy[j] <= 1e-3 and base[j].overflow_kwh <= 0:
                break
        e_k = e0 if k == 0 else energy[k - 1]
        out[k] = max(0.0, e_k - spill * eta)
    return out


def red_hold_floors(
    steps: list[Step], eligible: list[bool], end: int, keep_kwh: float, efficiency: float, e_range: float
) -> list[float | None]:
    """D4 (v1.4.8) : énergie à garder à chaque pas pour arriver au jour rouge avec `keep_kwh`.

    `end` : premier pas du jour rouge (ou len(steps) s'il est au-delà des prévisions).
    Comme pour la nuit sur batterie, le surplus solaire prévu d'ici là, qui rechargera la
    batterie, est retiré : garder plus ferait déborder le soleil vers le réseau. Seuls les
    pas `eligible` (heures pleines d'un jour qui n'est pas rouge) reçoivent un plancher.
    """
    eta = math.sqrt(min(max(efficiency, 0.3), 1.0))
    out: list[float | None] = [None] * len(steps)
    keep = min(max(0.0, keep_kwh), e_range)
    for k in range(min(end, len(steps)) - 1, -1, -1):
        if eligible[k] and keep > 0:
            out[k] = round(keep, 4)
        net = steps[k].consumption_kwh - steps[k].solar_kwh
        if net < 0:
            keep = max(0.0, keep + net * eta)
    return out


def charge_cost(price_hc: float, s: Settings) -> float:
    """Coût d'un kWh restitué par la batterie après une charge au prix HC."""
    eff = min(max(s.efficiency, 0.3), 1.0)
    return price_hc / eff + s.wear_eur_kwh


def _simulate(
    steps: list[Step],
    idx: range,
    e0: float,
    e_range: float,
    profitable: list[bool],
    s: Settings,
    b: Battery,
    step_h: float,
    floor: list[float | None] | None = None,
) -> tuple[float, float]:
    """Simule la batterie sur les pas `idx`.

    Retourne (énergie minimale atteinte, énergie finale). L'énergie peut devenir
    négative : c'est ce qui permet de mesurer ce qui manque.
    """
    eta = math.sqrt(min(max(s.efficiency, 0.3), 1.0))
    e = e0
    lowest = e0
    max_out = b.max_discharge_w / 1000 * step_h
    max_in = b.max_charge_w / 1000 * step_h
    for k in idx:
        st = steps[k]
        net = st.consumption_kwh - st.solar_kwh
        if net < 0:
            stored = min(-net, max_in) * eta
            e = max(e, min(e + stored, e_range, _level_kwh(st, b, s)))
        elif profitable[k] and net > 0:
            need = net * (1 + s.safety_margin)
            delivered = min(need, max_out)
            if floor is not None and floor[k] is not None:  # D4 : énergie gardée
                delivered = min(delivered, max(0.0, e - floor[k]) * eta)
            e -= delivered / eta
        lowest = min(lowest, e)
    return lowest, e


def _needed_start_energy(
    steps, idx, e_range, profitable, s, b, step_h
) -> float:
    """Énergie minimale au début de `idx` pour ne jamais passer sous le SOC min."""
    lo, hi = 0.0, e_range
    lowest, _ = _simulate(steps, idx, hi, e_range, profitable, s, b, step_h)
    if lowest < 0:
        return e_range - lowest  # même pleine, la batterie ne suffit pas
    for _ in range(40):
        mid = (lo + hi) / 2
        lowest, _ = _simulate(steps, idx, mid, e_range, profitable, s, b, step_h)
        if lowest >= 0:
            hi = mid
        else:
            lo = mid
    return hi


# ---------------------------------------------------------------- plan
def compute_plan(
    steps: list[Step],
    battery: Battery,
    settings: Settings,
    override: Override | None = None,
) -> Plan:
    """Calcule le plan à partir de maintenant (steps[0] = pas en cours)."""
    if not steps or battery.capacity_kwh <= 0:
        return Plan(PLAN_MISSING_DATA, REASON_MISSING_DATA)
    step_h = (
        (steps[1].start - steps[0].start).total_seconds() / 3600 if len(steps) > 1 else 0.25
    )
    s, b = settings, battery
    e_range = b.range_kwh
    eta = math.sqrt(min(max(s.efficiency, 0.3), 1.0))

    win = find_window(steps)
    if win is None:
        plan = Plan(PLAN_NOTHING_TO_COVER, REASON_NO_OFF_PEAK)
        plan.soc_min, plan.soc_max = b.soc_min, b.soc_max
        plan.reserve_soc = s.reserve_soc
        plan.steps = _modes_without_window(steps, b, s, step_h)
        return plan
    ws, we = win
    cs, ce = cover_range(steps, we)

    hc_prices = [steps[k].price for k in range(ws, we) if steps[k].price is not None]
    price_hc = sum(hc_prices) / len(hc_prices) if hc_prices else None
    if price_hc is None:
        return Plan(PLAN_MISSING_DATA, REASON_MISSING_DATA)
    cost = charge_cost(price_hc, s)

    # worth[k] : heure pleine qui vaut d'être couverte par une charge réseau.
    worth = [False] * len(steps)
    for k, st in enumerate(steps):
        if not st.off_peak and st.price is not None:
            worth[k] = st.price - cost > s.gain_threshold
    # La batterie rend ce qu'elle contient à toutes les heures pleines.
    any_peak = [not st.off_peak for st in steps]

    plan = Plan(PLAN_IDLE, REASON_ENOUGH_ENERGY)
    plan.soc_min, plan.soc_max = b.soc_min, b.soc_max
    plan.reserve_soc = s.reserve_soc
    gaps = [steps[k].price - cost for k in range(cs, ce) if steps[k].price is not None and not steps[k].off_peak]
    plan.price_gap = round(max(gaps), 4) if gaps else None
    plan.window_start = steps[ws].start
    plan.window_end = steps[we - 1].start + timedelta(hours=step_h)
    plan.cover_end = steps[ce - 1].start + timedelta(hours=step_h) if ce > cs else plan.window_end
    plan.consumption_kwh = sum(steps[k].consumption_kwh for k in range(cs, ce))
    plan.solar_kwh = sum(steps[k].solar_kwh for k in range(cs, ce))

    # Énergie en batterie au début de la fenêtre (ce soir elle sert encore).
    hold = s.red_hold if s.red_hold is not None and len(s.red_hold) == len(steps) else None
    _, e_ws = _simulate(steps, range(0, ws), b.energy_kwh, e_range, any_peak, s, b, step_h, hold)
    e_ws = max(0.0, e_ws)
    # Pendant la fenêtre, la batterie ne décharge pas mais stocke le solaire.
    no_discharge = [False] * len(steps)
    _, e_we_free = _simulate(steps, range(ws, we), e_ws, e_range, no_discharge, s, b, step_h)

    if cs == ce:
        plan.state, plan.reason = PLAN_NOTHING_TO_COVER, REASON_NO_PEAK_HOURS
    elif not any(worth[cs:ce]):
        plan.state, plan.reason = PLAN_NOT_PROFITABLE, REASON_GAIN_TOO_LOW
    plan.peak_need_kwh = sum(
        max(0.0, steps[k].consumption_kwh - steps[k].solar_kwh) * (1 + s.safety_margin)
        for k in range(cs, ce)
        if worth[k]
    )

    needed = 0.0
    if plan.state == PLAN_IDLE:
        needed = _needed_start_energy(steps, range(cs, ce), e_range, worth, s, b, step_h)
        if needed > e_range + 1e-6:
            # Capacité insuffisante : on garde l'énergie pour les heures les plus
            # chères en retirant les moins chères jusqu'à ce que ça tienne.
            plan.capacity_short = True
            order = sorted((k for k in range(cs, ce) if worth[k]), key=lambda k: steps[k].price)
            for k in order:
                worth[k] = False
                needed = _needed_start_energy(steps, range(cs, ce), e_range, worth, s, b, step_h)
                if needed <= e_range + 1e-6:
                    break
            needed = min(needed, e_range)

    e_grid_cap = max(0.0, b.capacity_kwh * (b.grid_cap - b.soc_min) / 100)
    to_store = max(0.0, min(needed - e_we_free, e_range - e_ws, e_grid_cap - e_ws))
    # v1.6.0 : sous la réserve, on complète au réseau avant la fin des heures creuses, soleil
    # prévu d'ici là déduit, même si la recharge n'est pas rentable
    reason = None
    if override is None and s.reserve_soc is not None:
        gap = min(_reserve_kwh(b, s) - e_we_free, e_grid_cap - e_ws)
        if gap >= (0.0 if s.reserve_charging else RESERVE_GAP * b.capacity_kwh) and gap > to_store:
            to_store, reason = gap, REASON_RESERVE
    if override is not None:
        if override.mode == "idle":
            to_store = 0.0
            plan.reason = REASON_FORCED_IDLE
        elif override.mode == "charge":
            target = override.target_soc if override.target_soc is not None else b.grid_cap
            target = min(max(target, b.soc_min), b.grid_cap)
            e_target = b.capacity_kwh * (target - b.soc_min) / 100
            to_store = max(0.0, e_target - e_ws)
            plan.reason = REASON_FORCED_CHARGE
    # v1.6.0 : batterie sous son SOC minimum, remontée dès le début des heures creuses
    below = b.capacity_kwh * (b.soc_min - b.soc) / 100
    urgent = below > 1e-6 and e_ws <= 1e-6
    if urgent:
        below += BELOW_MIN_MARGIN * b.capacity_kwh
        if below >= to_store:
            to_store, reason = below, REASON_BELOW_MIN

    if to_store >= MIN_CHARGE_KWH or urgent:
        plan.state = PLAN_CHARGE
        if override is None:
            plan.reason = reason or (REASON_CAPACITY_SHORT if plan.capacity_short else REASON_CHARGE_NEEDED)
        plan.energy_to_charge_kwh = to_store
        plan.grid_energy_kwh = to_store / eta
        soc_ws = b.soc_min + e_ws / b.capacity_kwh * 100
        plan.target_soc = min(b.grid_cap, math.ceil(soc_ws + to_store / b.capacity_kwh * 100))
        if reason == REASON_BELOW_MIN:
            plan.target_soc = min(b.grid_cap, math.ceil(b.soc_min + BELOW_MIN_MARGIN * 100))
        _schedule_charge(plan, steps, ws, we, b, s, step_h)
        if urgent:
            plan.charge_start, plan.charge_power_w = steps[ws].start, None
    elif plan.state == PLAN_IDLE and override is None:
        plan.reason = REASON_SOLAR_COVERS if plan.peak_need_kwh < 0.05 else REASON_ENOUGH_ENERGY
    if override is not None and plan.state != PLAN_CHARGE:
        plan.state = PLAN_IDLE

    plan.power_alert = any(
        steps[k].consumption_kwh / step_h * 1000 + steps[k].loads_w > s.import_limit_w
        for k in range(ws, we)
    )
    # Une charge rentable est gardée pour les heures qui la valent ; la réserve voulue, elle,
    # sert à toutes les heures pleines (v1.6.0)
    topup = plan.reason in (REASON_RESERVE, REASON_BELOW_MIN)
    reserve = (plan.state == PLAN_CHARGE and not topup) or plan.capacity_short
    # P1 : nuit sur batterie, seulement sans charge réseau prévue et sans consigne imposée
    floors = None
    if s.night_on_battery and override is None and plan.state != PLAN_CHARGE:
        floors = night_floors(steps, s, e_range, b.max_discharge_w)
        # N1 (v1.4.9) : seulement ce que le soleil ferait déborder
        base = _build_steps(plan, steps, worth, reserve, (cs, ce), ws, we, b, s, step_h, None, hold)
        floors = [
            None if f is None else max(f, r or 0.0, _reserve_kwh(b, s))
            for f, r in zip(floors, solar_room_floors(base, b, s))
        ]
        plan.next_peak_need_kwh = peak_need(steps, cs, s, e_range, b.max_discharge_w)
        if floors[ws] is not None:
            plan.night_floor_soc = round(b.soc_min + floors[ws] / b.capacity_kwh * 100, 1)
    plan.steps = _build_steps(plan, steps, worth, reserve, (cs, ce), ws, we, b, s, step_h, floors, hold)
    if floors is not None:
        active = any(sp.mode == MODE_SMART and sp.floor_soc is not None for sp in plan.steps)
        plan.night_on_battery = "active" if active else "kept"
        plan.next_peak_overflow_kwh = round(sum(sp.overflow_kwh for sp in plan.steps[cs:ce]), 2)
    # v1.4.4 : le gain est celui de la RECHARGE, comparé au même plan sans elle
    if plan.state == PLAN_CHARGE:
        without = replace(plan, state=PLAN_IDLE, target_soc=None, charge_start=None)
        base = _build_steps(without, steps, worth, reserve, (cs, ce), ws, we, b, s, step_h, None, hold)
        plan.forecast_gain_eur = _forecast_gain(plan, base, price_hc, s, b)
    return plan


def spread_power_w(energy_kwh: float, hours: float, max_w: float) -> float:
    """C8 : puissance lissée (énergie ÷ temps × 1,25), entre 600 W et la puissance des batteries."""
    if hours <= 0:
        return max_w
    return max(min(SPREAD_MIN_W, max_w), min(max_w, energy_kwh / hours * 1000 * SPREAD_FACTOR))


def _schedule_spread(plan: Plan, steps, ws, we, b: Battery, s: Settings, step_h: float) -> bool:
    """C8 : charge étalée de la dernière nuit (au plus 7 h avant la fin) jusqu'à l'avance réglée.

    Retourne False si la charge ne tient pas, même à pleine puissance : on garde alors le
    placement « le plus tard possible », qui sait prendre la marge et le signaler."""
    advance_steps = int(round(s.finish_advance_min / 60 / step_h))
    last = max(ws + 1, we - advance_steps)
    start = max(ws, we - int(round(LAST_NIGHT_H / step_h)))
    if start >= last:
        return False

    def avail(k: int) -> float:
        st = steps[k]
        base_w = st.consumption_kwh / step_h * 1000
        return max(0.0, min(_grid_w(b, s), s.import_limit_w - base_w - st.loads_w))

    def fits(power_w: float) -> datetime | None:
        remaining = plan.grid_energy_kwh
        for k in range(start, last):
            remaining -= min(power_w, avail(k)) / 1000 * step_h
            if remaining <= 1e-6:
                return steps[k].start + timedelta(hours=step_h)
        return None

    power = spread_power_w(plan.grid_energy_kwh, (last - start) * step_h, _grid_w(b, s))
    end = fits(power)
    if end is None:
        power = _grid_w(b, s)
        end = fits(power)
    if end is None:
        return False
    plan.charge_start = steps[start].start
    plan.charge_end = end
    plan.charge_power_w = round(power)
    return True


def _schedule_charge(plan: Plan, steps, ws, we, b: Battery, s: Settings, step_h: float) -> None:
    """Place la charge le plus tard possible, en finissant avant la fin des HC (ou étalée, C8)."""
    if s.charge_timing == CHARGE_SPREAD and _schedule_spread(plan, steps, ws, we, b, s, step_h):
        return
    advance_steps = int(round(s.finish_advance_min / 60 / step_h))
    last = max(ws, we - advance_steps)  # premier pas exclu
    remaining = plan.grid_energy_kwh
    k = last
    while remaining > 1e-6 and k > ws:
        k -= 1
        st = steps[k]
        base_w = st.consumption_kwh / step_h * 1000
        avail_w = max(0.0, min(_grid_w(b, s), s.import_limit_w - base_w - st.loads_w))
        remaining -= avail_w / 1000 * step_h
    if remaining > 1e-6:
        # Pas assez de temps avant l'avance demandée : on prend aussi la marge.
        k2 = last
        while remaining > 1e-6 and k2 < we:
            st = steps[k2]
            base_w = st.consumption_kwh / step_h * 1000
            avail_w = max(0.0, min(_grid_w(b, s), s.import_limit_w - base_w - st.loads_w))
            remaining -= avail_w / 1000 * step_h
            k2 += 1
        plan.may_not_finish = remaining > 1e-6
        plan.charge_end = steps[min(k2, len(steps)) - 1].start + timedelta(hours=step_h)
    else:
        plan.charge_end = steps[last - 1].start + timedelta(hours=step_h)
    plan.charge_start = steps[k].start


def _build_steps(plan, steps, worth, reserve, cover, ws, we, b, s, step_h, floors=None, hold=None) -> list[StepPlan]:
    eta = math.sqrt(min(max(s.efficiency, 0.3), 1.0))
    e_range = b.range_kwh
    # Énergie au-dessus du SOC minimum ; négative si la batterie est déjà en dessous
    # (réserve relevée) : elle ne décharge alors plus, mais peut encore stocker.
    e = min(b.capacity_kwh * (b.soc - b.soc_min) / 100, e_range)
    target_e = (
        b.capacity_kwh * (plan.target_soc - b.soc_min) / 100
        if plan.target_soc is not None
        else None
    )
    out: list[StepPlan] = []
    for k, st in enumerate(steps):
        net = st.consumption_kwh - st.solar_kwh
        charge = 0.0
        if ws <= k < we:
            if (
                plan.state == PLAN_CHARGE
                and plan.charge_start is not None
                and st.start >= plan.charge_start
            ):
                mode = MODE_GRID_CHARGE
                if target_e is not None and e < target_e:
                    base_w = st.consumption_kwh / step_h * 1000
                    avail_w = max(0.0, min(_grid_w(b, s), s.import_limit_w - base_w - st.loads_w))
                    if plan.charge_power_w is not None:  # C8 : puissance lissée
                        avail_w = min(avail_w, plan.charge_power_w)
                    charge = min(avail_w / 1000 * step_h, (target_e - e) / eta)
            else:
                mode = MODE_SMART_CHARGE if st.solar_kwh > SOLAR_MIN_KWH else MODE_OFF
        elif st.off_peak:
            mode = MODE_SMART_CHARGE if st.solar_kwh > SOLAR_MIN_KWH else MODE_OFF
        elif reserve and cover[0] <= k < cover[1] and not worth[k]:
            # Énergie réservée aux heures les plus chères de la période
            mode = MODE_SMART_CHARGE
        else:
            mode = MODE_SMART
        # P1 : en heures creuses sans charge, la batterie alimente la maison au-dessus du plancher
        # (jamais pendant une charge planifiée : ballon, voiture, gros consommateur)
        floor = (
            floors[k]
            if floors is not None and st.off_peak and mode != MODE_GRID_CHARGE and st.loads_w <= 0
            else None
        )
        if floor is not None and e > floor + 1e-6:
            mode = MODE_SMART
        # D4 (v1.4.8) : heures pleines avant un jour rouge, la batterie garde son énergie
        # (en heures creuses, seulement s'il y a déjà un plancher de nuit sur batterie)
        if hold is not None and hold[k] is not None and mode != MODE_GRID_CHARGE and (not st.off_peak or floor is not None):
            floor = hold[k] if floor is None else max(floor, hold[k])
        # SOC simulé
        if charge > 0:
            e = min(e + charge * eta, e_range)
        overflow = 0.0
        if net < 0 and mode != MODE_OFF:
            stored = min(-net, b.max_charge_w / 1000 * step_h) * eta
            room = max(0.0, e_range - e)
            if stored > room:
                overflow = (stored - room) / eta
            # v1.6.0 : au niveau maximum voulu, le surplus est laissé (ballon, vente) exprès :
            # ce n'est pas un débordement qui justifierait de vider la batterie la nuit
            e = max(e, min(e + stored, e_range, _level_kwh(st, b, s)))
        delivered = 0.0
        if net > 0 and mode == MODE_SMART:
            usable = e - floor if floor is not None else e
            out_kwh = min(net, b.max_discharge_w / 1000 * step_h, max(0.0, usable) * eta)
            e = e - out_kwh / eta
            delivered = out_kwh
        soc = b.soc_min + e / b.capacity_kwh * 100 if b.capacity_kwh else 0.0
        floor_soc = (
            round(b.soc_min + floor / b.capacity_kwh * 100, 1) if floor is not None and b.capacity_kwh else None
        )
        out.append(
            StepPlan(
                start=st.start,
                mode=mode,
                soc=round(soc, 1),
                price=st.price,
                consumption_kwh=st.consumption_kwh,
                solar_kwh=st.solar_kwh,
                charge_kwh=round(charge, 4),
                discharge_kwh=round(delivered, 4),
                overflow_kwh=round(overflow, 4),
                profitable=worth[k],
                off_peak=st.off_peak,
                floor_soc=floor_soc,
                energy_kwh=e,
            )
        )
    return out


def _modes_without_window(steps, b, s, step_h) -> list[StepPlan]:
    """Aucune heure creuse à l'horizon (offre Base) : on stocke le solaire et on le rend."""
    out = []
    # v1.6.0 : la réserve n'est jamais rachetée au réseau ; en dessous, le soleil seul la remplit
    floor = round(b.soc_min + _reserve_kwh(b, s) / b.capacity_kwh * 100, 1) if s.reserve_soc is not None else None
    for st in steps:
        mode = MODE_SMART
        out.append(
            StepPlan(
                st.start, mode, b.soc, st.price, st.consumption_kwh, st.solar_kwh, off_peak=st.off_peak,
                floor_soc=floor,
            )
        )
    return out


def _forecast_gain(plan: Plan, without: list[StepPlan], price_hc: float, s: Settings, b: Battery) -> float:
    """Gain estimé de la recharge, jusqu'à la fin de la période couverte : l'énergie que la
    batterie rend EN PLUS grâce à elle, au prix du moment, moins son coût réseau et l'usure.
    Ce qui reste en batterie à la fin (marge) évite une recharge plus tard : compté à ce prix."""
    gain = sum(
        (sp.discharge_kwh - base.discharge_kwh) * (sp.price - s.wear_eur_kwh)
        for sp, base in zip(plan.steps, without)
        if sp.price is not None and (plan.cover_end is None or sp.start < plan.cover_end)
    )
    gain -= sum(sp.charge_kwh for sp in plan.steps) * price_hc
    covered = [
        (sp.soc, base.soc)
        for sp, base in zip(plan.steps, without)
        if plan.cover_end is None or sp.start < plan.cover_end
    ]
    if covered:
        left = (covered[-1][0] - covered[-1][1]) / 100 * b.capacity_kwh
        gain += left * price_hc / math.sqrt(min(max(s.efficiency, 0.3), 1.0))
    return round(gain, 2)


# ---------------------------------------------------------------- charge complète choisie (v1.4.12)
@dataclass
class FullCharge:
    """Charge complète immédiate ou à la date choisie, telle que le plan la prévoit."""

    start: datetime
    end: datetime
    grid_kwh: float
    cost: float | None  # None : prix inconnus (date au-delà des prévisions)
    peak_kwh: float  # part achetée en heures pleines
    power_w: float


def _full_charge_w(st: Step, step_h: float, power_w: float, import_limit_w: float) -> float:
    base_w = st.consumption_kwh / step_h * 1000
    return max(0.0, min(power_w, import_limit_w - base_w - st.loads_w))


def full_charge_outlook(
    steps: list[Step], start: datetime, grid_kwh: float, power_w: float, import_limit_w: float
) -> FullCharge:
    """Fin, coût et part en heures pleines d'une charge de `grid_kwh` lancée à `start`.

    Au-delà des prévisions, la durée suit la puissance seule et le coût est inconnu."""
    step = _step_len(steps)
    step_h = step.total_seconds() / 3600
    left, cost, peak, end = max(0.0, grid_kwh), 0.0, 0.0, start
    known = True
    for st in steps:
        if left <= 1e-6:
            break
        if st.start + step <= start:
            continue
        begin = max(st.start, start)
        hours = (st.start + step - begin).total_seconds() / 3600
        w = _full_charge_w(st, step_h, power_w, import_limit_w)
        taken = min(left, w / 1000 * hours)
        if taken > 0:
            end = begin + timedelta(hours=taken / (w / 1000))
            if st.price is None:
                known = False
            else:
                cost += taken * st.price
            if not st.off_peak:
                peak += taken
        left -= taken
    if left > 1e-6:
        known = False
        horizon = steps[-1].start + step if steps else start
        end = max(start, horizon, end) + timedelta(hours=left / max(power_w, 1.0) * 1000)
    return FullCharge(start, end, round(grid_kwh, 2), round(cost, 2) if known else None, round(peak, 2), power_w)


def apply_full_charge(
    plan: Plan,
    steps: list[Step],
    battery: Battery,
    settings: Settings,
    start: datetime,
    power_w: float,
    running_now: bool = False,
    target_soc: float = 100.0,
) -> FullCharge:
    """Inscrit dans les pas du plan une charge à `target_soc` qui part à `start`, à `power_w`.

    running_now : la charge est déjà en cours (`start` = maintenant).
    Avant elle, rien ne change ; après, les modes prévus restent et le niveau est recalculé.
    La charge va jusqu'au bout, même en heures pleines : c'est l'utilisateur qui l'a choisie."""
    b, s = battery, settings
    cap = b.capacity_kwh
    eta = math.sqrt(min(max(s.efficiency, 0.3), 1.0))
    step = _step_len(steps)
    step_h = step.total_seconds() / 3600
    e_full = cap * (target_soc - b.soc_min) / 100
    e_user = cap * (b.soc_max - b.soc_min) / 100  # SOC max de l'utilisateur, rendu après la charge
    power = min(power_w, b.max_charge_w)
    e = cap * (b.soc - b.soc_min) / 100
    grid = 0.0
    running = done = False
    for k, (sp, st) in enumerate(zip(plan.steps, steps)):
        if not running and not done:
            if start >= st.start + step:
                e = sp.energy_kwh
                continue
            running = True
        net = st.consumption_kwh - st.solar_kwh
        charge = delivered = overflow = 0.0
        share = 1.0
        if running:
            if k == 0 or start > st.start:
                share = min(1.0, (st.start + step - max(start, st.start)).total_seconds() / 3600 / step_h)
            if share > 1 - 1e-6 or (running_now and k == 0):
                # Un départ au milieu d'un pas ne doit pas lancer la charge au début du pas
                sp.mode, sp.floor_soc = MODE_GRID_CHARGE, None
            charge = min(_full_charge_w(st, step_h, power, s.import_limit_w) / 1000 * step_h * share, max(0.0, e_full - e) / eta)
            e += charge * eta
            grid += charge
        elif sp.mode == MODE_GRID_CHARGE:
            target = b.soc_max if plan.target_soc is None else plan.target_soc
            charge = min(sp.charge_kwh, max(0.0, cap * (target - b.soc_min) / 100 - e) / eta)
            e += charge * eta
        if net < 0 and sp.mode != MODE_OFF:
            stored = min(-net, b.max_charge_w / 1000 * step_h) * eta
            # v1.6.0 : le soleil peut dépasser un niveau demandé plus bas que le SOC max
            room = max(0.0, (max(e_full, e_user) if running else e_user) - e)
            overflow = max(0.0, stored - room) / eta
            e += min(stored, room)
        elif net > 0 and sp.mode == MODE_SMART:
            floor = cap * (sp.floor_soc - b.soc_min) / 100 if sp.floor_soc is not None else 0.0
            delivered = min(net, b.max_discharge_w / 1000 * step_h, max(0.0, e - floor) * eta)
            e -= delivered / eta
        if running and e >= e_full - 1e-6:
            running, done = False, True
        sp.charge_kwh, sp.discharge_kwh, sp.overflow_kwh = round(charge, 4), round(delivered, 4), round(overflow, 4)
        sp.energy_kwh = e
        sp.soc = round(b.soc_min + e / cap * 100, 1) if cap else sp.soc
    if not done:
        # La charge commence ou finit au-delà des prévisions : énergie estimée au niveau connu
        grid += max(0.0, e_full - e) / eta
    return full_charge_outlook(steps, start, grid, power, s.import_limit_w)


# ---------------------------------------------------------------- SOC min / max (E2)
OVERFLOW_MIN_KWH = 0.2  # surplus solaire prévu au-delà duquel on passe le SOC max à 100 %


def daylight_overflow(plan: Plan, solar_min: float = SOLAR_MIN_KWH) -> float:
    """Surplus solaire prévu qui ne rentrera pas dans la batterie, sur la journée
    solaire en cours (ou la prochaine, s'il fait nuit)."""
    total = 0.0
    seen_sun = False
    for sp in plan.steps:
        sunny = sp.solar_kwh > solar_min
        if sunny:
            seen_sun = True
            total += sp.overflow_kwh
        elif seen_sun:
            break
    return round(total, 3)


def wants_full_charge(plan: Plan) -> bool:
    """Règle D5 : SOC max à 100 % quand le soleil remplira la batterie et qu'il
    resterait encore du surplus à injecter."""
    return daylight_overflow(plan) >= OVERFLOW_MIN_KWH


# ---------------------------------------------------------------- puissance
def import_limit_w(
    subscribed_kva: float, margin: float, three_phase: bool = False
) -> float:
    """Soutirage maximal autorisé pendant la charge (marge d'au moins 10 %)."""
    margin = max(0.10, margin)
    limit = subscribed_kva * 1000 * (1 - margin)
    if three_phase:
        limit /= 3
    return round(limit)
