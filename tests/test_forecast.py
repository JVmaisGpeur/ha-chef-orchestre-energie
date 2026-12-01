"""v1.4.2 : journal des prévisions (Q1), confiance (Q2), marge automatique (Q3), solaire (Q4)."""

from datetime import date, timedelta

import pytest

from conftest import forecast as F

HP = list(range(6, 23))


def _day(j, d, need_prev, need_real, *, cons=10.0, snow=False):
    """Une journée close : besoin prévu et réel (consommation répartie sur les heures pleines)."""
    j.record_forecast(d, day_type="weekday", consumption=cons, solar=0.0, solar_raw=0.0,
                      solar_hours_raw=[0.0] * 24, need=need_prev, hp_hours=HP)
    per = need_real / len(HP)
    hours = [per if h in HP else 0.0 for h in range(24)]
    j.close_day(d, consumption_hours=hours, solar_hours=[0.0] * 24, snow=snow)


def test_journal_garde_le_prevu_et_le_reel():
    j = F.Journal()
    d = date(2026, 11, 30)
    cons = [0.5] * 24
    sol = [0.0] * 8 + [1.0] * 8 + [0.0] * 8
    j.record_forecast(d, day_type="weekday", consumption=11.0, solar=4.0, solar_raw=2.7,
                      solar_hours_raw=[0.0] * 8 + [0.34] * 8 + [0.0] * 8, need=6.0, hp_hours=HP)
    rec = j.close_day(d, consumption_hours=cons, solar_hours=sol)
    assert rec.closed and rec.consumption_real == 12.0 and rec.solar_real == 8.0
    # heures pleines 6 h → 23 h : 17 h × 0,5 − soleil (8 h à 16 h couvre tout) = 9 h × 0,5
    assert rec.need_real == pytest.approx(4.5)
    assert rec.need_error == pytest.approx(-1.5)
    # repris tel quel au redémarrage
    j2 = F.Journal(j.dump())
    assert j2.days[d.isoformat()].need_real == pytest.approx(4.5)
    assert j2.days[d.isoformat()].solar_hours_raw[10] == 0.34


def test_journal_journee_incomplete_ou_neige():
    j = F.Journal()
    d = date(2026, 11, 30)
    j.record_forecast(d, day_type="weekday", consumption=10, solar=1, solar_raw=1,
                      solar_hours_raw=[0.0] * 24, need=3, hp_hours=HP)
    assert j.close_day(d, consumption_hours=[0.4] * 10, solar_hours=None) is None  # coupure
    rec = j.close_day(d, consumption_hours=[0.4] * 24, solar_hours=None, snow=True)
    assert rec.closed and not rec.usable  # journée de neige exclue


def test_journal_400_jours():
    j = F.Journal()
    d0 = date(2025, 1, 1)
    for k in range(410):
        j.record_forecast(d0 + timedelta(days=k), day_type="weekday", consumption=1, solar=0, solar_raw=0,
                          solar_hours_raw=[0.0] * 24, need=1, hp_hours=HP)
    assert len(j.days) == 400


def test_confiance_apprentissage_puis_fiable():
    j = F.Journal()
    d0 = date(2026, 11, 1)
    for k in range(10):
        _day(j, d0 + timedelta(days=k), 3.0, 3.2)
    c = F.confidence(j, d0 + timedelta(days=11))
    assert c.note == F.NOTE_LEARNING and c.days == 10
    for k in range(10, 30):
        _day(j, d0 + timedelta(days=k), 3.0, 3.3)
    c = F.confidence(j, d0 + timedelta(days=31))
    assert c.note == F.NOTE_RELIABLE and c.error_90 < 0.5 and c.days == 30


def test_confiance_incertaine():
    j = F.Journal()
    d0 = date(2026, 11, 1)
    for k in range(30):
        _day(j, d0 + timedelta(days=k), 3.0, 6.0 if k % 2 else 3.0)
    c = F.confidence(j, d0 + timedelta(days=31))
    assert c.note == F.NOTE_UNCERTAIN


