"""v1.6.0 : réserve, niveau maximum, puissances (levels.py) et leur effet sur le plan."""

from dataclasses import replace
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from conftest import levels as L
from conftest import planner as P
from conftest import router_logic as R
from test_planner import bat, build, sunny

TZ = ZoneInfo("Europe/Paris")
at = lambda d, h, m=0, mois=11: datetime(2026, mois, d, h, m, tzinfo=TZ)
NON_RENTABLE = dict(hp=0.25, hc=0.21)
S = P.Settings(night_on_battery=True)


def hours(plan, off):
    return [sp for sp in plan.steps if sp.off_peak is off]


# ---------------------------------------------------------------- réserve en heures creuses
def test_sans_reserve_rien_ne_change():
    for soc in (20, 60, 90):
        a = P.compute_plan(build(**NON_RENTABLE), bat(soc=soc), S)
        assert a.reserve_soc is None and a.state != P.PLAN_CHARGE


def test_sous_la_reserve_complement_en_heures_creuses_seulement():
    plan = P.compute_plan(build(**NON_RENTABLE), bat(soc=20), replace(S, reserve_soc=50))
    assert (plan.state, plan.reason) == (P.PLAN_CHARGE, P.REASON_RESERVE)
    assert plan.target_soc == 50
    assert all(sp.off_peak for sp in plan.steps if sp.charge_kwh > 0)
    assert next(sp for sp in plan.steps if sp.start == plan.window_end).soc >= 48


def test_la_reserve_sert_en_heures_pleines():
    plan = P.compute_plan(build(**NON_RENTABLE), bat(soc=60), replace(S, reserve_soc=50))
    assert min(sp.soc for sp in hours(plan, False)) < 20
    assert all(sp.charge_kwh == 0 for sp in hours(plan, False))


def test_jamais_sous_la_reserve_en_heures_creuses():
    # Soleil abondant demain : sans réserve, la nuit viderait la batterie pour lui faire de la place
    steps = build(start=at(23, 23), solar_kw=sunny, cons_kw=0.5)
    libre = P.compute_plan(steps, bat(soc=95), S)
    tenu = P.compute_plan(steps, bat(soc=95), replace(S, reserve_soc=85))
    nuit = lambda plan: min(sp.soc for sp in plan.steps if sp.start < at(24, 6))
    assert nuit(libre) < 85 <= nuit(tenu) + 1e-6


def test_soleil_du_week_end_avant_le_reseau():
    # Samedi matin, heures creuses jusqu'à lundi 6 h : le soleil remplit, le réseau n'est pas sollicité
    steps = build(start=at(28, 6), hours=60, hc_hours=lambda t: t.weekday() >= 5 or t.hour < 6, solar_kw=sunny, cons_kw=0.3)
    plan = P.compute_plan(steps, bat(soc=30), replace(S, reserve_soc=50))
    assert plan.state != P.PLAN_CHARGE
    sans = P.compute_plan(
        build(start=at(28, 6), hours=60, hc_hours=lambda t: t.weekday() >= 5 or t.hour < 6, **NON_RENTABLE),
        bat(soc=30), replace(S, reserve_soc=50))
    assert sans.reason == P.REASON_RESERVE and sans.charge_start >= at(29, 20)  # la dernière nuit


def test_petit_manque_ignore_mais_charge_commencee_finie():
    steps = build(start=at(23, 23, 30), **NON_RENTABLE)
    presque = bat(soc=49)
    assert P.compute_plan(steps, presque, replace(S, reserve_soc=50)).state != P.PLAN_CHARGE
    suite = P.compute_plan(steps, presque, replace(S, reserve_soc=50, reserve_charging=True))
    assert (suite.state, suite.target_soc) == (P.PLAN_CHARGE, 50)


def test_reserve_ne_reduit_jamais_une_charge_rentable():
    libre = P.compute_plan(build(), bat(cap=20), S)
    tenu = P.compute_plan(build(), bat(cap=20), replace(S, reserve_soc=30))
    assert libre.reason == tenu.reason == P.REASON_CHARGE_NEEDED and libre.target_soc == tenu.target_soc


def test_consigne_imposee_passe_avant():
    plan = P.compute_plan(build(**NON_RENTABLE), bat(soc=20), replace(S, reserve_soc=50), P.Override("idle"))
    assert plan.state == P.PLAN_IDLE and all(sp.charge_kwh == 0 for sp in plan.steps)


def test_offre_sans_heures_creuses_jamais_de_reseau():
    steps = build(hc_hours=lambda t: False)
    plan = P.compute_plan(steps, bat(soc=40), replace(S, reserve_soc=50))
    assert {sp.mode for sp in plan.steps} == {P.MODE_SMART}
    assert all(sp.floor_soc == 50 and sp.charge_kwh == 0 for sp in plan.steps)
    assert all(sp.floor_soc is None for sp in P.compute_plan(steps, bat(soc=40), S).steps)


def test_tempo_reserve_et_jour_rouge():
    steps = build(start=at(25, 12), hours=48, hc_hours=lambda t: t.hour >= 22 or t.hour < 6)
    for st in steps:
        st.price = 0.13 if st.off_peak else (0.65 if st.start.day == 26 else 0.16)
    plan = P.compute_plan(steps, bat(soc=15, cap=20), replace(S, gain_threshold=0.05, reserve_soc=30))
    assert plan.reason == P.REASON_CHARGE_NEEDED and plan.target_soc > 30  # le besoin du jour rouge l'emporte
    assert all(sp.off_peak for sp in plan.steps if sp.charge_kwh > 0)


