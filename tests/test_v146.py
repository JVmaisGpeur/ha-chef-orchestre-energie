"""v1.4.6 : charge étalée (C8), hygiène du ballon (C1, C4), soleil au-delà du plan (C7)."""

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from conftest import planner as P
from conftest import router_logic as rl
from test_planner import bat, build

TZ = ZoneInfo("Europe/Paris")


def spread():
    return P.Settings(efficiency=0.88, charge_timing=P.CHARGE_SPREAD, import_limit_w=4500)


def charged(plan):
    return [sp for sp in plan.steps if sp.charge_kwh > 0]


# ------------------------------------------------------------------ C8 : charge étalée
def test_charge_etalee_des_le_debut_des_heures_creuses():
    # environ 4 kWh à charger en 6 h 30 : pas besoin de pleine puissance
    plan = P.compute_plan(build(), bat(cap=20, soc=50), spread())
    assert plan.state == P.PLAN_CHARGE
    steps = charged(plan)
    assert steps[0].start.hour == 23 and steps[0].start.minute == 0
    assert P.SPREAD_MIN_W <= plan.charge_power_w < 2400
    assert all(sp.charge_kwh * 4 * 1000 <= plan.charge_power_w + 1 for sp in steps)
    # finie avant la fin des heures creuses moins l'avance (30 min), avec du temps en réserve
    assert plan.charge_end <= plan.window_end - timedelta(minutes=30)
    assert not plan.may_not_finish
    # la même énergie que le placement « le plus tard possible »
    late = P.compute_plan(build(), bat(cap=20, soc=50), P.Settings(efficiency=0.88, import_limit_w=4500))
    assert plan.grid_energy_kwh == pytest.approx(late.grid_energy_kwh)
    assert charged(late)[0].start > steps[0].start


def test_puissance_lissee_bornee():
    assert P.spread_power_w(3.0, 6.0, 2400) == pytest.approx(625)
    assert P.spread_power_w(0.5, 6.0, 2400) == P.SPREAD_MIN_W  # jamais sous 600 W
    assert P.spread_power_w(30.0, 6.0, 2400) == 2400
    assert P.spread_power_w(1.0, 0.0, 2400) == 2400  # plus de temps : pleine puissance


def test_ballon_en_chauffe_la_charge_prend_le_reste():
    ballon = lambda t: 2100.0 if t.hour == 23 else 0.0  # noqa: E731
    plan = P.compute_plan(build(loads_w=ballon), bat(cap=20), spread())
    for sp, st in zip(plan.steps, build(loads_w=ballon)):
        if sp.charge_kwh > 0:
            total = st.consumption_kwh * 4000 + st.loads_w + sp.charge_kwh * 4000
            assert total <= 4500 + 1
    assert not plan.power_alert and not plan.may_not_finish


def test_trop_juste_pour_etaler_retour_au_plus_tard():
    """Charge impossible à étaler (limite très basse) : placement de la v1.4.5, signalé."""
    s = P.Settings(efficiency=0.88, charge_timing=P.CHARGE_SPREAD, import_limit_w=1200)
    plan = P.compute_plan(build(), bat(cap=20), s)
    assert plan.charge_power_w is None


def test_week_end_charge_la_derniere_nuit():
    friday = datetime(2026, 11, 27, 20, 0, tzinfo=TZ)
    hc = lambda t: t.weekday() >= 5 or t.hour >= 23 or t.hour < 6  # noqa: E731
    plan = P.compute_plan(build(start=friday, hours=84, hc_hours=hc), bat(cap=20), spread())
    first = charged(plan)[0].start
    assert first.weekday() == 6 and first.hour == 23  # dimanche 23 h, pas vendredi


def test_plus_tard_possible_inchange():
    plan = P.compute_plan(build(), bat(cap=20, soc=50), P.Settings(efficiency=0.88, import_limit_w=4500))
    assert plan.charge_power_w is None
    assert charged(plan)[0].start.hour >= 2


# ------------------------------------------------------------------ C1 : hygiène
T0 = datetime(2026, 12, 3, 3, 0, tzinfo=timezone.utc)


def inp(**kw):
    base = dict(
        now=T0, priority=rl.BATTERY_FIRST, routed_w=0, load_w=2100, target_reached=False, on_slot=True,
        battery_w=0, max_charge_w=2400, all_full=False, grid_export=False, soc=20, summer_soc=90,
        batteries_sun_ok=False, ballon_sun_ok=True,
    )
    base.update(kw)
    return rl.RouterInputs(**base)


