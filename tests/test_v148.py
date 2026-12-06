"""v1.4.8 : diagnostics (D1), solaire mélangé (D3), jour rouge (D4), apprentissage (D5),
journal migré (D6), rendement provisoire (D7). Données inventées."""

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from conftest import _load, consumption as C, forecast as F, planner as P

T = _load("timeline")
D = _load("diagnostics")
TZ = ZoneInfo("Europe/Paris")
STEP = timedelta(minutes=15)
HP = list(range(6, 22))


# ------------------------------------------------------------------ D3 : solaire mélangé
def _solar_day(j, d, prev, real, *, snow=False, blend=None):
    j.record_forecast(d, day_type="weekday", consumption=10.0, solar=prev, solar_raw=prev,
                      solar_hours_raw=[0.0] * 24, need=5.0, hp_hours=HP, solar_blend=blend)
    hours = [0.0] * 24
    hours[12] = real
    j.close_day(d, consumption_hours=[0.4] * 24, solar_hours=hours, snow=snow)


def test_poids_en_apprentissage():
    j = F.Journal()
    for i in range(6):
        _solar_day(j, date(2026, 12, 1) + timedelta(days=i), 3.0, 2.0)
    b = F.blend_weight(j, date(2026, 12, 7))
    assert b.learning and b.weight == 0.5


def test_prevision_qui_fait_moins_bien_que_la_moyenne():
    """Réel stable autour de 3,1 kWh, prévision qui saute de 1 à 6 kWh : la moyenne gagne."""
    j = F.Journal()
    prevs = [1.0, 6.0, 1.5, 5.5, 1.0, 6.0, 1.2, 5.8, 1.0, 6.0, 1.4, 5.6, 1.0, 6.0, 1.1, 5.9, 1.0, 6.0]
    for i, p in enumerate(prevs):
        _solar_day(j, date(2026, 12, 1) + timedelta(days=i), p, 3.1 + (0.1 if i % 2 else -0.1))
    b = F.blend_weight(j, date(2026, 12, 1) + timedelta(days=len(prevs)))
    assert not b.learning and b.days == 14
    assert b.weight == F.BLEND_W_MIN  # jamais sous 0,3
    assert b.error_mean < b.error_forecast


def test_prevision_juste_garde_tout_son_poids():
    j = F.Journal()
    for i in range(18):
        real = 1.0 + (i % 5)
        _solar_day(j, date(2026, 12, 1) + timedelta(days=i), real, real)
    assert F.blend_weight(j, date(2026, 12, 19)).weight == 1.0


def test_moyenne_recente_sans_neige_ni_jour_ouvert():
    j = F.Journal()
    # v1.4.9 (N2c) : la neige n'écarte la journée que si la production a vraiment baissé
    for i, real in enumerate([2.0, 4.0, 0.5, 3.0]):
        _solar_day(j, date(2026, 12, 1) + timedelta(days=i), 3.0, real, snow=(real == 0.5))
    j.record_forecast(date(2026, 12, 5), day_type="weekday", consumption=10, solar=3, solar_raw=3,
                      solar_hours_raw=[0.0] * 24, need=5, hp_hours=HP)  # pas encore fermé
    assert F.recent_solar_mean(j, date(2026, 12, 6)) == 3.0  # (2 + 4 + 3) / 3, neige écartée
    assert F.recent_solar_mean(j, date(2026, 12, 3)) is None  # moins de 3 jours


def test_melange_et_lissage():
    assert F.blend(6.0, 2.0, 0.3) == 0.3 * 6.0 + 0.7 * 2.0
    assert F.blend(6.0, None, 0.3) == 6.0  # sans moyenne : la prévision
    # Un pic isolé (9,1 kWh) au milieu de lectures autour de 4 ne passe pas
    assert F.smoothed([3.9, 9.1, 4.4]) == 4.4
    assert F.smoothed([2.0, 3.9, 9.1, 4.4]) == 4.4  # 3 dernières lectures seulement
    assert F.smoothed([]) is None


def test_confiance_juge_la_valeur_melangee():
    j = F.Journal()
    for i in range(14):
        d = date(2026, 12, 1) + timedelta(days=i)
        j.record_forecast(d, day_type="weekday", consumption=10, solar=6.0, solar_raw=6.0,
                          solar_hours_raw=[0.0] * 24, need=5.0, hp_hours=HP, solar_blend=2.5)
        hours = [0.0] * 24
        hours[12] = 2.5
        per = 5.0 / len(HP)
        j.close_day(d, consumption_hours=[per if h in HP else 0.0 for h in range(24)], solar_hours=hours)
    c = F.confidence(j, date(2026, 12, 15))
    assert c.mean_solar_error == 0.0  # 2,5 utilisés pour 2,5 réels (la corrigée disait 6)