def test_couverture_exemples_du_cahier():
    # HP 0,306 €, HC 0,173 €, rendement 88 %, batterie pas pleine demain
    n, reason = F.coverage(0.30638, 0.1729, 0.88, 0.0, False, "balanced")
    assert reason == F.REASON_STOCK and round(n * 100) == 82
    assert round(F.coverage(0.30638, 0.1729, 0.88, 0.0, False, "cautious")[0] * 100) == 92
    assert round(F.coverage(0.30638, 0.1729, 0.88, 0.0, False, "economical")[0] * 100) == 72
    n, reason = F.coverage(0.30638, 0.1729, 0.88, 0.0, True, "balanced")
    assert reason == F.REASON_SOLAR and round(n * 100) == 36


def test_couverture_tempo_rouge_et_bornes():
    bleu = F.coverage(0.1612, 0.1296, 0.88, 0.0, False, "balanced")[0]
    rouge = F.coverage(0.7562, 0.1296, 0.88, 0.0, False, "balanced")[0]
    assert rouge > bleu
    assert F.coverage(0.18, 0.17, 0.88, 0.0, True, "economical")[0] == F.COVERAGE_MIN
    assert F.coverage(2.0, 0.10, 0.95, 0.0, False, "cautious")[0] == F.COVERAGE_MAX


def test_marge_fixe_en_apprentissage_puis_adaptative():
    j = F.Journal()
    d0 = date(2026, 11, 1)
    for k in range(5):
        _day(j, d0 + timedelta(days=k), 3.0, 4.0)
    m = F.margin(j, d0 + timedelta(days=6), 3.0, 0.10, 0.82, "stock")
    assert m.source == "fixed" and m.kwh == pytest.approx(0.3)
    for k in range(5, 30):
        _day(j, d0 + timedelta(days=k), 3.0, 3.0 + (k % 5) * 0.5)  # erreurs de 0 à 2 kWh
    m = F.margin(j, d0 + timedelta(days=31), 3.0, 0.10, 0.82, "stock")
    assert m.source == "adaptive" and 1.0 < m.kwh <= 2.0 and m.coverage == 0.82
    prudent = F.margin(j, d0 + timedelta(days=31), 3.0, 0.10, 0.92, "stock")
    assert prudent.kwh > m.kwh
    # plafond à 200 % du besoin
    small = F.margin(j, d0 + timedelta(days=31), 0.5, 0.10, 0.95, "stock")
    assert small.fraction == F.MARGIN_CAP


def test_batterie_remplie_par_le_soleil():
    assert F.battery_fills(15, 3, 4, 10, 0.94, 19.6)
    assert not F.battery_fills(8, 3, 4, 2, 0.94, 19.6)


def test_niveau_bornes_0_3_a_2():
    assert F.level_factor([(10, 8), (12, 9), (8, 6)]) == 0.767
    assert F.level_factor([(2.5, 4.4)] * 3) == 1.76  # 1,8 appliqué tel quel (borne 2,0)
    assert F.level_factor([(10, 30)] * 3) == 2.0
    assert F.level_factor([(10, 1)] * 3) == 0.3
    assert F.level_factor([(10, 8)]) == 1.0


def _sunny_day(j, d, shade_hours=(), factor=1.0):
    raw = [0.0] * 7 + [0.1, 0.3, 0.5, 0.6, 0.6, 0.5, 0.3, 0.1] + [0.0] * 9
    real = [v * factor * (0.4 if h in shade_hours else 1.0) for h, v in enumerate(raw)]
    j.record_forecast(d, day_type="weekday", consumption=10, solar=sum(raw), solar_raw=sum(raw),
                      solar_hours_raw=raw, need=3, hp_hours=HP)
    j.close_day(d, consumption_hours=[0.4] * 24, solar_hours=real)


