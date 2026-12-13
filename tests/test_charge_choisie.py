"""Charge complète à la date et à la puissance choisies (v1.4.12)."""

from datetime import datetime, timedelta, timezone

import pytest
from conftest import fullcharge as fc
from conftest import planner as pl

T0 = datetime(2026, 11, 2, 12, tzinfo=timezone.utc)
U = ["u1", "u2"]
H = timedelta(hours=1)


def suivi(jours=25):
    t = fc.FullChargeTracker()
    for u in U:
        t.start(u, T0 - timedelta(days=jours), estimated=False)
    return t


def decide(t, now, ready=True):
    return t.decide(U, now, threshold=20, auto_enabled=True, sunny=False, tonight_ok=True, ready=ready)


def test_reporter_suspend_la_charge_automatique():
    t = suivi()
    assert decide(t, T0)[0] == fc.ACTION_TONIGHT
    at = T0 + 3 * 24 * H
    t.set_request("scheduled", U, T0, {}, at)
    assert decide(t, T0)[0] == fc.ACTION_SCHEDULED
    assert decide(t, at - timedelta(minutes=1)) == (fc.ACTION_SCHEDULED, U, False)
    assert decide(t, at)[0] == fc.ACTION_NOW
    # partie, elle continue bien au-delà des 2 h, jusqu'à 100 % sur les deux batteries
    assert decide(t, at + 9 * H)[0] == fc.ACTION_NOW
    assert t.observe("u1", 100, at + 9 * H) is False
    assert decide(t, at + 9 * H) == (fc.ACTION_NOW, ["u2"], False)
    assert t.observe("u2", 100, at + 10 * H) is True
    assert (t.request, t.at, t.started) == ("auto", None, False)
    assert decide(t, at + 10 * H)[0] is None


def test_redemarrage_garde_la_date_et_la_charge_en_cours():
    t = suivi()
    at = T0 + 5 * H
    t.set_request("scheduled", U, T0, {}, at)
    t.power_w = 1200.0
    t = fc.FullChargeTracker(t.dump())
    assert (t.request, t.at, t.power_w) == ("scheduled", at, 1200.0)
    assert decide(t, at + H)[0] == fc.ACTION_NOW  # redémarrage pendant l'heure de départ : rattrapé
    t = fc.FullChargeTracker(t.dump())
    assert decide(t, at + 8 * H)[0] == fc.ACTION_NOW


def test_date_manquee_pas_de_depart_surprise():
    t = suivi()
    at = T0 + H
    t.set_request("scheduled", U, T0, {}, at)
    assert decide(t, at + H, ready=False)[0] == fc.ACTION_SCHEDULED
    assert decide(t, at + 3 * H)[0] == fc.ACTION_TONIGHT  # retour en automatique
    assert t.request == "auto" and t.missed


def test_plein_avant_la_date_garde_la_date():
    t = suivi()
    t.set_request("scheduled", U, T0, {}, T0 + 24 * H)
    assert not any([t.observe(u, 100, T0 + H) for u in U])
    assert decide(t, T0 + 2 * H)[0] == fc.ACTION_SCHEDULED


def test_date_passee_refusee_sans_rien_changer():
    t = suivi()
    t.set_request("tonight", U, T0, {"u1": 50, "u2": 50})
    for at in (None, T0 - H):
        with pytest.raises(ValueError):
            t.set_request("scheduled", U, T0, {}, at)
    assert t.request == "tonight"
    t.set_request("scheduled", U, T0, {}, T0 + H)
    t.set_request("auto", U, T0, {})
    assert t.at is None


# ---------------------------------------------------------------- plan
BAT = pl.Battery(10.0, 40.0, soc_min=10.0, soc_max=100.0, max_charge_w=2400.0, max_discharge_w=2400.0)
S = pl.Settings(efficiency=1.0, import_limit_w=9000.0)


def pas(n=96, start=T0, conso=0.1):
    """Heures creuses de 22 h à 6 h, à 0,10 € ; 0,20 € sinon."""
    out = []
    for k in range(n):
        t = start + timedelta(minutes=15 * k)
        hc = t.hour >= 22 or t.hour < 6
        out.append(pl.Step(t, conso, 0.0, 0.10 if hc else 0.20, hc))
    return out


