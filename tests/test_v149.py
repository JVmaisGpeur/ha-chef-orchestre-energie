"""v1.4.9 : nuit sur batterie seulement pour faire de la place au soleil (N1),
apprentissage sans journées perdues (N2). Données inventées."""

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from conftest import consumption as C, forecast as F, planner as P

TZ = ZoneInfo("Europe/Paris")
STEP = timedelta(minutes=15)
HP = list(range(6, 22))
P1 = P.Settings(night_on_battery=True)


def build(start, hours, hc_hours, cons_kw=0.5, solar_kw=lambda t: 0.0):
    steps, t = [], start
    for _ in range(int(hours * 4)):
        off = hc_hours(t)
        steps.append(P.Step(start=t, consumption_kwh=cons_kw * 0.25, solar_kwh=solar_kw(t) * 0.25,
                            price=0.17 if off else 0.25, off_peak=off))
        t += STEP
    return steps


def weak_sun(t):  # journée d'hiver : environ 1,6 kWh
    return 0.4 if 10 <= t.hour < 14 else 0.0


def strong_sun(t):  # journée d'été : environ 30 kWh
    return 5.0 * (1 - abs(t.hour + t.minute / 60 - 13) / 6) if 7 <= t.hour < 19 else 0.0


def weekend_hc(t):  # vendredi 23 h → lundi 6 h en heures creuses, sinon 23 h – 6 h
    if t.weekday() in (5, 6):
        return True
    return t.hour >= 23 or t.hour < 6


# ------------------------------------------------------------------ N1
def test_week_end_d_hiver_la_batterie_garde_son_energie():
    # Samedi 8 h, batterie à 60 %, peu de soleil : tout le soleil rentre dans la batterie,
    # vider en heures creuses ferait racheter ce kWh plus tard (avant la 1.4.9 : vidée
    # jusqu'au besoin de lundi matin)
    start = datetime(2026, 12, 12, 8, 0, tzinfo=TZ)
    b = P.Battery(10, 60, 5, 100, 2400, 2400)
    plan = P.compute_plan(build(start, 48, weekend_hc, solar_kw=weak_sun), b, P1)
    assert plan.night_floor_soc is not None and plan.night_floor_soc >= 59.9
    hc = [sp for sp in plan.steps if sp.off_peak]
    assert hc and all(sp.discharge_kwh == 0 for sp in hc)
    assert plan.night_on_battery == "kept"


def test_ete_batterie_pleine_la_nuit_fait_la_place_du_soleil():
    start = datetime(2026, 6, 15, 20, 0, tzinfo=TZ)  # lundi soir
    steps = build(start, 36, lambda t: t.hour >= 23 or t.hour < 6, cons_kw=0.4, solar_kw=strong_sun)
    b = P.Battery(10, 95, 5, 100, 2400, 2400)
    plan = P.compute_plan(steps, b, P1)
    base = P.compute_plan(steps, b, P.Settings())
    night = sum(sp.discharge_kwh for sp in plan.steps if sp.off_peak)
    spill = sum(sp.overflow_kwh for sp in base.steps)
    assert plan.night_on_battery == "active" and night > 0
    eta = 0.88 ** 0.5
    # jamais plus que la place que le soleil remplira (énergie restituée ≤ débordement × η²)
    assert night <= spill * eta * eta + 1e-6
    # le soleil déborde moins qu'avant
    assert sum(sp.overflow_kwh for sp in plan.steps) < spill


def test_jamais_sous_l_ancien_plancher():
    start = datetime(2026, 6, 15, 20, 0, tzinfo=TZ)
    steps = build(start, 36, lambda t: t.hour >= 23 or t.hour < 6, cons_kw=0.4, solar_kw=strong_sun)
    b = P.Battery(10, 95, 5, 100, 2400, 2400)
    plan = P.compute_plan(steps, b, P1)
    old = P.night_floors(steps, P1, b.range_kwh, b.max_discharge_w)
    for k, sp in enumerate(plan.steps):
        if sp.floor_soc is not None and old[k] is not None:
            assert sp.floor_soc >= round(b.soc_min + old[k] / b.capacity_kwh * 100, 1) - 0.1