def test_plage_on_jamais_bloquee_tant_que_l_hygiene_est_a_faire():
    assert rl.RouterLogic().step(inp(hygiene_due=False)).lock  # soleil demain, hygiène faite
    dec = rl.RouterLogic().step(inp(hygiene_due=True))
    assert not dec.lock and dec.no_discharge and dec.reason == rl.R_HYGIENE
    assert rl.RouterLogic().step(inp(hygiene_due=False, target_reached=True)).lock  # ballon chaud, hygiène faite
    assert rl.on_slot_outlook(40, 55, False, True, hygiene_due=True) == rl.OUTLOOK_HEAT
    assert rl.on_slot_outlook(40, 55, False, True, hygiene_due=False) == rl.OUTLOOK_SUN


def temps(start, values, step=5):
    return [(start + timedelta(minutes=step * k), v) for k, v in enumerate(values)]


def test_minimum_d_hygiene_tenu_10_minutes():
    now = datetime(2026, 12, 3, 6, 0, tzinfo=timezone.utc)
    nuit = now - timedelta(hours=7)
    assert not rl.hygiene_due(temps(nuit, [45, 52, 55.2, 55.6, 54] + [50] * 78), now)  # 2 × 5 min
    assert rl.hygiene_due(temps(nuit, [45, 52, 55.6, 54, 55.1] + [50] * 78), now)  # jamais 10 min
    # tenu il y a plus de 24 h : à refaire
    old = now - timedelta(hours=26)
    assert rl.hygiene_due(temps(old, [56] * 6) + temps(nuit, [48] * 84), now)
    # trou dans les relevés entre deux mesures : pas tenu
    assert rl.hygiene_due([(nuit, 56), (nuit + timedelta(minutes=30), 56)] + temps(nuit + timedelta(hours=1), [50] * 70), now)


def test_sonde_muette_hygiene_inconnue_donc_a_faire():
    now = datetime(2026, 12, 3, 6, 0, tzinfo=timezone.utc)
    assert rl.hygiene_due([], now)
    assert rl.hygiene_due(temps(now - timedelta(hours=5), [56] * 12), now)  # plus rien depuis 4 h


# ------------------------------------------------------------------ C4 : plages contiguës
def test_plages_on_qui_se_suivent_fusionnees():
    slots = [
        {"kind": "on", "start_min": 0, "end_min": 359, "temp_channel": 0, "t_below": 55},
        {"kind": "route", "start_min": 570, "end_min": 1110},
        {"kind": "on", "start_min": 1381, "end_min": 1440, "temp_channel": 0, "t_below": 55},
    ]
    now = datetime(2026, 12, 3, 20, 0, tzinfo=TZ)
    start, end, t_below = rl.merged_on_slot(slots, now)
    assert (start.hour, start.minute) == (23, 1) and (end.day, end.hour, end.minute) == (4, 5, 59)
    assert t_below == 55


# ------------------------------------------------------------------ C7 : soleil au-delà du plan
def day_plan(soc_at_sunset, evening_kw=0.3, tomorrow_kw=0.3, sun_tomorrow=0.0):
    """Plan à 12 h : soleil jusqu'à 16 h, soirée, nuit en heures creuses, lendemain."""
    out = []
    t = datetime(2026, 4, 2, 12, 0, tzinfo=TZ)
    for k in range(4 * 36):
        h = t.hour
        sun = 2.0 if (t.day == 2 and 12 <= h < 16) else (sun_tomorrow if 10 <= h < 16 else 0.0)
        off = h >= 23 or h < 6
        kw = evening_kw if t.day == 2 else tomorrow_kw
        out.append(P.StepPlan(t, P.MODE_SMART, soc_at_sunset if t.day == 2 else 10, 0.3, kw / 4, sun / 4, off_peak=off))
        t += timedelta(minutes=15)
    return out


def test_avance_sur_le_plan():
    now = datetime(2026, 4, 2, 13, 0, tzinfo=TZ)
    # batteries de 20 kWh à 90 % au coucher du soleil, besoin faible : avance positive
    big = rl.solar_spare(day_plan(90), now, 20, 5, 0.94)
    assert big is not None and big > 5
    # batteries basses : pas d'avance
    assert rl.solar_spare(day_plan(20, evening_kw=0.6, tomorrow_kw=0.6), now, 20, 5, 0.94) < 0
    # la nuit, pas de soleil : None
    assert rl.solar_spare(day_plan(90), now.replace(hour=20), 20, 5, 0.94) is None
    # la marge de 5 % compte
    a = rl.solar_spare(day_plan(50), now, 20, 5, 0.94, margin=0.0)
    b = rl.solar_spare(day_plan(50), now, 20, 5, 0.94)
    assert a > b


