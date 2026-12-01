"""v1.4.2 (Q5) : neige sur les panneaux."""

from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from conftest import snow as S

TZ = ZoneInfo("Europe/Paris")
NOW = datetime(2026, 12, 10, 9, 0, tzinfo=TZ)


def test_meteo_annonce_neige_solaire_a_zero_jusqu_a_midi():
    t = S.SnowTracker()
    state, first = t.evaluate(S.SnowInputs(NOW, temperature=0.0, snow_forecast=True), S.DEFAULT_ORDER)
    assert state == S.STATE_FORECAST and first and t.source == S.SRC_WEATHER
    assert S.solar_share(state, t.morning_only, 10, 3.0) == 0.0
    assert S.solar_share(state, t.morning_only, 14, 3.0) == 0.5
    assert S.solar_share(state, t.morning_only, 14, -1.0) == 0.0  # la neige ne fond pas


def test_production_faible_ciel_clair_sans_meteo():
    t = S.SnowTracker()
    i = S.SnowInputs(NOW, temperature=-1.0, low_production=True)
    assert t.evaluate(i, S.DEFAULT_ORDER)[0] == S.STATE_OBSERVED


def test_nuage_imprevu_avec_meteo_sans_neige_recente():
    t = S.SnowTracker()
    i = S.SnowInputs(NOW, temperature=1.0, low_production=True, weather_configured=True, snowed_recently=False)
    assert t.evaluate(i, S.DEFAULT_ORDER)[0] == S.STATE_NONE


def test_production_revenue_panneaux_degages():
    t = S.SnowTracker(state=S.STATE_OBSERVED, source=S.SRC_PRODUCTION, since="2026-12-09")
    i = S.SnowInputs(NOW, temperature=1.0, production_recovered=True)
    assert t.evaluate(i, S.DEFAULT_ORDER)[0] == S.STATE_MELTING
    assert S.solar_share(t.state, t.morning_only, 10, 1.0) == 1.0


def test_reponse_oui_l_emporte_non_degage():
    t = S.SnowTracker()
    t.set_answer("yes", NOW)
    i = S.SnowInputs(NOW, temperature=5.0, answer=t.valid_answer(NOW))
    assert t.evaluate(i, S.DEFAULT_ORDER)[0] == S.STATE_CONFIRMED
    t.set_answer("no", NOW)
    i = S.SnowInputs(NOW, temperature=-3.0, camera_white=0.9, answer=t.valid_answer(NOW))
    assert t.evaluate(i, S.DEFAULT_ORDER)[0] == S.STATE_MELTING
    # la réponse vaut au plus jusqu'à la fin du lendemain
    assert t.valid_answer(NOW + timedelta(days=2)) is None


def test_camera_blanc_et_image_noire():
    t = S.SnowTracker()
    assert t.evaluate(S.SnowInputs(NOW, temperature=-2.0, camera_white=0.7), S.DEFAULT_ORDER)[0] == S.STATE_SEEN
    share, why = S.white_share([(5, 5, 5)] * 100)
    assert share is None and why == "dark"
    share, why = S.white_share([(230, 232, 235)] * 70 + [(60, 90, 50)] * 30)
    assert share == 0.7 and why is None


def test_ordre_change_meteo_avant_camera():
    t = S.SnowTracker()
    order = [S.SRC_WEATHER, S.SRC_CAMERA, S.SRC_ANSWER, S.SRC_PRODUCTION, S.SRC_GROUND]
    i = S.SnowInputs(NOW, temperature=-2.0, camera_white=0.7, snow_forecast=True)
    t.evaluate(i, order)
    assert t.source == S.SRC_WEATHER


def test_zone_en_pourcentage_independante_de_la_resolution():
    z = S.Zone.load({"x": 10, "y": 20, "w": 30, "h": 40, "kind": "panels"})
    assert z.box(1920, 1080) == (192, 216, 768, 648)
    assert z.box(1280, 720) == (128, 144, 512, 432)
    assert S.Zone.load({"x": 1, "y": 1, "w": 0, "h": 5, "kind": "panels"}) is None
    assert S.Zone.load({"x": 1, "y": 1, "w": 5, "h": 5, "kind": "voisin"}) is None


