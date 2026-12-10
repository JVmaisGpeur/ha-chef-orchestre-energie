"""v1.4.11 : charges de voiture connues du suivi de charge (valeurs inventées)."""

import copy
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from conftest import ev as E
from conftest import planner as P

TZ = ZoneInfo("Europe/Paris")
NOW = datetime(2026, 12, 2, 20, tzinfo=TZ)  # mercredi soir


def build(now=NOW, hours=36, conso=0.3, solar=0.0, hp=0.40, hc=0.15, off=lambda t: t.hour >= 23 or t.hour < 6):
    out = []
    for k in range(hours * 4):
        t = now + timedelta(minutes=15 * k)
        out.append(P.Step(t, conso / 4, (solar if 8 <= t.hour < 22 else 0) / 4, hp if not off(t) else hc, off(t)))
    return out


def plan(steps, margin=0.10, night=True, limit=9000.0, soc=10):
    b = P.Battery(20, soc, 5, 100, 2400, 2400, grid_soc_max=100)
    s = P.Settings(efficiency=0.88, gain_threshold=0.05, safety_margin=margin, night_on_battery=night, import_limit_w=limit)
    return P.compute_plan(steps, b, s)


def add(steps, charge, margin=0.10):
    watts = E.watts_by_step([charge], [s.start for s in steps], 0.25)
    applied = E.apply(steps, watts, margin, 2400, 0.25)
    for st, w in zip(steps, applied.loads_w):
        st.loads_w += w
    return applied


def at(h, m=0, days=0):
    return (NOW + timedelta(days=days)).replace(hour=h, minute=m)


# -------------------------------------------------------------- fenêtres
def test_fenetre_avec_duree_et_puissance():
    c = E.window("x", E.SCHEDULED, at(23), at(6, days=1), 3.5, 2000, 105)
    assert c.end == at(0, 45, days=1) and c.power_w == 2000 and not c.estimated


def test_fenetre_bornee_par_l_heure_de_fin():
    c = E.window("x", E.SCHEDULED, at(23), at(23, 30), 3.5, 2000, None)
    assert c.end == at(23, 30)


def test_fenetre_sans_puissance_apprise():
    c = E.window("x", E.SCHEDULED, at(23), None, 4.6, None, None)
    assert c.power_w == E.DEFAULT_POWER_W and c.end == at(1, days=1)
    # énergie et durée connues : la puissance s'en déduit
    c = E.window("x", E.SCHEDULED, at(23), None, 3.0, None, 90)
    assert c.power_w == 2000


def test_fenetre_inconnue():
    c = E.window("x", E.SCHEDULED, at(23), None, None, None, None)
    assert c.estimated and c.end == at(3, days=1)
    assert E.window("x", E.SCHEDULED, at(23), None, 0.0, 2000, None) is None


def test_capteur_du_suivi():
    attrs = {"end_time": at(6, days=1).isoformat(), "energy_kwh": 3.5, "duration_min": 105, "power_w": 2000, "target_soc": 80}
    c = E.from_scheduled("sensor.exemple_depart_programme", at(23).isoformat(), attrs, datetime.fromisoformat)
    assert c.start == at(23) and c.end == at(0, 45, days=1)
    assert E.from_scheduled("s", "unknown", {}, datetime.fromisoformat) is None
    # attributs absents (suivi 1.5.0 sans estimation) : rien ne casse
    c = E.from_scheduled("s", at(23).isoformat(), {"end_time": None}, datetime.fromisoformat)
    assert c.estimated


def test_puissance_par_pas():
    c = E.window("x", E.SCHEDULED, at(23, 10), None, 1.0, 2000, 30)
    w = E.watts_by_step([c], [at(23), at(23, 15), at(23, 30), at(23, 45)], 0.25)
    assert w == pytest.approx([2000 * 5 / 15, 2000, 2000 * 10 / 15, 0])


# -------------------------------------------------------------- ajout au plan
def test_heures_creuses_comptent_dans_le_soutirage_seulement():
    steps = build()
    ref = copy.deepcopy(steps)
    applied = add(steps, E.window("x", E.SCHEDULED, at(23), None, 3.0, 2000, 90))
    assert applied.battery_kwh == 0 and applied.grid_kwh == pytest.approx(3.0)
    assert [s.consumption_kwh for s in steps] == [s.consumption_kwh for s in ref]
    assert sum(1 for s in steps if s.loads_w == 2000) == 6


def test_heures_pleines_energie_reservee():
    steps = build()
    applied = add(steps, E.window("x", E.SCHEDULED, at(18, days=1), None, 2.0, 2000, 60))
    assert applied.battery_kwh == pytest.approx(2.0, abs=0.01) and applied.grid_kwh == pytest.approx(0, abs=0.01)
    soir = [s for s in steps if s.start >= at(18, days=1) and s.start < at(19, days=1)]
    # divisé par (1 + marge) : la marge redonne l'énergie connue
    assert sum(s.consumption_kwh for s in soir) * 1.10 == pytest.approx(0.3 * 1.10 + 2.0, abs=0.01)


def test_au_dela_de_la_puissance_des_batteries_le_reseau_complete():
    steps = build()
    applied = add(steps, E.window("x", E.SCHEDULED, at(18, days=1), None, 7.0, 7000, 60), margin=0.0)
    assert applied.battery_kwh == pytest.approx(2.4 - 0.3, abs=0.01)
    assert applied.grid_kwh == pytest.approx(7.0 - 2.1, abs=0.01)


def test_soleil_couvre_d_abord_la_voiture():
    steps = build(solar=2.0)
    applied = add(steps, E.window("x", E.SCHEDULED, at(12, days=1), None, 1.0, 1000, 60))
    assert applied.battery_kwh == 0 and applied.grid_kwh == 0


# -------------------------------------------------------------- effet sur le plan
def test_charge_programmee_en_heures_pleines_augmente_la_charge_de_nuit():
    base = plan(build(), night=False).grid_energy_kwh
    steps = build()
    add(steps, E.window("x", E.SCHEDULED, at(18, days=1), None, 2.0, 2000, 60))
    more = plan(steps, night=False)
    assert more.state == P.PLAN_CHARGE and more.grid_energy_kwh > base + 1.5


def test_nuit_sur_batterie_ne_vide_pas_la_batterie_dans_la_voiture():
    # batterie pleine, beaucoup de soleil demain : la nuit sur batterie déchargerait
    steps = build(solar=8.0)
    p = plan(steps, soc=95)
    nuit = [sp for sp in p.steps if sp.off_peak and at(23) <= sp.start < at(2, days=1)]
    assert any(sp.mode == P.MODE_SMART for sp in nuit)
    steps = build(solar=8.0)
    add(steps, E.window("x", E.SCHEDULED, at(23), None, 6.0, 2000, 180))
    p = plan(steps, soc=95)
    voiture = [sp for sp in p.steps if at(23) <= sp.start < at(2, days=1)]
    assert all(sp.mode != P.MODE_SMART for sp in voiture)


def test_recharge_des_batteries_sous_la_puissance_visee():
    steps = build(hours=36)
    add(steps, E.window("x", E.SCHEDULED, at(23), None, 14.0, 3000, 280))
    p = plan(steps, night=False, limit=3500)
    assert p.state == P.PLAN_CHARGE
    # batteries + voiture + maison ne dépassent jamais la puissance visée ; les batteries finissent après
    assert all(sp.charge_kwh * 4000 + st.loads_w + 300 <= 3500 + 1 for sp, st in zip(p.steps, steps))
    assert max(sp.charge_kwh for sp in p.steps if sp.start < at(3, days=1)) == pytest.approx(0.05)