# ---------------------------------------------------------------- batterie sous son SOC minimum
def test_sous_le_soc_min_remontee_des_le_debut_des_heures_creuses():
    sous = bat(soc=7, soc_min=10)
    plan = P.compute_plan(build(**NON_RENTABLE), sous, S)  # même sans réserve
    assert (plan.state, plan.reason, plan.target_soc) == (P.PLAN_CHARGE, P.REASON_BELOW_MIN, 12)
    assert plan.charge_start == plan.window_start == at(23, 23)
    assert all(sp.off_peak for sp in plan.steps if sp.charge_kwh > 0)
    assert P.compute_plan(build(**NON_RENTABLE), bat(soc=10, soc_min=10), S).state != P.PLAN_CHARGE


# ---------------------------------------------------------------- niveau maximum
def test_niveau_maximum_arrete_le_soleil_jusqu_a_l_heure_prevue():
    steps = build(start=at(24, 8), solar_kw=sunny, cons_kw=0.3)
    b = bat(soc=50, cap=10)
    libre = P.compute_plan(steps, b, S)
    borne = P.compute_plan(steps, b, replace(S, level_max=70, level_max_until=at(24, 22, 55)))
    jour = lambda plan: max(sp.soc for sp in plan.steps if sp.start < at(24, 22, 45))
    assert jour(libre) > 95 and jour(borne) <= 70 + 1e-6
    deja = P.compute_plan(steps, bat(soc=80, cap=10), replace(S, level_max=70, level_max_until=at(24, 22, 55)))
    assert deja.steps[0].soc >= 79  # au-dessus : on n'y touche pas, elle ne se vide pas exprès


@pytest.mark.parametrize("now,starts,expected", [
    (at(24, 14), [at(24, 23)], at(24, 22, 55)),
    (at(24, 14), [at(24, 15), at(25, 1, 30)], at(25, 1, 25)),  # creuses de l'après-midi ignorées
    (at(24, 14), [], at(24, 22, 55)),  # offre Base, ou week-end tout en heures creuses
    (at(24, 23, 30), [at(25, 23)], at(25, 22, 55)),
    (at(25, 0, 30), [at(25, 1, 30)], at(25, 1, 25)),
    (at(25, 3), [at(25, 22)], at(25, 21, 55)),  # Tempo, 22 h
])
def test_heure_du_retour_a_100(now, starts, expected):
    assert L.evening_reset(now, starts) == expected


def test_retour_a_100_et_hysteresis():
    lv = L.Levels(level_max=70.0, level_max_until=at(24, 22, 55))
    assert not lv.expire(at(24, 22, 54)) and lv.expire(at(24, 22, 55)) and lv.level_max == 100
    assert not lv.expire(at(24, 23))
    assert L.level_reached(70, 70, False) and L.level_reached(68.5, 70, True)
    assert not L.level_reached(69, 70, False) and not L.level_reached(67.9, 70, True)
    assert not L.level_reached(100, 100, False) and not L.level_reached(None, 70, True)


def test_memoire():
    lv = L.Levels(True, 80.0, at(24, 22, 55), 300.0, None, None, 1200.0)
    assert L.Levels.load(lv.dump()) == lv
    assert L.Levels.load(None) == L.Levels()
    assert L.Levels.load({"level_max": 80, "level_max_until": "?", "charge_power_min": "x"}) == L.Levels()


@pytest.mark.parametrize("kva,tri,mesure,attendu", [
    (6, False, "total", 5700), (9, False, "total", 8500), (9, True, "total", None), (9, True, "phase", 2800),
    (None, False, "total", None), (15, False, "total", None),
])
def test_limite_du_contrat(kva, tri, mesure, attendu):
    value = L.contract_peak_w(kva, tri, mesure, 12000)
    assert value == attendu
    if value:  # au-dessus de la limite de charge au réseau : jamais de conflit avec elle
        assert value > P.import_limit_w(kva, 0.10, tri)


def test_puissances_ordonnees():
    assert L.ordered(None, 300) and L.ordered(300, None) and L.ordered(300, 800)
    assert not L.ordered(800, 800) and not L.ordered(900, 800)


# ---------------------------------------------------------------- charge demandée
def test_charge_demandee_jusqu_au_niveau_voulu():
    steps = build(start=at(24, 14), cons_kw=0.4)
    b = bat(soc=30, cap=10)
    plan = P.compute_plan(steps, b, S)
    out = P.apply_full_charge(plan, steps, b, S, at(24, 15), 1000, target_soc=60)
    assert out.start == at(24, 15) and out.grid_kwh == pytest.approx(3.7, abs=0.1)  # 26 % à 15 h → 60 %
    haut = max(sp.soc for sp in plan.steps if sp.start < at(24, 22))
    assert 58 <= haut <= 60.1
    assert out.peak_kwh == out.grid_kwh  # en journée : la carte peut prévenir
    assert timedelta(hours=2.5) < out.end - out.start < timedelta(hours=4)


# ---------------------------------------------------------------- routeur : surplus laissé au ballon
def test_niveau_atteint_le_surplus_va_au_ballon():
    base = dict(
        priority="battery_first", routed_w=0, load_w=2000, target_reached=False, on_slot=False, battery_w=0,
        max_charge_w=2400, grid_export=True, soc=70, summer_soc=95, batteries_sun_ok=False, ballon_sun_ok=False,
    )
    logic, t = R.RouterLogic(), at(24, 13)
    for k in range(20):
        dec = logic.step(R.RouterInputs(now=t + timedelta(minutes=k), all_full=True, **base))
    assert not dec.lock
    logic = R.RouterLogic()
    for k in range(20):
        dec = logic.step(R.RouterInputs(now=t + timedelta(minutes=k), all_full=False, **base))
    assert dec.lock
