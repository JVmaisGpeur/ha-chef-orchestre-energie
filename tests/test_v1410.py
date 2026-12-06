"""v1.4.10 : plus de changement de mode inutile au plancher, heure manquante complétée.
Données inventées."""

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from conftest import consumption as C, forecast as F, planner as P

TZ = ZoneInfo("Europe/Paris")
STEP = timedelta(minutes=15)
P1 = P.Settings(night_on_battery=True)


def test_au_plancher_le_mode_ne_change_pas_a_chaque_quart_d_heure():
    # Dimanche tout en heures creuses, un peu de soleil, batterie de 17,3 kWh à 41,3 % :
    # tout le soleil rentre, la batterie ne doit rien rendre (avant : le SOC arrondi
    # faisait passer la batterie juste au-dessus du plancher, mode « smart » un quart
    # d'heure sur deux)
    start = datetime(2026, 12, 13, 11, 0, tzinfo=TZ)
    steps, t = [], start
    for _ in range(4 * 19):
        sun = 0.9 if 11 <= t.hour < 15 else 0.0
        steps.append(P.Step(start=t, consumption_kwh=0.55 * 0.25, solar_kwh=sun * 0.25, price=0.17,
                            off_peak=t.weekday() == 6 or t.hour < 6))
        t += STEP
    plan = P.compute_plan(steps, P.Battery(17.3, 41.3, 5, 100, 2400, 2400), P1)
    hc = [sp for sp in plan.steps if sp.off_peak]
    assert all(sp.discharge_kwh == 0 for sp in hc)
    assert all(sp.mode != P.MODE_SMART for sp in hc)


def test_heure_manquante_completee_par_ses_voisines():
    h = [None] * 24
    h[9], h[10], h[12], h[13] = 0.3, 0.6, 1.0, 0.8
    out = C.fill_missing_hours(h)
    assert out[11] == 0.8  # (0,6 + 1,0) ÷ 2
    assert out[0] == 0.0 and out[23] == 0.0  # sans voisines : 0
    assert C.fill_missing_hours([0.2] * 24) == [0.2] * 24
    edge = [None] + [0.4] * 23
    assert C.fill_missing_hours(edge)[0] == 0.4  # une seule voisine


def test_migration_v3_relit_les_journees_recentes():
    days = {}
    for i in range(50):
        d = (date(2026, 10, 20) + timedelta(days=i)).isoformat()
        days[d] = {"day": d, "need_prev": 3.0, "need_real": 2.5, "hp_hours": list(range(6, 22)), "closed": True}
    days["2026-12-08"] = {"day": "2026-12-08", "need_prev": 3.0}  # pas encore fermée
    j = F.Journal({"version": 3, "days": days})
    assert j.migrated == ["3->4"]
    # les 35 derniers jours fermés sont relus, rien n'est effacé en attendant
    assert len(j.rebuild) == 35 and "2026-12-08" not in j.rebuild and "2026-10-20" not in j.rebuild
    assert all(j.days[k].need_real == 2.5 for k in j.rebuild)