def test_ombres_apprises_le_matin():
    j = F.Journal()
    d0 = date(2026, 12, 1)
    for k in range(20):
        _sunny_day(j, d0 + timedelta(days=k), shade_hours=(8, 9))
    today = d0 + timedelta(days=20)
    mask, days = F.shade_mask(j, today, 1.0)
    assert days == 20
    assert mask[8] < 0.8 and mask[9] < 0.8 and mask[11] > 1.0
    # le total du jour reste celui du niveau
    raw = j.days[d0.isoformat()].solar_hours_raw
    assert sum(raw[h] * mask[h] for h in range(24)) == pytest.approx(sum(raw), rel=0.02)
    spans = F.shaded_hours(mask)
    assert spans and spans[0][0] == 8 and spans[0][1] == 10


def test_ombres_ignorent_les_jours_nuageux():
    j = F.Journal()
    d0 = date(2026, 12, 1)
    for k in range(20):
        _sunny_day(j, d0 + timedelta(days=k), factor=0.3)  # sous 60 % de la prévision
    mask, days = F.shade_mask(j, d0 + timedelta(days=20), 1.0)
    assert mask is None and days == 0


def test_masque_du_meme_mois_l_an_passe():
    j = F.Journal()
    j.masks["12"] = [1.0] * 8 + [0.5] + [1.0] * 15
    mask, _days, month = F.current_mask(j, date(2027, 12, 1), 1.0)
    assert month == "12" and mask[8] == 0.5
    mask, _d, month = F.current_mask(j, date(2027, 6, 1), 1.0)
    assert month is None and mask == [1.0] * 24


def test_information_niveau_durable_et_alerte():
    j = F.Journal()
    d0 = date(2026, 11, 1)
    for k in range(29):
        assert not F.level_notice(j, d0 + timedelta(days=k), 1.47).show
    n = F.level_notice(j, d0 + timedelta(days=29), 1.47)
    assert n.show and not n.alert
    j.notice_dismissed = 1.47  # « C'est normal, ne plus afficher »
    assert not F.level_notice(j, d0 + timedelta(days=30), 1.5).show
    for k in range(31, 38):
        n = F.level_notice(j, d0 + timedelta(days=k), 2.0)
    assert n.show  # +36 % : elle revient
    assert n.alert  # bloqué à la borne 2,0 pendant 7 jours


def test_week_end_sans_heures_pleines_exclu():
    """v1.4.4 : une erreur de 0 un jour tout en heures creuses ne rassure pas à tort."""
    j = F.Journal()
    d = date(2026, 11, 28)
    j.record_forecast(d, day_type="saturday", consumption=10, solar=1, solar_raw=1,
                      solar_hours_raw=[0.0] * 24, need=0, hp_hours=[])
    assert not j.close_day(d, consumption_hours=[0.4] * 24, solar_hours=None).usable


def test_journal_1_4_2_nettoye():
    """v1.4.4 : besoins faux et heures décalées effacés, totaux solaires gardés, une seule fois."""
    j = F.Journal()
    d0 = date(2026, 11, 30)
    _day(j, d0, 0.1, 2.4)
    old = j.dump()
    old.pop("version")
    old["masks"] = {"11": [0.5] * 24}
    k = F.Journal(old)
    rec = k.days[d0.isoformat()]
    assert not rec.usable and rec.solar_hours_real is None and k.masks == {}
    assert rec.solar_raw is not None and rec.solar_real is not None
    assert F.Journal(j.dump()).days[d0.isoformat()].usable  # journal neuf : intact


def test_valeur_zero_gardee_au_redemarrage():
    """v1.4.4 : un besoin de 0 kWh est une mesure, pas une absence."""
    j = F.Journal()
    d = date(2026, 6, 1)
    _day(j, d, 0.0, 0.0)
    rec = F.Journal(j.dump()).days[d.isoformat()]
    assert rec.need_prev == 0 and rec.need_real == 0 and rec.usable