def test_sol_givre_puis_neige():
    t = S.SnowTracker()
    # blanc à 7 h, sans neige annoncée, pas encore 10 h : givre
    early = S.SnowInputs(NOW.replace(hour=7), temperature=-1.0, ground_white=0.8)
    assert t.evaluate(early, S.DEFAULT_ORDER)[0] == S.STATE_NONE
    # encore blanc après 10 h : il a neigé, prudence le matin
    late = S.SnowInputs(NOW.replace(hour=10, minute=30), temperature=-1.0, ground_white=0.8, ground_after_10=True)
    assert t.evaluate(late, S.DEFAULT_ORDER)[0] == S.STATE_FORECAST
    assert t.morning_only and S.solar_share(t.state, t.morning_only, 14, 1.0) == 1.0
    # production remontée : dégagés malgré le sol blanc
    back = S.SnowInputs(NOW.replace(hour=13), temperature=1.0, ground_white=0.8, ground_after_10=True,
                        production_recovered=True)
    assert t.evaluate(back, S.DEFAULT_ORDER)[0] == S.STATE_MELTING


def test_journee_douce_et_ensoleillee_fait_fondre():
    t = S.SnowTracker(state=S.STATE_SEEN)
    t.new_day(7.0, True)
    assert t.state == S.STATE_MELTING


def test_moments_de_controle_camera():
    sunrise = NOW.replace(hour=8, minute=20)
    assert not S.morning_check_due(NOW.replace(hour=8, minute=30), sunrise, None)
    assert S.morning_check_due(NOW.replace(hour=8, minute=50), sunrise, None)
    assert not S.morning_check_due(NOW.replace(hour=9, minute=10), sunrise, NOW.replace(hour=8, minute=50))
    assert S.morning_check_due(NOW.replace(hour=9, minute=55), sunrise, NOW.replace(hour=8, minute=50))
    assert not S.morning_check_due(NOW.replace(hour=12, minute=30), sunrise, NOW.replace(hour=11, minute=0))


def test_production_faible_deux_heures():
    expected = [0, 0.1, 0.5, 0.6, 0.6, 0.4]
    assert S.low_production([0, 0.1, 0.05, 0.05, 0.5, 0.4], expected, 1.0)
    assert not S.low_production([0, 0.1, 0.05, 0.5, 0.05, 0.4], expected, 1.0)
    assert S.production_recovered([0, 0, 0, 0.4, 0, 0], expected)


def test_jour_de_neige_memorise():
    t = S.SnowTracker()
    t.evaluate(S.SnowInputs(NOW, temperature=0.0, snow_forecast=True), S.DEFAULT_ORDER)
    assert t.is_snow_day(date(2026, 12, 10))
    assert S.SnowTracker.load(t.dump()).is_snow_day(date(2026, 12, 10))


def test_production_revenue_l_emporte_sur_une_reponse_ancienne():
    t = S.SnowTracker()
    t.set_answer("yes", NOW)
    i = S.SnowInputs(NOW, temperature=0.0, answer="yes", production_recovered=True)
    assert t.evaluate(i, S.DEFAULT_ORDER)[0] == S.STATE_CONFIRMED
    later = NOW + timedelta(hours=3)
    i = S.SnowInputs(later, temperature=0.0, answer="yes", camera_white=0.9, production_recovered=True)
    assert t.evaluate(i, S.DEFAULT_ORDER)[0] == S.STATE_MELTING
    assert t.valid_answer(later) is None


def test_neige_annoncee_l_apres_midi_concerne_demain():
    t = S.SnowTracker()
    t.evaluate(S.SnowInputs(NOW.replace(hour=18), temperature=0.0, snow_forecast=True), S.DEFAULT_ORDER)
    assert not t.is_snow_day(date(2026, 12, 10)) and t.is_snow_day(date(2026, 12, 11))
