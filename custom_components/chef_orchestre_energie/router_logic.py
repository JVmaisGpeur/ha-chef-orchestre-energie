"""Arbitrage entre batteries et routeur solaire F1ATB (N5, pur Python).

Une décision par minute et par routeur. Conventions de signe : puissance batterie
positive en charge, négative en décharge (comme ha-zendure-solarflow-local).
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime, timedelta

BATTERY_FIRST = "battery_first"
ROUTER_FIRST = "router_first"

SUSTAIN = timedelta(minutes=2)  # durée avant de déverrouiller ou de délester
RELEASE = timedelta(minutes=1)
UNLOCK_RATIO = 0.95  # charge ≥ 95 % de la puissance max…
RELOCK_RATIO = 0.80  # …reverrouillage sous 80 %
FULL_OPEN_RATIO = 0.95  # routeur « à pleine ouverture »
DISCHARGE_W = 50  # en dessous, la batterie est considérée au repos
ROUTED_W = 50
# v1.4.6 (C1) : hygiène du ballon
HYGIENE_MIN_C = 55.0  # minimum quotidien
HYGIENE_HOLD_MIN = 10  # tenu au moins 10 minutes
HYGIENE_WINDOW_H = 24
HYGIENE_SILENT_MIN = 30  # sonde muette depuis 30 min : hygiène inconnue, donc « à faire »
# v1.4.6 (C7) : soleil au-delà du plan
SPARE_MARGIN = 0.05  # marge des batteries : 5 % de leur besoin
SPARE_ON_KWH = 0.3  # ouverture au-dessus de 0,3 kWh d'avance…
SPARE_OFF_KWH = 0.0  # … fermeture dès que l'avance disparaît
SOLAR_STEP_MIN_KWH = 0.02

# Raisons affichées (carte, attributs)
R_LOCKED = "locked"  # verrouillé : batteries d'abord
R_ROUTING = "routing"  # routage solaire libre
R_SHED = "shed"  # délesté : les batteries chauffaient le ballon
R_ON_BLOCKED = "on_blocked"  # plage ON bloquée (ballon chaud ou soleil demain)
R_BOOST = "boost"  # plage ON : chauffe sur le réseau
R_HOT = "hot"  # ballon chaud
R_SHIFTED = "shifted"  # plage ON du routeur bloquée : la chauffe est déplacée
R_SHIFT_HEAT = "shift_heat"  # chauffe déplacée en cours (marche forcée du Chef)
R_SPARE = "spare"  # v1.4.6 (C7) : soleil au-delà du plan des batteries
R_SUN, R_SUN_WAIT = "forced_sun", "forced_sun_wait"  # v1.7.0 : « Chauffer l'eau » au surplus solaire seulement
R_HYGIENE = "hygiene"  # v1.4.6 (C1) : plage ON gardée pour l'hygiène du ballon


@dataclass
class RouterInputs:
    now: datetime
    priority: str
    routed_w: float | None
    load_w: float | None
    target_reached: bool
    on_slot: bool
    battery_w: float | None
    max_charge_w: float
    all_full: bool
    grid_export: bool
    soc: float | None
    summer_soc: float
    batteries_sun_ok: bool  # le soleil de demain suffit à recharger les batteries
    ballon_sun_ok: bool  # le soleil de demain suffit à chauffer le ballon
    force_heat: bool = False  # fenêtre de chauffe déplacée en cours, ballon à chauffer
    slot_shifted: bool = False  # la plage ON du routeur est remplacée par une fenêtre du Chef
    hygiene_due: bool = False  # v1.4.6 (C1) : minimum d'hygiène pas atteint depuis 24 h, ou inconnu
    spare_kwh: float | None = None  # v1.4.6 (C7) : avance des batteries sur le plan (None : pas de soleil)


@dataclass
class RouterDecision:
    lock: bool  # arrêt forcé à envoyer au routeur
    reason: str
    charge_ceiling_w: float | None = None  # plafond de charge des batteries (routeur d'abord)
    no_discharge: bool = False  # interdire la décharge (plage ON qui chauffe)
    force: bool = False  # marche forcée à envoyer au routeur (chauffe déplacée)
    solar: bool = False  # v1.7.0 : routage solaire seul à envoyer (jamais de rattrapage au réseau)


@dataclass
class RouterLogic:
    """État d'un routeur entre deux décisions (minuteries des seuils)."""

    locked: bool = True
    unlock_since: datetime | None = None
    shed: bool = False
    shed_since: datetime | None = None
    calm_since: datetime | None = None

    def step(self, i: RouterInputs) -> RouterDecision:
        bat = i.battery_w or 0.0
        routed = i.routed_w or 0.0

        # Chauffe déplacée par le Chef : marche forcée, les batteries ne la paient pas
        if i.force_heat:
            self.unlock_since = None
            return RouterDecision(False, R_SHIFT_HEAT, no_discharge=True, force=True)

        # Plage ON (rattrapage du routeur en heures creuses)
        if i.on_slot:
            self.unlock_since = None
            if i.slot_shifted:
                return RouterDecision(True, R_SHIFTED)
            # C9 (v1.4.7) : l'hygiène passe avant « ballon chaud », qui peut être tenu par une hystérésis
            if not i.hygiene_due and (i.target_reached or i.ballon_sun_ok):
                return RouterDecision(True, R_ON_BLOCKED)
            # C1 : jamais bloquée tant que l'hygiène n'est pas faite ; les batteries ne paient pas
            return RouterDecision(False, R_HYGIENE if i.ballon_sun_ok else R_BOOST, no_discharge=True)

        # Surveillance : les batteries ne doivent pas chauffer le ballon
        summer = i.soc is not None and i.soc >= i.summer_soc and i.batteries_sun_ok
        feeding = bat < -DISCHARGE_W and routed > ROUTED_W and not summer
        if feeding:
            self.calm_since = None
            self.shed_since = self.shed_since or i.now
            if i.now - self.shed_since >= SUSTAIN:
                self.shed = True
        else:
            self.shed_since = None
            if self.shed:
                self.calm_since = self.calm_since or i.now
                if i.now - self.calm_since >= RELEASE:
                    self.shed, self.calm_since = False, None

        if i.priority == ROUTER_FIRST:
            self.locked = False
            if self.shed:
                return RouterDecision(True, R_SHED)
            if i.target_reached:
                return RouterDecision(False, R_HOT)
            full_open = bool(i.load_w) and routed >= FULL_OPEN_RATIO * float(i.load_w)
            return RouterDecision(False, R_ROUTING, charge_ceiling_w=None if full_open else 0.0)

        # Batteries toujours d'abord ; au-delà du besoin du plan, le soleil peut aller au ballon (C7)
        spare_open = i.spare_kwh is not None and i.spare_kwh > SPARE_ON_KWH and i.grid_export
        spare_keep = i.spare_kwh is not None and i.spare_kwh > SPARE_OFF_KWH
        if self.locked:
            can_unlock = i.all_full or (bat >= UNLOCK_RATIO * i.max_charge_w and i.grid_export) or spare_open
            if can_unlock:
                self.unlock_since = self.unlock_since or i.now
                if i.now - self.unlock_since >= SUSTAIN:
                    self.locked, self.unlock_since = False, None
            else:
                self.unlock_since = None
        else:
            relock = bat < -DISCHARGE_W or (
                bat < RELOCK_RATIO * i.max_charge_w and not i.all_full and not spare_keep
            )
            if relock:
                self.locked = True
        if self.locked:
            return RouterDecision(True, R_LOCKED)
        if self.shed:
            return RouterDecision(True, R_SHED)
        if i.target_reached:
            return RouterDecision(False, R_HOT)
        return RouterDecision(False, R_SPARE if spare_keep and not i.all_full else R_ROUTING)