# ------------------------------------------------------------------ D4 : jour rouge
def test_couleurs_tempo_lues_et_tarifs_ancien():
    resp = {"couleurs_tempo": [{"date": "2026-12-07", "couleur": "rouge", "confirmee": False},
                               {"date": "2026-12-08", "couleur": None, "confirmee": False}]}
    days = T.parse_tempo_days(resp)
    assert days[date(2026, 12, 7)] == ("rouge", False) and days[date(2026, 12, 8)] == (None, False)
    assert T.parse_tempo_days({"segments": []}) == {}  # Tarifs < 1.4.0 : rien ne change


def test_rouge_dans_les_deux_jours_ouvres():
    red = {date(2026, 12, 7): ("rouge", False)}  # lundi
    assert T.next_red_day(date(2026, 12, 4), red) == (date(2026, 12, 7), False)  # vendredi → lundi
    assert T.next_red_day(date(2026, 12, 5), red) == (date(2026, 12, 7), False)  # samedi
    assert T.next_red_day(date(2026, 12, 3), red) == (date(2026, 12, 7), False)  # jeudi : vendredi, lundi
    assert T.next_red_day(date(2026, 12, 2), red) is None  # mercredi : 3 jours ouvrés
    assert T.next_red_day(date(2026, 12, 6), {date(2026, 12, 7): ("rouge", True)}) == (date(2026, 12, 7), True)
    assert T.next_red_day(date(2026, 12, 4), {date(2026, 12, 7): ("blanc", True)}) is None


def _steps(start, hours, solar=lambda t: 0.0, cons_kw=0.6):
    out, t = [], start
    for _ in range(hours * 4):
        off = t.hour >= 22 or t.hour < 6
        out.append(P.Step(t, cons_kw * 0.25, solar(t) * 0.25, 0.13 if off else 0.16, off))
        t += STEP
    return out


def test_plancher_reduit_par_le_soleil_a_venir():
    start = datetime(2026, 12, 4, 6, 0, tzinfo=TZ)
    steps = _steps(start, 12, solar=lambda t: 1.0 if 10 <= t.hour < 14 else 0.0)
    eligible = [not st.off_peak for st in steps]
    hold = P.red_hold_floors(steps, eligible, len(steps), 4.0, 0.81, 10.0)
    # Le matin, le soleil de midi rechargera : moins à garder ; après 14 h, les 4 kWh entiers
    assert hold[-1] == 4.0
    assert 0 < hold[0] < hold[-1]
    assert all(h is not None for h in hold)
    none = P.red_hold_floors(steps, [False] * len(steps), len(steps), 4.0, 0.81, 10.0)
    assert none == [None] * len(steps)


def test_batterie_gardee_avant_un_rouge_sans_charge_reseau():
    """Vendredi bleu à 16 h, rouge probable lundi : la batterie ne décharge pas
    sous la réserve en heures pleines, et le rouge probable ne déclenche aucune charge."""
    start = datetime(2026, 12, 4, 16, 0, tzinfo=TZ)
    steps = _steps(start, 30)
    battery = P.Battery(10.0, 85, 10, 100, 2400, 2400)
    s = P.Settings(efficiency=0.81, gain_threshold=0.05)
    free = P.compute_plan(steps, battery, s)
    keep = 4.0
    eligible = [not st.off_peak and st.start.date() < date(2026, 12, 7) for st in steps]
    s.red_hold = P.red_hold_floors(steps, eligible, len(steps), keep, s.efficiency, battery.range_kwh)
    held = P.compute_plan(steps, battery, s)
    assert held.state != P.PLAN_CHARGE and free.state != P.PLAN_CHARGE
    floor_soc = 10 + keep / 10.0 * 100
    hp = [sp for sp in held.steps if not sp.off_peak]
    assert min(sp.soc for sp in hp) >= floor_soc - 0.2
    assert min(sp.soc for sp in free.steps if not sp.off_peak) < floor_soc - 5
    assert all(sp.floor_soc is not None for sp in hp)  # le pilotage arrête la décharge au plancher
    assert sum(sp.discharge_kwh for sp in held.steps) < sum(sp.discharge_kwh for sp in free.steps)


# ------------------------------------------------------------------ D5 : apprentissage
def _samples(days, partial_hours=10, kwh=0.25):
    start = datetime(2026, 12, 1, 0, 0, tzinfo=TZ)
    out = []
    for h in range(days * 24 + partial_hours):
        out.append((start + timedelta(hours=h), kwh))
    return out


