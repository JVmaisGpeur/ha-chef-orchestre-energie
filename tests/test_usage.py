"""v1.4.5 : « Je cuisine » (U2), puissance des batteries (U4), usure dans la marge."""

import copy
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from conftest import forecast as F
from conftest import planner as P
from conftest import usage as U

TZ = ZoneInfo("Europe/Paris")
DAY = date(2026, 12, 3)  # jeudi


def build(now, hours=36, conso=0.3, solar=0.0, hp=0.40, hc=0.15, off=lambda t: t.hour >= 23 or t.hour < 6):
    out = []
    for k in range(hours * 4):
        t = now + timedelta(minutes=15 * k)
        out.append(P.Step(t, conso / 4, (solar if 8 <= t.hour < 22 else 0) / 4, hp if not off(t) else hc, off(t)))
    return out


def put(steps, day, ann=None, learned=None, margin=0.10, power=2400):
    return U.apply(steps, [s.start for s in steps], day, ann or U.Announcement(), learned or U.Learned(), margin, power, 0.25)


def plan(steps, margin=0.10):
    b = P.Battery(20, 10, 5, 100, 2400, 2400, grid_soc_max=100)
    return P.compute_plan(steps, b, P.Settings(efficiency=0.88, gain_threshold=0.05, safety_margin=margin, night_on_battery=True))


def test_apprentissage_et_defaut():
    calm = [[0.3] * 5] * 20
    assert U.learn(calm + [[0.3, 1.8, 0.3, 0.3, 0.3]] * 4).kwh == U.DEFAULT_KWH  # 4 soirs chargés seulement
    got = U.learn(calm + [[0.3, 1.8, 0.3, 0.3, 0.3]] * 5)
    assert got.known and got.kwh == 1.5 and got.weights[19] == 1.5 and got.weights[18] == 0


def test_demain_soir_augmente_la_charge_puis_annulation():
    now = datetime(2026, 12, 2, 20, tzinfo=TZ)
    base = plan(build(now)).grid_energy_kwh
    steps = build(now)
    ev = put(steps, DAY)
    assert ev.state == U.PLANNED and ev.extra_kwh > 0
    more = plan(steps)
    assert more.state == P.PLAN_CHARGE and more.grid_energy_kwh > base + 0.8
    assert plan(build(now)).grid_energy_kwh == pytest.approx(base)  # annulé : le plan revient


def test_ce_soir_trop_tard_jamais_de_charge_au_prix_fort():
    now = datetime(2026, 12, 3, 17, tzinfo=TZ)
    steps = build(now)
    ev = put(steps, DAY)
    assert ev.state == U.TOO_LATE
    got = plan(steps)
    assert all(sp.off_peak for sp in got.steps if sp.mode == P.MODE_GRID_CHARGE or sp.charge_kwh > 0)


@pytest.mark.parametrize("margin", [0.0, 0.10, 0.5, 2.0])
def test_le_plus_grand_des_deux_jamais_la_somme(margin):
    now = datetime(2026, 12, 2, 20, tzinfo=TZ)
    steps = build(now)
    ref = copy.deepcopy(steps)
    ev = put(steps, DAY, U.Announcement(1.0), margin=margin, power=10000)
    soir = [k for k, s in enumerate(steps) if s.start.date() == DAY and 18 <= s.start.hour < 23]
    net = sum(ref[k].consumption_kwh for k in soir)
    total = sum(steps[k].consumption_kwh for k in soir) * (1 + margin)
    assert total == pytest.approx(net + max(1.0, margin * net), abs=0.01)
    assert ev.extra_kwh >= 0
    autres = [k for k in range(len(steps)) if k not in soir]
    assert all(steps[k] == ref[k] for k in autres)


def test_puissance_du_groupe():
    now = datetime(2026, 12, 2, 20, tzinfo=TZ)
    steps = build(now)
    ev = put(steps, DAY, U.Announcement(3.0, 4000), margin=0.0)
    assert ev.capped and ev.extra_kwh == pytest.approx(3.0 * 2400 / 4000, abs=0.01)
    # une seule heure, plus que les batteries ne peuvent fournir
    steps = build(now)
    ev = put(steps, DAY, U.Announcement(6.0), U.Learned(weights={19: 1.0}), margin=0.0)
    h19 = sum(s.consumption_kwh for s in steps if s.start.date() == DAY and s.start.hour == 19)
    assert ev.capped and h19 == pytest.approx(2.4)
    assert not put(build(now), DAY, margin=0.0).capped


def test_week_end_en_heures_creuses_rien_a_stocker():
    now = datetime(2026, 12, 4, 20, tzinfo=TZ)
    steps = build(now, off=lambda t: t.weekday() >= 5 or t.hour >= 23 or t.hour < 6)
    ev = put(steps, date(2026, 12, 5))
    assert ev.state == U.OFF_PEAK and ev.extra_kwh == 0
    assert put(steps, date(2026, 12, 1)).state == U.DONE


def test_soir_commence_part_restante():
    full = put(build(datetime(2026, 12, 3, 17, tzinfo=TZ)), DAY, U.Announcement(2.0), margin=0.0).extra_kwh
    half = put(build(datetime(2026, 12, 3, 20, 30, tzinfo=TZ)), DAY, U.Announcement(2.0), margin=0.0).extra_kwh
    assert full == pytest.approx(2.0) and half == pytest.approx(1.0)


def test_memoire_expiration_et_zero():
    u = U.Usages()
    u.announce(DAY, 2.5, 3000)
    u.announce(DAY + timedelta(days=1))
    v = U.Usages(u.dump())
    assert v.plans[DAY.isoformat()].kwh == 2.5 and v.plans[DAY.isoformat()].power_w == 3000
    assert v.plans[(DAY + timedelta(days=1)).isoformat()].kwh is None
    v.prune(DAY + timedelta(days=1))
    assert DAY.isoformat() not in v.plans and v.was_announced(DAY)  # exclue de l'apprentissage
    v.cancel(DAY + timedelta(days=1))
    assert not v.plans and not v.was_announced(DAY + timedelta(days=1))


def test_journee_annoncee_hors_de_la_marge():
    j = F.Journal()
    j.record_forecast(DAY, day_type="weekday", consumption=8, solar=1, solar_raw=1,
                      solar_hours_raw=[0.0] * 24, need=2, hp_hours=list(range(6, 23)))
    rec = j.close_day(DAY, consumption_hours=[0.4] * 24, solar_hours=None, announced=True)
    assert rec.closed and not rec.usable
    assert not F.Journal(j.dump()).days[DAY.isoformat()].usable


def test_usure_comptee_dans_la_part_couverte():
    sans = F.coverage(0.30638, 0.1729, 0.88, 0.0, False, "balanced")[0]
    avec = F.coverage(0.30638, 0.1729, 0.88, 0.0, False, "balanced", 0.0379)[0]
    assert round(sans * 100) == 82 and round(avec * 100) == 75


def test_plancher_p1_borne_par_la_puissance():
    now = datetime(2026, 12, 3, 6, tzinfo=TZ)
    steps = build(now, hours=17, conso=4.0)
    s = P.Settings(efficiency=1.0)
    assert P.peak_need(steps, 0, s, 1000, 2400) == pytest.approx(17 * 2.4)
    assert P.peak_need(steps, 0, s, 1000) == pytest.approx(17 * 4.0)
