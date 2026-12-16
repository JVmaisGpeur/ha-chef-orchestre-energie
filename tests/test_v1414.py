"""v1.4.14 : réponse neige toujours en premier ; niveau du soleil appris sur les jours clairs."""

from datetime import datetime
from zoneinfo import ZoneInfo

from conftest import forecast as F
from conftest import snow as S

TZ = ZoneInfo("Europe/Paris")
NOW = datetime(2026, 12, 10, 9, 0, tzinfo=TZ)
METEO_D_ABORD = [S.SRC_WEATHER, S.SRC_PRODUCTION, S.SRC_CAMERA, S.SRC_GROUND, S.SRC_ANSWER]


def test_reponse_oui_decide_meme_si_la_meteo_est_classee_avant():
    t = S.SnowTracker()
    t.set_answer("yes", NOW)
    i = S.SnowInputs(NOW, temperature=3.0, answer=t.valid_answer(NOW))
    assert t.evaluate(i, METEO_D_ABORD)[0] == S.STATE_CONFIRMED and t.source == S.SRC_ANSWER


def test_reponse_degages_decide_meme_si_la_meteo_dit_neige_tombee():
    t = S.SnowTracker(state=S.STATE_FORECAST, source=S.SRC_WEATHER, since="2026-12-10")
    t.set_answer("no", NOW)
    i = S.SnowInputs(NOW, temperature=0.0, snow_forecast=True, answer=t.valid_answer(NOW))
    assert t.evaluate(i, METEO_D_ABORD)[0] == S.STATE_MELTING and t.source == S.SRC_ANSWER


def test_degages_ne_cache_pas_la_neige_encore_annoncee():
    t = S.SnowTracker()
    t.set_answer("no", NOW)
    i = S.SnowInputs(NOW, temperature=0.0, snow_forecast=True, snow_coming=True, answer=t.valid_answer(NOW))
    assert t.evaluate(i, METEO_D_ABORD)[0] == S.STATE_FORECAST and t.source == S.SRC_WEATHER


def test_sans_reponse_l_ordre_choisi_reste_respecte():
    t = S.SnowTracker()
    i = S.SnowInputs(NOW, temperature=-2.0, camera_white=0.02, snow_forecast=True)
    assert t.evaluate(i, METEO_D_ABORD)[0] == S.STATE_FORECAST  # la météo, placée avant la caméra


def test_niveau_du_soleil_ignore_un_brouillard_imprevu():
    clairs = [(4.0, 5.3)] * 9  # jours clairs : 1,33 fois la prévision brute
    brouillard = [(4.5, 1.5)] * 4  # brouillard de vallée que la météo n'a pas vu
    assert F.level_factor(clairs + brouillard) == 1.325  # avant : 0,994 sur tous les jours
    assert F.level_factor(clairs) == 1.325


def test_niveau_du_soleil_moins_de_trois_jours_clairs_tous_les_jours():
    jours = [(4.0, 5.3), (4.0, 5.2), (4.5, 1.5), (4.5, 1.2), (4.0, 1.0)]
    assert F.level_factor(jours) == round((5.3 + 5.2 + 1.5 + 1.2 + 1.0) / 21.0, 3)
