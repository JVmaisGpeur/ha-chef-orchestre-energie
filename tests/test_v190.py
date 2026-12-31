"""v1.9.0 : énergie mise en batterie et injectée au réseau sous le graphique de la journée."""

from __future__ import annotations

import json
import pathlib
import re
import shutil
import subprocess

import pytest

CARTE = (
    pathlib.Path(__file__).resolve().parent.parent
    / "custom_components/chef_orchestre_energie/frontend/chef-orchestre-energie-card.js"
).read_text(encoding="utf-8")


def _fonction(nom: str) -> str:
    return re.search(rf"^function {nom}\(.*?^}}", CARTE, re.S | re.M).group(0)


def _node(expression: str):
    if not shutil.which("node"):
        pytest.skip("node absent")
    code = f"{_fonction('dayScale')}\n{_fonction('eSplit')}\nconsole.log(JSON.stringify({expression}))"
    return json.loads(subprocess.run(["node", "-e", code], check=True, capture_output=True, text=True).stdout)


def test_graduations_sans_partie_basse_comme_avant():
    assert _node("dayScale(0.7, 0)") == {"step": 0.25, "up": 3, "down": 0}
    assert _node("dayScale(0, 0)") == {"step": 0.05, "up": 1, "down": 0}


def test_graduations_couvrent_les_deux_cotes():
    cas = [(0.3, 1.2), (2.4, 0.02), (0, 1.0), (0.05, 0.01), (6, 9), (0.5, 0.5)]
    for haut, bas in cas:
        e = _node(f"dayScale({haut}, {bas})")
        assert e["up"] * e["step"] >= haut - 1e-6 and e["down"] * e["step"] >= bas - 1e-6
        assert e["up"] >= 1 and e["down"] >= 1
        assert e["up"] + e["down"] <= 7


def test_la_maison_ne_compte_pas_ce_qui_sort():
    m = _node("eSplit({solar: 2, gin: 0.1, gout: 0.4, cha: 1.2})")
    assert sum(m.values()) == pytest.approx(0.5)
    assert m["solar"] == pytest.approx(0.5)


def test_textes_dans_les_deux_langues():
    for cle in ("dayAria2", "legUp", "legDown", "stored", "injected", "dayTap"):
        assert len(re.findall(rf"^    {cle}: ", CARTE, re.M)) == 2, cle


def test_couleurs_du_tableau_energie():
    for nom in ("solar", "battery-out", "battery-in", "grid-consumption", "grid-return"):
        assert CARTE.count(f"var(--energy-{nom}-color,#") == 1, nom


def test_touche_retour_bleue_avec_fleche():
    assert CARTE.count('<button class="bk" data-close>${t.back}</button>') == 2
    assert not re.search(r"<button data-close", CARTE)
    assert re.search(r"\.dh \.bk,\.df \.bk\{background:#1a73e8;", CARTE)
    assert all(texte.startswith("← ") for texte in re.findall(r'^    back: "(.*)"', CARTE, re.M))


def test_pas_de_container_type_dans_les_cartes():
    """Safari remet le défilement à zéro quand un dessin change dans un tel bloc : la largeur est suivie en JavaScript."""
    dossier = pathlib.Path(__file__).resolve().parent.parent / "custom_components/chef_orchestre_energie/frontend"
    for fichier in dossier.glob("*.js"):
        texte = fichier.read_text(encoding="utf-8")
        assert not re.search(r"container-type\s*:|@container", texte), fichier.name
        assert ".slim " in texte and "ResizeObserver" in texte, fichier.name