def test_trois_jours_complets_remplacent_la_valeur_saisie():
    p = C.ConsumptionProfile(daily_kwh_fallback=11.0)
    p.learn(_samples(4))
    assert p.days_of_data == 4  # la journée en cours (10 h) ne compte pas
    assert p.source == "early" and abs(p.early_daily - 6.0) < 1e-9
    assert abs(p.day_kwh(date(2026, 12, 6), TZ) - 6.0) < 1e-6  # plus 11 kWh saisis
    p2 = C.ConsumptionProfile(daily_kwh_fallback=11.0)
    p2.learn(_samples(2))
    assert p2.source == "entered" and abs(p2.day_kwh(date(2026, 12, 6), TZ) - 11.0) < 1e-6
    p3 = C.ConsumptionProfile(daily_kwh_fallback=11.0)
    p3.learn(_samples(8))
    assert p3.source == "learned"


# ------------------------------------------------------------------ D6 : journal migré
def test_migration_v1_reconstruit_le_reel():
    v1 = {"version": 1, "days": {"2026-11-20": {
        "day": "2026-11-20", "consumption_prev": 9.0, "need_prev": 5.0, "need_real": 4.0,
        "solar_real": 2.0, "solar_hours_real": [0.1] * 24, "solar_raw": 3.0, "hp_hours": HP, "closed": True}},
        "masks": {"11": [1.0] * 24}}
    j = F.Journal(v1)
    rec = j.days["2026-11-20"]
    assert j.migrated[:2] == ["1->2", "2->3"] and "2026-11-20" in j.rebuild
    assert rec.need_prev is None and rec.need_real is None and rec.solar_real == 2.0 and j.masks == {}
    assert F.Journal(j.dump()).rebuild == {"2026-11-20"}  # gardé jusqu'à la relecture
    per = 6.4 / len(HP)
    assert j.rebuild_day(date(2026, 11, 20), consumption_hours=[per if h in HP else 0.1 for h in range(24)],
                         solar_hours=[0.0] * 24)
    assert abs(rec.need_real - 6.4) < 1e-6 and not j.rebuild
    # Pas de statistiques pour ce jour : il attend
    j2 = F.Journal(v1)
    assert not j2.rebuild_day(date(2026, 11, 20), consumption_hours=None, solar_hours=None)
    assert "2026-11-20" in j2.rebuild


def test_journal_a_jour_rien_efface():
    v3 = {"version": F.JOURNAL_VERSION, "days": {"2026-11-20": {
        "day": "2026-11-20", "need_prev": 5.0, "need_real": 4.0, "hp_hours": HP, "closed": True}}}
    j = F.Journal(v3)
    assert not j.migrated and not j.rebuild and j.days["2026-11-20"].need_error == -1.0
    assert set(F.MIGRATIONS) == set(range(1, F.JOURNAL_VERSION))  # une fonction par version


# ------------------------------------------------------------------ D7 : rendement plus vite
def test_mesure_provisoire_des_un_cycle_et_demi():
    assert C.cycle_thresholds(10.0) == (15.0, 30.0)
    eta, prov = C.cycle_measure(15.0, 12.5, 0.5, 10.0)
    assert prov and eta == round(13.0 / 15.0, 3)
    assert C.cycle_measure(15.0, 10.0, 3.0, 10.0) == (None, False)  # stock trop changeant (20 %)
    assert C.cycle_measure(14.0, 11.0, 0.0, 10.0) == (None, False)  # pas encore 1,5 cycle
    eta, prov = C.cycle_measure(30.0, 25.0, 5.0, 10.0)  # 3 cycles : ordinaire, 25 % admis
    assert not prov and eta == 1.0
    assert C.cycle_thresholds(2.0) == (10.0, 10.0)  # petite batterie : plancher de 10 kWh


# ------------------------------------------------------------------ D1 : diagnostics
def test_diagnostics_masques():
    cfg = {"battery_device_id": "abc123", "solar_entry_ids": ["e1"], "profile": "balanced",
           "efficiency": 80, "notify_service": "notify.mobile_app_x", "three_phase": False,
           "loads": [{"name": "Ballon", "kind": "water_heater", "energy_sensor": "sensor.x", "power_w": 2000,
                      "battery_powered": False}]}
    r = D.redact(cfg)
    assert r["battery_device_id"] == D.REDACTED and r["solar_entry_ids"] == [D.REDACTED]
    assert r["notify_service"] == D.REDACTED and r["profile"] == "balanced" and r["efficiency"] == 80
    load = r["loads"][0]
    assert load["name"] == D.REDACTED and load["energy_sensor"] == D.REDACTED
    assert load["kind"] == "water_heater" and load["power_w"] == 2000 and load["battery_powered"] is False
    assert "abc123" not in str(r) and "mobile_app" not in str(r)
    assert D.jsonable({"t": datetime(2026, 12, 4, 6, 0, tzinfo=TZ), "s": {1}}) == {
        "t": "2026-12-04T06:00:00+01:00", "s": [1]}