def plan_de(steps, bat=BAT, s=S):
    return pl.compute_plan_with_reserve(steps, bat, s, None, None)


def test_charge_immediate_dans_le_plan():
    steps = pas()
    plan = plan_de(steps)
    full = pl.apply_full_charge(plan, steps, BAT, S, T0, 1200.0, running_now=True)
    assert full.grid_kwh == pytest.approx(6.0)  # de 40 à 100 % de 10 kWh
    assert full.end == T0 + 5 * H  # 6 kWh à 1,2 kW
    assert full.cost == pytest.approx(1.2) and full.peak_kwh == pytest.approx(6.0)
    assert all(sp.mode == pl.MODE_GRID_CHARGE for sp in plan.steps[:20])
    assert plan.steps[19].soc == 100 and plan.steps[20].mode != pl.MODE_GRID_CHARGE
    assert plan.steps[30].soc < 100  # la batterie sert ensuite normalement


def test_date_choisie_au_milieu_d_un_pas_ne_part_pas_en_avance():
    steps = pas()
    plan = plan_de(steps)
    avant = [(sp.mode, sp.soc) for sp in plan.steps]
    at = T0 + timedelta(hours=3, minutes=7)
    full = pl.apply_full_charge(plan, steps, BAT, S, at, 2400.0)
    assert [(sp.mode, sp.soc) for sp in plan.steps[:12]] == avant[:12]
    assert plan.steps[12].mode != pl.MODE_GRID_CHARGE  # 15:00, départ à 15:07
    assert plan.steps[13].mode == pl.MODE_GRID_CHARGE
    assert full.start == at and full.end > at


def test_soutirage_respecte():
    steps = pas(conso=0.5)  # la maison tire 2 kW
    s = pl.Settings(efficiency=1.0, import_limit_w=3000.0)
    plan = plan_de(steps, s=s)
    pl.apply_full_charge(plan, steps, BAT, s, T0, 2400.0)
    assert max(sp.charge_kwh for sp in plan.steps[:20]) == pytest.approx(0.25)  # 1 kW restant


def test_date_au_dela_des_previsions():
    steps = pas()
    plan = plan_de(steps)
    modes = [sp.mode for sp in plan.steps]
    at = T0 + timedelta(days=4)
    full = pl.apply_full_charge(plan, steps, BAT, S, at, 1000.0)
    assert [sp.mode for sp in plan.steps] == modes
    assert full.cost is None and full.grid_kwh > 0
    assert full.end == at + timedelta(hours=full.grid_kwh)


def test_puissance_choisie_pour_cette_nuit():
    steps = pas()
    charge = pl.Override("charge", 100.0)
    pleine = pl.compute_plan_with_reserve(steps, BAT, S, charge, None)
    douce = pl.compute_plan_with_reserve(steps, BAT, pl.replace(S, charge_cap_w=1500.0), charge, None)
    trop = pl.compute_plan_with_reserve(steps, BAT, pl.replace(S, charge_cap_w=500.0), charge, None)
    assert douce.charge_start < pleine.charge_start  # plus lente, elle part plus tôt
    assert not douce.may_not_finish and trop.may_not_finish
    assert max(sp.charge_kwh for sp in douce.steps) <= 1.5 / 4 + 1e-6


def test_date_dans_le_quart_d_heure_en_cours_ne_part_pas_en_avance():
    """Il est 12:01, départ choisi à 12:07 : le pas en cours garde son mode."""
    steps = pas()
    plan = plan_de(steps)
    pl.apply_full_charge(plan, steps, BAT, S, T0 + timedelta(minutes=7), 2400.0)
    assert plan.steps[0].mode != pl.MODE_GRID_CHARGE
    assert plan.steps[1].mode == pl.MODE_GRID_CHARGE
    # La même charge, déjà partie à 12:07 : le pas en cours la montre
    plan = plan_de(steps)
    pl.apply_full_charge(plan, steps, BAT, S, T0 + timedelta(minutes=7), 2400.0, running_now=True)
    assert plan.steps[0].mode == pl.MODE_GRID_CHARGE