def solar_request(logic: RouterLogic, i: RouterInputs, battery_first: bool, refused: bool) -> RouterDecision:
    """v1.7.0 : « Chauffer l'eau » avec le surplus solaire seulement.

    Le ballon passe avant les batteries (sauf si elles sont demandées aussi, ou sous leur
    minimum), qui ne le chauffent jamais, même l'été. Une plage ON du routeur prendrait au
    réseau : elle est bloquée, sauf pour l'hygiène. `refused` : le ballon ne prend pas le
    surplus, qui retourne aux batteries."""
    if i.on_slot:
        if i.hygiene_due:
            return logic.step(i)
        return RouterDecision(True, R_SUN_WAIT)
    dec = logic.step(replace(
        i, priority=BATTERY_FIRST if battery_first else ROUTER_FIRST, force_heat=False, slot_shifted=False,
        target_reached=refused, batteries_sun_ok=False, spare_kwh=None,
    ))
    if dec.lock:
        return dec
    return RouterDecision(False, R_SUN, charge_ceiling_w=dec.charge_ceiling_w, solar=True)


def hygiene_due(
    temps: list[tuple[datetime, float]], now: datetime, min_c: float = HYGIENE_MIN_C,
    hold_min: int = HYGIENE_HOLD_MIN, step: timedelta = timedelta(minutes=5),
) -> bool:
    """C1 : vrai si la sonde n'a pas tenu `min_c` pendant `hold_min` minutes dans les 24 h,
    ou si elle ne répond plus (hygiène inconnue : on ne bloque pas la chauffe).

    `temps` : moyennes par tranche (début, °C), de 5 minutes par défaut."""
    recent = sorted((t, v) for t, v in temps if v is not None and now - t <= timedelta(hours=HYGIENE_WINDOW_H))
    if not recent or now - (recent[-1][0] + step) > timedelta(minutes=HYGIENE_SILENT_MIN):
        return True
    need = max(1, -(-hold_min * 60 // int(step.total_seconds())))
    run, prev = 0, None
    for t, v in recent:
        contiguous = prev is not None and t - prev <= step
        run = (run + 1 if contiguous else 1) if v >= min_c else 0
        if run >= need:
            return False
        prev = t
    return True


def window_passed(watched: datetime | None, current_end: datetime | None, now: datetime) -> tuple[bool, datetime | None]:
    """C6 : la fin des heures creuses surveillée est-elle passée ? Retourne (alerter, nouvelle fin).

    La fin surveillée est gardée à part : à 6 h, le plan recalculé montre déjà la nuit
    suivante, et la fin qui vient de passer serait sinon perdue."""
    fire = watched is not None and now >= watched
    nxt = None if fire else watched
    if current_end is not None and now < current_end:
        nxt = current_end
    return fire, nxt


def solar_spare(steps, now: datetime, capacity_kwh: float, soc_min: float, eta: float,
                margin: float = SPARE_MARGIN) -> float | None:
    """C7 : avance des batteries sur le plan du jour et du lendemain (kWh), None sans soleil.

    Énergie prévue en batterie à la fin du soleil (plan sans routeur), moins ce que la
    batterie doit fournir ensuite jusqu'à la fin des prochaines heures pleines (soirée, nuit,
    lendemain, soleil du lendemain compté), majoré de la marge."""
    i0 = next((k for k, sp in enumerate(steps) if sp.start <= now < sp.start + _len(steps)), None)
    if i0 is None or steps[i0].solar_kwh <= SOLAR_STEP_MIN_KWH:
        return None
    j = i0
    while j + 1 < len(steps) and steps[j + 1].solar_kwh > SOLAR_STEP_MIN_KWH:
        j += 1
    e_sun = max(0.0, (steps[j].soc - soc_min) / 100 * capacity_kwh)
    cumul = need = 0.0
    seen_off = seen_peak_after = False
    for sp in steps[j + 1 :]:
        if sp.off_peak:
            seen_off = True
            if seen_peak_after:
                break  # fin des heures pleines du lendemain
        elif seen_off:
            seen_peak_after = True
        net = sp.consumption_kwh - sp.solar_kwh
        cumul += net / eta if net > 0 else net * eta
        cumul = max(cumul, -capacity_kwh)
        need = max(need, cumul)
    return round(e_sun - need * (1 + margin), 3)


def _len(steps) -> timedelta:
    return steps[1].start - steps[0].start if len(steps) > 1 else timedelta(minutes=15)


# Prévision de la prochaine plage ON (commentaire de la carte)
OUTLOOK_HEAT = "heat"  # le Chef laissera le routeur chauffer
OUTLOOK_SUN = "sun"  # le Chef bloquera la plage : le soleil de demain suffit
OUTLOOK_HOT = "hot"  # pas de chauffe : ballon déjà chaud


def next_on_slot(
    slots: list | None, now: datetime, horizon: timedelta = timedelta(hours=24)
) -> tuple[datetime, datetime, float | None] | None:
    """Prochaine plage ON du planning du routeur, en cours ou à venir dans l'horizon.

    `slots` : attribut `slots` du capteur `planning` de ha-routeur-f1atb (minutes
    depuis minuit, `kind` off/on/route). Renvoie (début, fin, seuil de température)
    ; le seuil `t_below` ne compte que si la plage suit une sonde (`temp_channel` ≥ 0).
    """
    best = None
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    for day in (0, 1):
        base = midnight + timedelta(days=day)
        for s in slots or []:
            if not isinstance(s, dict) or s.get("kind") != "on":
                continue
            try:
                a, b = int(s["start_min"]), int(s["end_min"])
            except (KeyError, TypeError, ValueError):
                continue
            start = base + timedelta(minutes=a)
            end = base + timedelta(minutes=b if b > a else b + 1440)
            if end <= now or start > now + horizon:
                continue
            if best is None or start < best[0]:
                channel = s.get("temp_channel")
                t_below = s.get("t_below") if isinstance(channel, int) and channel >= 0 else None
                best = (start, end, float(t_below) if t_below is not None else None)
    return best


def merged_on_slot(
    slots: list | None, now: datetime, horizon: timedelta = timedelta(hours=24)
) -> tuple[datetime, datetime, float | None] | None:
    """C4 (v1.4.6) : prochaine plage ON, prolongée par celles qui la suivent sans interruption
    (23 h 01 → 24 h puis 0 h → 5 h 59 = une seule plage de 23 h 01 à 5 h 59)."""
    first = next_on_slot(slots, now, horizon)
    if first is None:
        return None
    start, end, t_below = first
    for _ in range(4):
        nxt = next_on_slot(slots, end, horizon)
        if nxt is None or nxt[0] > end + timedelta(minutes=2) or nxt[1] <= end:
            break
        end = nxt[1]
    return start, end, t_below


def on_slot_outlook(
    temperature: float | None, t_below: float | None, target_reached: bool, ballon_sun_ok: bool,
    hygiene_due: bool = False,
) -> str:
    """Ce que le Chef fera de la prochaine plage ON, avec les données d'aujourd'hui (même règle que `step`)."""
    if target_reached or (t_below is not None and temperature is not None and temperature >= t_below):
        return OUTLOOK_HOT
    if ballon_sun_ok and not hygiene_due:
        return OUTLOOK_SUN
    return OUTLOOK_HEAT


WHY_POWER = "power"  # la plage dépasserait la puissance souscrite
WHY_BATTERY = "battery"  # la plage tombait pendant la charge des batteries


@dataclass
class NightStep:
    """Un pas du plan de la nuit, vu par le placement de la chauffe."""

    start: datetime
    off_peak: bool
    busy_w: float  # consommation de base + gros consommateurs + charge réseau des batteries
    charging: bool  # charge réseau des batteries prévue sur ce pas


def choose_heat_window(
    night: list[NightStep],
    step: timedelta,
    slot_start: datetime,
    slot_end: datetime,
    router_w: float,
    limit_w: float,
    previous: datetime | None = None,
) -> tuple[datetime, datetime, str | None]:
    """Fenêtre de chauffe de même durée que la plage ON, dans les mêmes heures creuses.

    Critères, dans l'ordre : ne pas dépasser la puissance souscrite, ne pas tomber
    pendant la charge des batteries, garder la fenêtre déjà choisie (pas de va-et-vient),
    rester au plus près de la plage du routeur. Renvoie (début, fin, raison du
    déplacement) ; la plage du routeur est rendue telle quelle si elle convient.
    """
    length = slot_end - slot_start
    keep = (slot_start, slot_end, None)
    if length <= timedelta(0) or not night:
        return keep
    # Heures creuses qui contiennent le début de la plage
    k0 = next((k for k, n in enumerate(night) if n.start <= slot_start < n.start + step), None)
    if k0 is None or not night[k0].off_peak:
        return keep
    lo = k0
    while lo > 0 and night[lo - 1].off_peak:
        lo -= 1
    hi = k0
    while hi + 1 < len(night) and night[hi + 1].off_peak:
        hi += 1
    hc_end = night[hi].start + step

    def score(start: datetime) -> tuple[float, int]:
        end = start + length
        over, overlap = 0.0, 0
        for n in night[lo : hi + 1]:
            if n.start < end and n.start + step > start:
                over += max(0.0, n.busy_w + router_w - limit_w)
                overlap += n.charging
        return round(over), overlap

    candidates = {slot_start} | {
        night[k].start for k in range(lo, hi + 1) if night[k].start + length <= hc_end
    }
    if previous is not None and night[lo].start <= previous and previous + length <= hc_end:
        candidates.add(previous)
    best = min(
        candidates,
        key=lambda s: (*score(s), s != previous, abs((s - slot_start).total_seconds()), s),
    )
    if best == slot_start:
        return keep
    over, overlap = score(slot_start)
    why = WHY_POWER if over > 0 else (WHY_BATTERY if overlap else None)
    if why is None:
        return keep
    return best, best + length, why


def combine(decisions: list[RouterDecision], *, grid_charging: bool = False) -> tuple[float | None, bool]:
    """Plafond de charge et interdiction de décharge pour les batteries, tous routeurs confondus.

    Le plafond « routeur d'abord » ne vise que le surplus solaire : pendant une
    charge réseau (heures creuses, charge complète), il ne s'applique jamais.
    """
    ceilings = [] if grid_charging else [d.charge_ceiling_w for d in decisions if d.charge_ceiling_w is not None]
    return (min(ceilings) if ceilings else None), any(d.no_discharge for d in decisions)


def chef_alerts_hygiene(router_hygiene_state: str | None) -> bool:
    """C10 (v1.4.7) : le Chef n'alerte que si le routeur ne suit pas lui-même l'hygiène.

    F1ATB ≥ 1.2.0 publie `hygiene_due` (« on » / « off ») et envoie sa propre alerte, avec son
    propre minimum ; le Chef se tait alors pour éviter deux messages pour un même oubli."""
    return router_hygiene_state not in ("on", "off")