def day(**kw):
    base = dict(
        now=T0, priority=rl.BATTERY_FIRST, routed_w=0, load_w=2100, target_reached=False, on_slot=False,
        battery_w=1200, max_charge_w=2400, all_full=False, grid_export=True, soc=60, summer_soc=90,
        batteries_sun_ok=False, ballon_sun_ok=False,
    )
    base.update(kw)
    return rl.RouterInputs(**base)


def test_soleil_au_dela_du_plan_ouvre_puis_referme():
    lg = rl.RouterLogic()
    assert lg.step(day(spare_kwh=2.0)).lock
    assert lg.step(day(now=T0 + timedelta(minutes=2), spare_kwh=2.0)).lock is False  # 2 min tenues
    # le ballon prend du surplus, la batterie charge moins : reste ouvert tant qu'il y a de l'avance
    assert not lg.step(day(now=T0 + timedelta(minutes=3), battery_w=300, spare_kwh=0.4)).lock
    # nuage : plus d'avance, refermé
    assert lg.step(day(now=T0 + timedelta(minutes=4), battery_w=300, spare_kwh=-0.1)).lock
    # les batteries ne chauffent jamais le ballon
    lg2 = rl.RouterLogic()
    lg2.step(day(spare_kwh=2.0))
    lg2.step(day(now=T0 + timedelta(minutes=2), spare_kwh=2.0))
    assert lg2.step(day(now=T0 + timedelta(minutes=3), battery_w=-200, spare_kwh=2.0)).lock


def test_pas_d_avance_pas_d_ouverture():
    lg = rl.RouterLogic()
    for m in range(5):
        assert lg.step(day(now=T0 + timedelta(minutes=m), spare_kwh=-1.0)).lock
    lg = rl.RouterLogic()
    for m in range(5):  # avance, mais rien ne part au réseau
        assert lg.step(day(now=T0 + timedelta(minutes=m), spare_kwh=3.0, grid_export=False)).lock


def test_fin_des_heures_creuses_surveillee_meme_apres_le_recalcul():
    """C6 : à 6 h, le plan montre déjà la nuit suivante ; l'alerte part quand même, une fois."""
    six = datetime(2026, 12, 4, 6, 0, tzinfo=TZ)
    tomorrow = six + timedelta(days=1)
    fire, watched = rl.window_passed(None, six, six - timedelta(hours=3))
    assert not fire and watched == six
    fire, watched = rl.window_passed(watched, tomorrow, six + timedelta(seconds=30))  # plan déjà recalculé
    assert fire and watched == tomorrow
    fire, watched = rl.window_passed(watched, tomorrow, six + timedelta(minutes=1))
    assert not fire


# ------------------------------------------------------------------ neige : plus d'oscillation (vu le 3/12 sur la v1.4.5)
from conftest import snow as S  # noqa: E402

WEATHER_FIRST = [S.SRC_ANSWER, S.SRC_CAMERA, S.SRC_WEATHER, S.SRC_PRODUCTION, S.SRC_GROUND]


@pytest.mark.parametrize("order", [S.DEFAULT_ORDER, WEATHER_FIRST])
def test_neige_annoncee_pour_la_nuit_ne_bascule_plus_toutes_les_10_minutes(order):
    """13 h 29 : la météo annonce de la neige cette nuit, la production du jour est bonne.

    Avant : « annoncée » ↔ « fonte » à chaque passage, le plan basculait charge ↔ rien.
    """
    t = S.SnowTracker()
    afternoon = datetime(2026, 12, 3, 13, 29, tzinfo=TZ)
    states = []
    for k in range(6):
        i = S.SnowInputs(
            afternoon + timedelta(minutes=10 * k), temperature=1.0, production_recovered=True,
            weather_configured=True, snow_forecast=True, snow_coming=True,
        )
        states.append(t.evaluate(i, order)[0])
    assert len(set(states)) == 1 and states[0] == S.STATE_FORECAST


@pytest.mark.parametrize("order", [S.DEFAULT_ORDER, WEATHER_FIRST])
def test_neige_deja_tombee_et_fondue_ne_revient_pas_par_la_meteo(order):
    """Le matin : neige tombée cette nuit, rien d'autre annoncé, la production revient : fonte, et elle tient."""
    t = S.SnowTracker(state=S.STATE_FORECAST, source=S.SRC_WEATHER, since="2026-12-03")
    morning = datetime(2026, 12, 3, 11, 0, tzinfo=TZ)
    states = []
    for k in range(6):
        i = S.SnowInputs(
            morning + timedelta(minutes=10 * k), temperature=1.0, production_recovered=True,
            weather_configured=True, snow_forecast=True, snow_coming=False,
        )
        states.append(t.evaluate(i, order)[0])
    assert set(states) == {S.STATE_MELTING}