def _sp(off_peak, soc, overflow=0.0):  # batterie de 10 kWh, SOC min 0
    return P.StepPlan(datetime(2026, 6, 1, tzinfo=TZ), P.MODE_OFF, soc, 0.2, 0.1, 0.0,
                      overflow_kwh=overflow, off_peak=off_peak, energy_kwh=soc / 10)


def test_debordement_apres_une_batterie_vide_ne_compte_pas():
    b = P.Battery(10, 50, 0, 100, 2400, 2400)
    s = P.Settings(efficiency=1.0)
    # la batterie se vide (0 %) avant que le soleil ne déborde : la place faite ne sert à rien
    base = [_sp(True, 50), _sp(False, 0), _sp(False, 100, overflow=3.0)]
    assert P.solar_room_floors(base, b, s)[0] == 5.0
    # sans batterie vide entre les deux : on peut faire 3 kWh de place
    base = [_sp(True, 50), _sp(False, 40), _sp(False, 100, overflow=3.0)]
    assert P.solar_room_floors(base, b, s)[0] == 2.0
    assert P.solar_room_floors(base, b, s)[1] is None  # pas un pas d'heures creuses


# ------------------------------------------------------------------ N2a / N2b
def test_saut_de_compteur_ignore():
    t0 = datetime(2026, 12, 4, 10, 0, tzinfo=TZ)
    pts = [(t0, 100.0), (t0 + timedelta(hours=1), 101.0), (t0 + timedelta(hours=2), 7101.0),
           (t0 + timedelta(hours=3), 7102.5)]
    changes = dict(C.hourly_changes(pts))
    assert changes == {t0 + timedelta(hours=1): 1.0, t0 + timedelta(hours=3): 1.5}


def test_migration_v2_relit_les_journees_au_saut_et_recalcule_le_pic():
    bad = [0.0] * 24
    bad[11] = 6000.0
    bad[12] = 1.2
    v2 = {"version": 2, "peak_kwh": 6000.0, "days": {
        "2026-12-01": {"day": "2026-12-01", "need_prev": 3.0, "need_real": 2.5, "hp_hours": HP,
                       "solar_hours_raw": [0.9 if h == 12 else 0.0 for h in range(24)],
                       "solar_hours_real": [1.1 if h == 12 else 0.0 for h in range(24)], "closed": True},
        "2026-12-02": {"day": "2026-12-02", "need_prev": 3.0, "need_real": 900.0, "consumption_real": 6100.0,
                       "solar_real": 6001.2, "solar_hours_real": bad, "hp_hours": HP, "closed": True}}}
    j = F.Journal(v2)
    assert j.migrated[0] == "2->3"
    assert "2026-12-02" in j.rebuild and j.days["2026-12-02"].need_real is None
    assert j.days["2026-12-01"].need_real == 2.5  # journée saine : intacte
    assert j.peak_kwh == 1.1


# ------------------------------------------------------------------ N2c
def _closed(j, d, *, snow=False, raw=3.0, real=3.0, need_prev=3.0, cons=0.3, announced=False):
    j.record_forecast(d, day_type="weekday", consumption=7.0, solar=raw, solar_raw=raw,
                      solar_hours_raw=[raw if h == 12 else 0.0 for h in range(24)], need=need_prev, hp_hours=HP)
    return j.close_day(d, consumption_hours=[cons] * 24, solar_hours=[real if h == 12 else 0.0 for h in range(24)],
                       snow=snow, announced=announced)


def test_neige_sans_effet_sur_les_panneaux():
    j = F.Journal()
    clear = _closed(j, date(2026, 12, 1), snow=True, raw=3.0, real=2.7)  # 90 % de la prévision
    covered = _closed(j, date(2026, 12, 2), snow=True, raw=3.0, real=0.6)
    assert clear.usable and not clear.snow_covered
    assert not covered.usable and covered.excluded_reason == "snow"


