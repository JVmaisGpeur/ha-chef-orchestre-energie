"""v1.4.5 : puissance des batteries (U4), usure dans la marge ; journées annoncées d'avant la 1.6.0."""

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from conftest import forecast as F
from conftest import planner as P

TZ = ZoneInfo("Europe/Paris")
DAY = date(2026, 12, 3)  # jeudi


def build(now, hours=36, conso=0.3, solar=0.0, hp=0.40, hc=0.15, off=lambda t: t.hour >= 23 or t.hour < 6):
    out = []
    for k in range(hours * 4):
        t = now + timedelta(minutes=15 * k)
        out.append(P.Step(t, conso / 4, (solar if 8 <= t.hour < 22 else 0) / 4, hp if not off(t) else hc, off(t)))
    return out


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
