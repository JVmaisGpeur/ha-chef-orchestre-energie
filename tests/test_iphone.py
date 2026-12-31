"""Lecture sur iPhone : l'arrivée d'une mesure ne doit pas déplacer la page.

Moteur de Safari (WebKit) : un dessin remplacé dans un bloc en « container-type » y remet le défilement à zéro
(bugs.webkit.org 308027). Lancé dans la CI ; ignoré ici si le moteur n'est pas installé.
"""

from __future__ import annotations

import pathlib

import pytest

api = pytest.importorskip("playwright.sync_api")
ICI = pathlib.Path(__file__).resolve().parent
CARTES = ICI.parent / "custom_components/chef_orchestre_energie/frontend"


@pytest.fixture(scope="module")
def page():
    with api.sync_playwright() as p:
        moteur = p.webkit.launch()
        vue = moteur.new_context(**p.devices["iPhone 13"]).new_page()
        vue.set_content((ICI / "page_iphone.html").read_text(encoding="utf-8"))
        for nom in ("chef-orchestre-card.js", "chef-orchestre-energie-card.js"):
            vue.add_script_tag(path=str(CARTES / nom), type="module")
        vue.evaluate("pose()")
        yield vue
        moteur.close()


def _controle(r: dict) -> None:
    assert not r["errs"]
    assert r["hauteur"] > r["visible"] and r["debut"] > 0, r
    assert r["sauts"] == 0, r


@pytest.mark.parametrize("depart", [150, 500, 99999])
def test_la_carte_ne_remonte_pas(page, depart):
    _controle(page.evaluate(f"lecture(cadre, {depart})"))


def test_la_page_tient_avec_des_alertes_et_le_graphique(page):
    """Commandes coupées puis remises et graphique redessiné entre les mesures."""
    page.evaluate("window.fort = true")
    r = page.evaluate("lecture(cadre, 900)")
    page.evaluate("window.fort = false")
    _controle(r)


def test_la_carte_remise_dans_la_page_garde_la_position(page):
    r = page.evaluate("""async () => {
      cadre.scrollTop = 700; await image();
      carte.remove(); document.querySelector('faux-carte').append(carte); await image();
      return cadre.scrollTop;
    }""")
    assert r == 700


def test_le_detail_du_plan_ne_remonte_pas(page):
    page.evaluate("carte.shadowRoot.querySelector('[data-pop=plan]').click()")
    page.set_viewport_size({"width": 390, "height": 420})
    page.wait_for_timeout(300)
    _controle(page.evaluate("lecture(carte.shadowRoot.querySelector('.db'), 99999)"))