# ------------------------------------------------------------------ N2d
def test_je_cuisine_reste_comparable_sans_l_energie_annoncee():
    j = F.Journal()
    d = date(2026, 12, 1)
    j.record_forecast(d, day_type="weekday", consumption=7.0, solar=0.0, solar_raw=0.0,
                      solar_hours_raw=[0.0] * 24, need=4.0, hp_hours=HP)
    j.set_extra_real(d, 1.5)  # annonce ajoutée au plan pendant la journée
    rec = j.close_day(d, consumption_hours=[0.35] * 24, solar_hours=[0.0] * 24, announced=True)
    assert rec.usable
    assert abs(rec.need_error - (0.35 * len(HP) - 1.5 - 4.0)) < 1e-6
    # annonce annulée : l'énergie annoncée ne compte plus
    d2 = date(2026, 12, 2)
    j.record_forecast(d2, day_type="weekday", consumption=7.0, solar=0.0, solar_raw=0.0,
                      solar_hours_raw=[0.0] * 24, need=4.0, hp_hours=HP)
    j.set_extra_real(d2, 1.5)
    rec2 = j.close_day(d2, consumption_hours=[0.3] * 24, solar_hours=[0.0] * 24, announced=False)
    assert abs(rec2.need_error - (0.3 * len(HP) - 4.0)) < 1e-6


def test_je_cuisine_d_avant_la_149_reste_ecarte():
    j = F.Journal({"version": 3, "days": {"2026-11-25": {
        "day": "2026-11-25", "need_prev": 3.0, "need_real": 4.0, "hp_hours": HP, "announced": True, "closed": True}}})
    rec = j.days["2026-11-25"]
    assert not rec.usable and rec.excluded_reason == "announced"


# ------------------------------------------------------------------ N2e
def test_prevision_rejouee_avec_les_seules_donnees_d_avant():
    day = datetime(2026, 12, 10, 0, 0, tzinfo=TZ)
    samples = [(day - timedelta(hours=h), 0.5) for h in range(1, 24 * 8)]
    samples += [(day + timedelta(hours=h), 9.0) for h in range(24)]  # le jour même : jamais appris
    hours = C.replay_hours(samples, day, 4, 7.0)
    assert len(hours) == 24 and all(abs(v - 0.5) < 1e-9 for v in hours)


def test_journee_rejouee_redevient_comparable():
    j = F.Journal({"version": 3, "days": {"2026-12-01": {
        "day": "2026-12-01", "solar_prev": 2.0, "solar_raw": 1.0,
        "solar_hours_raw": [1.0 if h == 12 else 0.0 for h in range(24)],
        "hp_hours": HP, "need_real": 6.0, "consumption_real": 9.0, "closed": True},
        "2026-12-02": {"day": "2026-12-02", "hp_hours": HP, "need_real": 6.0, "closed": True}}})
    cands = j.replay_candidates()
    assert [r.day for r in cands] == ["2026-12-01"]  # sans prévision solaire : pas rejouable
    F.replay_need(cands[0], [0.4] * 24)
    rec = j.days["2026-12-01"]
    # soleil rejoué = brut × niveau du soir (2,0 ÷ 1,0) : 2 kWh à midi
    assert rec.replayed and abs(rec.need_prev - (0.4 * len(HP) - 0.4)) < 1e-6
    assert rec.usable
    assert F.Journal(j.dump()).days["2026-12-01"].replayed


# ------------------------------------------------------------------ N2f
def test_raisons_des_journees_ecartees():
    j = F.Journal()
    _closed(j, date(2026, 12, 1))
    _closed(j, date(2026, 12, 2), snow=True, real=0.3)
    j.record_forecast(date(2026, 12, 5), day_type="saturday", consumption=7.0, solar=1.0, solar_raw=1.0,
                      solar_hours_raw=[0.0] * 24, need=0.0, hp_hours=[])
    j.close_day(date(2026, 12, 5), consumption_hours=[0.3] * 24, solar_hours=[0.0] * 24)
    assert j.excluded(date(2026, 12, 8)) == {"snow": 1, "weekend": 1}
    assert F.confidence(j, date(2026, 12, 8)).days == 1
