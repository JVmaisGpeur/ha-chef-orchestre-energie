"""v1.6.0 : « Charger la batterie » et « Chauffer l'eau » (forcing.py)."""

from datetime import datetime, timedelta, timezone

import pytest

from conftest import forcing as F

T0 = datetime(2026, 11, 24, 14, tzinfo=timezone.utc)
MIN = timedelta(minutes=1)


def bat(**k):
    return F.Force(F.BATTERY, 80, T0, 1000, **k)


def eau(**k):
    return F.Force(F.WATER, 50, T0, None, "routeur", **k)


def test_attend_part_et_s_arrete_au_niveau():
    f = bat()
    assert f.step(T0 - MIN, 40) == (F.WAIT, None) and f.started is None
    assert f.step(T0, 40) == (F.RUN, None) and f.started == T0
    assert f.step(T0 + 60 * MIN, 79) == (F.RUN, None)
    assert f.step(T0 + 90 * MIN, 79.6) == (F.STOP, F.DONE)


def test_batterie_du_groupe_finie_avant_les_autres():
    f = bat()
    f.step(T0, 40, draw_w=1000)
    assert f.step(T0 + MIN, 78.5, draw_w=0)[0] == F.RUN
    assert f.step(T0 + 21 * MIN, 78.5, draw_w=0) == (F.STOP, F.DONE)
    # loin du niveau, une batterie à l'arrêt (contrat presque atteint) attend sa place
    g = bat()
    for k in range(60):
        assert g.step(T0 + k * MIN, 50, draw_w=0)[0] == F.RUN


def test_depart_manque_abandonne_apres_deux_heures():
    f = bat()
    assert f.step(T0 + 110 * MIN, 40, ready=False) == (F.WAIT, None)
    assert f.step(T0 + 115 * MIN, 40) == (F.RUN, None)
    assert bat().step(T0 + 121 * MIN, 40) == (F.STOP, F.MISSED)


def test_redemarrage_garde_le_forcage_en_cours():
    f = eau()
    f.step(T0, 30)
    g = F.Force.load(f.dump())
    assert g == F.Force(F.WATER, 50, T0, None, "routeur", started=T0)
    assert g.step(T0 + 180 * MIN, 45) == (F.RUN, None)  # parti : l'heure de départ ne compte plus
    assert F.Force.load({"kind": "autre"}) is None and F.Force.load({"kind": "water", "target": "x"}) is None


def test_sonde_muette_pause_puis_arret():
    f = eau()
    f.step(T0, 30)
    assert f.step(T0 + MIN, None) == (F.PAUSE, None)
    assert f.step(T0 + 5 * MIN, 31) == (F.RUN, None)
    f.step(T0 + 6 * MIN, None)
    assert f.step(T0 + 16 * MIN, None) == (F.STOP, F.MUTE)
    assert eau().step(T0, None) == (F.WAIT, None)  # jamais de départ à l'aveugle


def test_thermostat_du_ballon():
    f = eau()
    f.step(T0, 30, draw_w=2000)
    assert f.step(T0 + 60 * MIN, 47, draw_w=0)[0] == F.RUN
    assert f.step(T0 + 80 * MIN, 47, draw_w=0) == (F.STOP, F.THERMOSTAT)


def test_contrat_pause_sans_compter_pour_le_thermostat():
    f = eau()
    f.step(T0, 30)
    for k in range(1, 60):
        assert f.step(T0 + k * MIN, 35, draw_w=0, over_limit=True) == (F.PAUSE, None)
    assert f.public()["paused"] and f.step(T0 + 60 * MIN, 35, draw_w=0) == (F.RUN, None)


def test_duree_maximale():
    f = eau()
    f.step(T0, 30)
    assert f.step(T0 + timedelta(hours=8), 49, draw_w=2000) == (F.STOP, F.TOO_LONG)


def test_limite_du_contrat():
    assert not F.over_limit(4000, 5700, 2000, False) and F.over_limit(5800, 5700, 2000, False)
    assert F.over_limit(3600, 5700, 2000, True) and not F.over_limit(3400, 5700, 2000, True)
    assert not F.over_limit(None, 5700, 2000, True) and not F.over_limit(9000, None, 2000, False)


def test_ouverture_du_routeur():
    assert F.opening_for(1000, 2000) == 50 and F.opening_for(None, 2000) is None
    assert F.opening_for(2000, 2000) is None and F.opening_for(500, None) is None
    assert F.opening_for(10, 2000) == 5


def test_heure_de_depart():
    assert F.check_start(None, T0) == T0 and F.check_start(T0 - MIN, T0) == T0
    assert F.check_start(T0 + 60 * MIN, T0) == T0 + 60 * MIN
    for faux in (T0 - 10 * MIN, T0 + timedelta(days=8)):
        with pytest.raises(ValueError):
            F.check_start(faux, T0)
