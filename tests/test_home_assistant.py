"""Chargement réel dans Home Assistant : assistant, entités, menu des options.

La batterie Zendure et la prévision solaire sont des entrées et entités fictives
(registres de Home Assistant), sans réseau.
Ignoré si Home Assistant et pytest-homeassistant-custom-component ne sont pas installés
(lancé par le job CI « home-assistant », sous Linux).
"""

from __future__ import annotations

import logging
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

pytest.importorskip("pytest_homeassistant_custom_component")

import voluptuous_serialize  # noqa: E402
from homeassistant import config_entries  # noqa: E402
from homeassistant.core import HomeAssistant  # noqa: E402
from homeassistant.data_entry_flow import FlowResultType  # noqa: E402
from homeassistant.helpers import config_validation as cv  # noqa: E402
from homeassistant.helpers import device_registry as dr  # noqa: E402
from homeassistant.helpers import entity_registry as er  # noqa: E402
from pytest_homeassistant_custom_component.common import MockConfigEntry  # noqa: E402

DOMAIN = "chef_orchestre_energie"
REPO_COMPONENTS = str(Path(__file__).resolve().parent.parent / "custom_components")

# Entités fictives de la batterie : (clé de traduction, domaine, état, attributs)
BATTERIE = [
    ("operating_mode", "select", "smart", {"options": ["smart", "smart_charge", "manual", "off"]}),
    ("import_limit", "number", "0", {"unit_of_measurement": "W", "min": 0, "max": 2400}),
    ("charge_target_soc", "number", "100", {"unit_of_measurement": "%", "min": 0, "max": 100}),
    ("electric_level", "sensor", "55", {"unit_of_measurement": "%", "device_class": "battery"}),
    ("usable_capacity", "sensor", "2.4", {"unit_of_measurement": "kWh"}),
    ("available_energy", "sensor", "1.1", {"unit_of_measurement": "kWh"}),
    ("missing_energy", "sensor", "1.0", {"unit_of_measurement": "kWh"}),
    ("battery_power", "sensor", "0", {"unit_of_measurement": "W", "device_class": "power"}),
    ("max_charge_power", "sensor", "2400", {"unit_of_measurement": "W"}),
    ("max_discharge_power", "sensor", "2400", {"unit_of_measurement": "W"}),
    ("regulation_state", "sensor", "idle", {}),
    ("min_soc", "number", "10", {"unit_of_measurement": "%", "min": 0, "max": 50}),
    ("soc_set", "number", "100", {"unit_of_measurement": "%", "min": 70, "max": 100}),
]


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(caplog, recorder_mock, enable_custom_integrations, hass):
    """L'historique (recorder) doit être prêt avant Home Assistant.

    L'outil de test charge son propre paquet custom_components : on y ajoute le nôtre.
    La version de l'intégration batterie (absente ici) est simulée.
    """
    import custom_components
    from homeassistant import loader

    if REPO_COMPONENTS not in list(custom_components.__path__):
        custom_components.__path__.append(REPO_COMPONENTS)
    hass.data.pop(loader.DATA_CUSTOM_COMPONENTS, None)

    async def _version(_hass, domain):
        return {"zendure_local": "1.7.0", "tarifs_electricite": "1.2.0"}.get(domain)

    with patch(
        "custom_components.chef_orchestre_energie.sources.async_integration_version",
        AsyncMock(side_effect=_version),
    ):
        yield
    _aucune_erreur(caplog)

def _aucune_erreur(caplog) -> None:
    """Une erreur consignée (même attrapée) fait échouer le test."""
    erreurs = [f"{r.name}: {r.getMessage()}" for r in caplog.get_records("call") if r.levelno >= logging.ERROR]
    assert not erreurs, erreurs



def _ecran(r, step_id: str | None = None):
    """Vérifie l'écran affiché et sérialise son formulaire comme le fait l'interface."""
    if step_id is not None:
        assert r.get("step_id") == step_id, (r.get("step_id"), r.get("errors"), r.get("reason"))
    if r["type"] is FlowResultType.FORM:
        assert not r.get("errors"), r["errors"]
        if r.get("data_schema") is not None:
            voluptuous_serialize.convert(r["data_schema"], custom_serializer=cv.custom_serializer)
    return r


def _environnement(hass: HomeAssistant) -> str:
    """Batterie Zendure et prévision solaire fictives ; renvoie l'appareil batterie."""
    bat = MockConfigEntry(domain="zendure_local", title="Zendure test", unique_id="TESTSN0001")
    bat.add_to_hass(hass)
    MockConfigEntry(domain="forecast_solar", title="Toit").add_to_hass(hass)
    dev = dr.async_get(hass).async_get_or_create(
        config_entry_id=bat.entry_id, identifiers={("zendure_local", "TESTSN0001")},
        name="Batterie test", manufacturer="Zendure", model="Test")
    reg = er.async_get(hass)
    for key, domain, state, attrs in BATTERIE:
        ent = reg.async_get_or_create(
            domain, "zendure_local", f"TESTSN0001_{key}", config_entry=bat, device_id=dev.id,
            translation_key=key, suggested_object_id=f"batterie_test_{key}")
        hass.states.async_set(ent.entity_id, state, attrs)
    hass.states.async_set("sensor.puissance_tableau", "1200", {"device_class": "power", "unit_of_measurement": "W"})
    return dev.id


async def _assistant(hass: HomeAssistant):
    flow = hass.config_entries.flow
    r = _ecran(await flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER}), "user")
    # Une seule batterie et une seule prévision : l'écran Sources est sauté
    r = _ecran(await flow.async_configure(r["flow_id"], {}), "profit")
    r = _ecran(await flow.async_configure(r["flow_id"], {}), "router_question")
    r = await flow.async_configure(r["flow_id"], {"router_kind": "none"})
    assert r["type"] is FlowResultType.MENU and r["step_id"] == "loads"
    r = _ecran(await flow.async_configure(r["flow_id"], {"next_step_id": "load_new"}), "load_new")
    r = _ecran(await flow.async_configure(r["flow_id"], {
        "name": "Chauffe-eau", "kind": "water_heater", "power_kw": 2.4,
        "battery_powered": False, "add_another": False}), "measure")
    r = _ecran(await flow.async_configure(r["flow_id"], {"power_sensor": "sensor.puissance_tableau"}), "recap")
    r = await flow.async_configure(r["flow_id"], {"auto_start": False})
    assert r["type"] is FlowResultType.CREATE_ENTRY, r
    await hass.async_block_till_done()
    return r["result"]


def _entites(hass: HomeAssistant, entry) -> dict[str, str]:
    reg = er.async_get(hass)
    return {e.unique_id: e.entity_id for e in er.async_entries_for_config_entry(reg, entry.entry_id)}


async def _decharger(hass: HomeAssistant, entry) -> None:
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()


async def test_assistant_et_chargement(hass: HomeAssistant) -> None:
    dev = _environnement(hass)
    entry = await _assistant(hass)
    assert entry.state is config_entries.ConfigEntryState.LOADED
    assert entry.data["battery_device_id"] == dev
    assert entry.data["loads"][0]["power_w"] == 2400
    assert entry.data["auto_start"] is False

    ents = _entites(hass, entry)
    assert len(ents) > 10, sorted(ents)
    domaines = {e.split(".")[0] for e in ents.values()}
    assert {"sensor", "switch", "select", "number", "button", "binary_sensor", "time"} <= domaines, domaines
    disponibles = [e for e in ents.values() if (s := hass.states.get(e)) and s.state != "unavailable"]
    assert disponibles, "aucune entité disponible"

    # v1.4.8 (D1) : diagnostics sur le vrai Chef, sérialisables, sans nom d'entité ni identifiant
    import json

    from custom_components.chef_orchestre_energie.diagnostics import async_get_config_entry_diagnostics

    diag = await async_get_config_entry_diagnostics(hass, entry)
    texte = json.dumps(diag)
    assert {"journal", "consumption_profile", "solar", "efficiency", "plan", "sources"} <= set(diag)
    manifest = json.loads((Path(__file__).parents[1] / "custom_components" / "chef_orchestre_energie" / "manifest.json").read_text(encoding="utf-8"))
    assert diag["version"] == manifest["version"] and diag["options"]["loads"][0]["name"] == "**REDACTED**"
    assert dev not in texte and "batterie_test" not in texte and "puissance_tableau" not in texte

    # Une seule installation
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert r["type"] is FlowResultType.ABORT
    await _decharger(hass, entry)


async def test_options_menu(hass: HomeAssistant) -> None:
    _environnement(hass)
    entry = await _assistant(hass)
    opts = hass.config_entries.options

    r = await opts.async_init(entry.entry_id)
    assert r["type"] is FlowResultType.MENU
    menu = r["menu_options"]
    for etape in menu:
        r = await opts.async_init(entry.entry_id)
        r = await opts.async_configure(r["flow_id"], {"next_step_id": etape})
        if etape == "routers":  # aucun routeur F1ATB : refus attendu
            assert r["type"] is FlowResultType.ABORT and r["reason"] == "no_router", r
        elif etape == "loads":
            assert r["type"] is FlowResultType.MENU, r
            assert "load_pick_edit" in r["menu_options"]
            r2 = _ecran(await opts.async_configure(r["flow_id"], {"next_step_id": "load_pick_edit"}), "load_pick_edit")
            _ecran(await opts.async_configure(r2["flow_id"], {"load": "0"}), "load_edit")
        else:
            _ecran(r, etape)
        if r["type"] is not FlowResultType.ABORT:
            opts.async_abort(r["flow_id"])

    # Enregistrement des réglages avancés (valeurs par défaut) : l'entrée se recharge
    r = await opts.async_init(entry.entry_id)
    r = await opts.async_configure(r["flow_id"], {"next_step_id": "advanced"})
    assert r["data_schema"]({})["charge_timing"] == "spread"  # v1.4.6 (C8)
    r = await opts.async_configure(r["flow_id"], {})
    assert r["type"] is FlowResultType.CREATE_ENTRY, r
    await hass.async_block_till_done()

    # Rentabilité : seuil de gain modifié
    r = await opts.async_init(entry.entry_id)
    r = await opts.async_configure(r["flow_id"], {"next_step_id": "economy"})
    r = await opts.async_configure(r["flow_id"], {"gain_threshold": 0.03})
    assert r["type"] is FlowResultType.CREATE_ENTRY, r
    await hass.async_block_till_done()
    entry = hass.config_entries.async_get_entry(entry.entry_id)
    assert entry.options["gain_threshold"] == 0.03
    assert entry.state is config_entries.ConfigEntryState.LOADED

    # v1.4.1 (F1) : seuil réglé à chaud sur la carte, puis « Valider » sans rien changer
    seuil = next(e for u, e in _entites(hass, entry).items() if u.endswith("_gain_threshold"))
    await hass.services.async_call("number", "set_value", {"entity_id": seuil, "value": 0.05}, blocking=True)
    await hass.async_block_till_done()
    r = await opts.async_init(entry.entry_id)
    r = await opts.async_configure(r["flow_id"], {"next_step_id": "economy"})
    valeurs = r["data_schema"]({})  # ce que le formulaire propose
    assert valeurs["gain_threshold"] == 0.05, valeurs
    r = await opts.async_configure(r["flow_id"], valeurs)
    assert r["type"] is FlowResultType.CREATE_ENTRY, r
    await hass.async_block_till_done()
    assert float(hass.states.get(seuil).state) == 0.05
    await _decharger(hass, hass.config_entries.async_get_entry(entry.entry_id))


async def test_v142_neige_zones_confiance(hass: HomeAssistant) -> None:
    """v1.4.2 : sources de la neige (section repliée), services, capteur de confiance."""
    _environnement(hass)
    entry = await _assistant(hass)
    opts = hass.config_entries.options
    hass.states.async_set("sensor.temperature_exterieure", "1.5", {"device_class": "temperature", "unit_of_measurement": "°C"})

    r = await opts.async_init(entry.entry_id)
    r = _ecran(await opts.async_configure(r["flow_id"], {"next_step_id": "sources"}), "sources")
    valeurs = r["data_schema"]({"snow": {}})
    valeurs["snow"] = {
        "outdoor_temperature": "sensor.temperature_exterieure",
        "snow_order_1": "weather", "snow_order_2": "answer", "snow_order_3": "weather",
        "snow_order_4": "camera", "snow_order_5": "production",
        "snow_risk": "auto",
    }
    r = await opts.async_configure(r["flow_id"], valeurs)
    assert r["type"] is FlowResultType.CREATE_ENTRY, r
    await hass.async_block_till_done()
    entry = hass.config_entries.async_get_entry(entry.entry_id)
    assert entry.options["outdoor_temperature"] == "sensor.temperature_exterieure"
    # l'ordre des rangs ; un signe choisi deux fois garde son meilleur rang, l'oublié va à la fin
    assert entry.options["snow_order"] == ["weather", "answer", "camera", "production", "ground"]
    assert "snow_order_1" not in entry.options
    assert entry.options["snow_camera"] is None
    assert entry.state is config_entries.ConfigEntryState.LOADED

    await hass.services.async_call(DOMAIN, "snow_answer", {"answer": "yes"}, blocking=True)
    await hass.services.async_call(
        DOMAIN, "set_camera_zones", {"zones": [{"x": 10, "y": 20, "w": 30, "h": 25, "kind": "panels"}]}, blocking=True
    )
    await hass.services.async_call(DOMAIN, "dismiss_solar_notice", {}, blocking=True)
    await hass.async_block_till_done()
    orch = entry.runtime_data
    assert orch.snow.answer == "yes" and orch.snow.state == "confirmed"
    assert [z.dump() for z in orch.camera_zones] == [{"x": 10.0, "y": 20.0, "w": 30.0, "h": 25.0, "kind": "panels"}]

    ents = _entites(hass, entry)
    conf = next(e for u, e in ents.items() if u.endswith("_forecast_confidence"))
    assert hass.states.get(conf) is not None
    assert hass.states.get(conf).attributes.get("note") == "learning"
    await _decharger(hass, entry)


async def test_v1411_charge_de_voiture_programmee(hass: HomeAssistant) -> None:
    """v1.4.12 : une charge programmée du suivi de charge (fictif) entre dans le plan."""
    from datetime import timedelta

    from homeassistant.util import dt as dt_util

    from custom_components.chef_orchestre_energie.planner import Battery, Step

    _environnement(hass)
    entry = await _assistant(hass)
    orch = entry.runtime_data
    now = dt_util.now().replace(minute=0, second=0, microsecond=0)
    steps = [Step(now + timedelta(minutes=15 * k), 0.075, 0.0, 0.2, True) for k in range(16)]
    battery = Battery(10, 50)

    # Sans suivi de charge : rien ne change
    orch._apply_ev(steps, battery, now, 0.1)
    assert orch.ev_attributes() == {"ev_charges": []} and all(s.loads_w == 0 for s in steps)

    voiture = MockConfigEntry(domain="ev_charge_tracker", title="Exemple")
    voiture.add_to_hass(hass)
    dev = dr.async_get(hass).async_get_or_create(
        config_entry_id=voiture.entry_id, identifiers={("ev_charge_tracker", "exemple")}, name="Exemple")
    reg = er.async_get(hass)
    start = now + timedelta(hours=1)
    valeurs = {
        ("binary_sensor", "en_charge"): ("off", {"plug_power_entity": None}),
        ("sensor", "depart_programme"): (start.isoformat(), {
            "target_soc": 80, "end_time": (start + timedelta(hours=7)).isoformat(),
            "energy_kwh": 3.0, "duration_min": 90, "power_w": 2000}),
    }
    for (domain, key), (state, attrs) in valeurs.items():
        ent = reg.async_get_or_create(
            domain, "ev_charge_tracker", f"exemple_{key}", config_entry=voiture, device_id=dev.id,
            translation_key=key, suggested_object_id=f"exemple_{key}")
        hass.states.async_set(ent.entity_id, state, attrs)

    orch._apply_ev(steps, battery, now, 0.1)
    attrs = orch.ev_attributes()
    assert len(attrs["ev_charges"]) == 1 and attrs["ev_charges"][0]["kind"] == "scheduled"
    assert attrs["ev_grid_kwh"] == 3.0 and attrs["ev_battery_kwh"] == 0
    charge = [s for s in steps if start <= s.start < start + timedelta(minutes=90)]
    assert len(charge) == 6 and all(s.loads_w == 2000 for s in charge)
    assert orch._loads_w(charge[0].start, now) >= 2000
    await _decharger(hass, entry)


async def test_v1412_charge_complete_choisie(hass: HomeAssistant) -> None:
    """v1.4.12 : date et puissance choisies, jusqu'au plafond écrit dans Zendure (fictif)."""
    from datetime import timedelta

    from homeassistant.exceptions import ServiceValidationError
    from homeassistant.util import dt as dt_util
    from pytest_homeassistant_custom_component.common import async_mock_service

    from custom_components.chef_orchestre_energie.planner import Battery, Settings, Step

    dev = _environnement(hass)
    reg = er.async_get(hass)
    bat = hass.config_entries.async_entries("zendure_local")[0]
    for key, haut in (("charge_power_limit", 2400), ("discharge_power_limit", 2400), ("excluded_power", 9000)):
        ent = reg.async_get_or_create(
            "number", "zendure_local", f"TESTSN0001_{key}", config_entry=bat, device_id=dev,
            translation_key=key, suggested_object_id=f"batterie_test_{key}")
        hass.states.async_set(ent.entity_id, str(haut), {"unit_of_measurement": "W", "min": 0, "max": haut})
    entry = await _assistant(hass)
    orch = entry.runtime_data
    assert entry.title == "SEE" and orch.ceilings_ok
    ents = _entites(hass, entry)
    date = next(e for u, e in ents.items() if u.endswith("_full_charge_at"))
    puissance = next(e for u, e in ents.items() if u.endswith("_full_charge_power"))
    choix = next(e for u, e in ents.items() if u.endswith("_full_charge"))
    assert hass.states.get(date).state == "unknown"
    assert float(hass.states.get(puissance).state) == 2400 and orch.full_charge_power_w is None

    # Sans date, ou avec une date passée : refus, rien ne change
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call("select", "select_option", {"entity_id": choix, "option": "scheduled"}, blocking=True)
    hier = (dt_util.now() - timedelta(days=1)).isoformat()
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(DOMAIN, "full_charge", {"when": "scheduled", "at": hier}, blocking=True)
    assert hass.states.get(choix).state == "auto"

    # L'entité date suffit à programmer
    at = (dt_util.now() + timedelta(days=2)).replace(microsecond=0)
    await hass.services.async_call("datetime", "set_value", {"entity_id": date, "datetime": at.isoformat()}, blocking=True)
    assert hass.states.get(choix).state == "scheduled" and orch.fullcharge.at == at
    # Le service règle la puissance et lance tout de suite
    await hass.services.async_call(DOMAIN, "full_charge", {"when": "now", "power_w": 1200}, blocking=True)
    assert hass.states.get(choix).state == "now" and float(hass.states.get(puissance).state) == 1200
    assert hass.states.get(date).state == "unknown"

    orch.auto_control = True
    now = dt_util.now()
    debut = now.replace(minute=now.minute // 15 * 15, second=0, microsecond=0)
    pas = [Step(debut + timedelta(minutes=15 * k), 0.1, 0.0, 0.2, False) for k in range(96)]
    plan = orch._plan_with_soc_rules(pas, Battery(2.4, 55), Settings(), None)
    assert orch.fc_action == "now" and plan.full.power_w == 1200
    orch.plan = plan
    attrs = orch.full_charge_attributes()
    assert attrs["full_charge_power"] == 1200 and attrs["full_charge_power_max"] == 2400
    assert attrs["full_charge_kwh"] > 0 and attrs["full_charge_end"]
    ecrits = async_mock_service(hass, "number", "set_value")
    modes = async_mock_service(hass, "select", "select_option")
    await orch._async_control_battery(now)
    valeurs = {c.data["entity_id"].removeprefix("number.batterie_test_"): c.data["value"] for c in ecrits}
    assert valeurs["charge_power_limit"] == 1200
    assert [c.data["option"] for c in modes if "operating_mode" in str(c.data["entity_id"])] in ([], ["grid_charge"])
    # Au maximum : pleine puissance, plus aucun plafond choisi
    await orch.async_set_full_charge_power(2400)
    assert orch.fullcharge.power_w is None
    orch.auto_control = False
    await _decharger(hass, entry)


async def test_v1412_nouveau_nom(hass: HomeAssistant) -> None:
    """v1.4.12 : l'ancien titre devient SEE, un titre personnel reste ; routeur rendu sous l'ancien nom."""
    from homeassistant.util import dt as dt_util
    from pytest_homeassistant_custom_component.common import async_mock_service

    from custom_components.chef_orchestre_energie.const import OLD_NAME
    from custom_components.chef_orchestre_energie.router_logic import RouterDecision

    _environnement(hass)
    entry = await _assistant(hass)
    avant = _entites(hass, entry)
    for titre, attendu in ((OLD_NAME, "SEE"), ("Mon énergie", "Mon énergie")):
        await _decharger(hass, entry)
        hass.config_entries.async_update_entry(entry, title=titre)
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        assert entry.title == attendu
        assert _entites(hass, entry) == avant  # aucune entité renommée

    orch = entry.runtime_data
    prises = async_mock_service(hass, "f1atb_routeur", "set_external_control")
    async_mock_service(hass, "f1atb_routeur", "set_mode")
    orch._old_name_routers = {"routeur"}
    await orch._async_router_apply("routeur", RouterDecision(True, "test"), dt_util.now())
    assert [(c.data["controller"], c.data["active"]) for c in prises] == [(OLD_NAME, False), ("SEE", True)]
    orch._router_sent.clear()
    await _decharger(hass, entry)


@pytest.mark.parametrize("cas", ["plus_tard", "quart_d_heure", "pilotage_coupe", "redemarrage"])
async def test_v1412_cycle_complet_minute_par_minute(hass: HomeAssistant, cas: str) -> None:
    """Batterie simulée : la charge part à l'heure dite, à la puissance dite, et s'arrête à 100 %."""
    from datetime import datetime, timedelta

    from homeassistant.util import dt as dt_util

    from custom_components.chef_orchestre_energie.fullcharge import FullChargeTracker
    from custom_components.chef_orchestre_energie.planner import Battery, Settings, Step

    dev = _environnement(hass)
    reg = er.async_get(hass)
    bat = hass.config_entries.async_entries("zendure_local")[0]
    for key in ("charge_power_limit", "discharge_power_limit", "excluded_power"):
        ent = reg.async_get_or_create(
            "number", "zendure_local", f"TESTSN0001_{key}", config_entry=bat, device_id=dev,
            translation_key=key, suggested_object_id=f"batterie_test_{key}")
        hass.states.async_set(ent.entity_id, "2400", {"min": 0, "max": 2400})
    entry = await _assistant(hass)
    orch = entry.runtime_data

    async def regler(call):
        for eid in [call.data["entity_id"]] if isinstance(call.data["entity_id"], str) else call.data["entity_id"]:
            st = hass.states.get(eid)
            hass.states.async_set(eid, str(call.data.get("value", call.data.get("option"))), dict(st.attributes))

    hass.services.async_register("number", "set_value", regler)
    hass.services.async_register("select", "select_option", regler)
    mode, niveau = "select.batterie_test_operating_mode", "sensor.batterie_test_electric_level"
    plafond = "number.batterie_test_charge_power_limit"
    hass.states.async_set(mode, "smart", {"options": ["smart", "smart_charge", "grid_charge", "off"]})

    debut = datetime(2026, 11, 16, 12, 1, tzinfo=dt_util.get_default_time_zone())  # heures pleines
    depart = debut + {"quart_d_heure": timedelta(minutes=6)}.get(cas, timedelta(hours=2, minutes=6))
    horloge = [debut]
    soc = [55.0]

    async def calcul():
        now = horloge[0]
        t0 = now.replace(minute=now.minute // 15 * 15)
        pas = []
        for k in range(120):
            t = t0 + timedelta(minutes=15 * k)
            hc = t.hour >= 22 or t.hour < 6
            pas.append(Step(t, 0.05, 0.0, 0.15 if hc else 0.2, hc))
        return orch._plan_with_soc_rules(pas, Battery(2.4, soc[0], 10, 100), Settings(import_limit_w=6000), None)

    releve = []
    with patch.object(dt_util, "now", side_effect=lambda *a: horloge[0]), patch.object(
        orch, "_async_compute", side_effect=calcul
    ):
        orch.sources_ok, orch.auto_control = True, True
        assert orch.battery_piloted and orch.units, (orch.units, orch.unit_level)
        await orch.async_set_full_charge("scheduled", depart, 1200)
        orch.auto_control = cas != "pilotage_coupe"
        for minute in range(60 * 8):
            horloge[0] = debut + timedelta(minutes=minute)
            if hass.states.get(mode).state == "grid_charge" and soc[0] < 100:
                soc[0] = min(100.0, soc[0] + float(hass.states.get(plafond).state) / 1000 / 60 / 2.4 * 100 * 0.92)
            hass.states.async_set(niveau, str(round(soc[0])), {"unit_of_measurement": "%"})
            if cas == "redemarrage" and horloge[0] == depart + timedelta(minutes=20):
                orch.fullcharge = FullChargeTracker(orch.fullcharge.dump())
                orch.fc_action = None
                await orch.async_update_plan()
            if minute % 15 == 14:
                await orch.async_update_plan()
            await orch._control_tick()
            releve.append((horloge[0], hass.states.get(mode).state, float(hass.states.get(plafond).state)))
    charge = [r for r in releve if r[1] == "grid_charge"]
    assert orch.fullcharge.request == "auto" and orch.fullcharge.at is None
    if cas == "pilotage_coupe":
        assert not charge and soc[0] == 55
    else:
        assert depart <= charge[0][0] <= depart + timedelta(minutes=1), charge[0]
        assert {r[2] for r in charge} == {1200.0}
        assert soc[0] >= 99.4
        duree = charge[-1][0] - charge[0][0]
        assert timedelta(minutes=50) < duree < timedelta(minutes=70), duree
        assert len(charge) == duree.total_seconds() / 60 + 1  # une seule charge, sans coupure
        assert releve[-1][1] != "grid_charge" and releve[-1][2] == 2400
    orch.auto_control = False
    await _decharger(hass, entry)


# ---------------------------------------------------------------- v1.5.0 (spécification 1.7.0)
JOURS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
MESSAGES = {"morning_advice": True, "morning_when": "time", "morning_time": "07:30:00", "morning_days": JOURS,
            "morning_only_useful": True, "monthly_report": True, "drift_alerts": True}


def _services_fictifs(hass: HomeAssistant, ia_reponse=None):
    """Notification, SMS (ancien service) et tâche IA fictifs ; renvoie la liste des appels."""
    import asyncio

    from homeassistant.core import SupportsResponse

    appels: list[tuple[str, str, dict]] = []

    async def notif(call):
        appels.append(("notify", call.service, dict(call.data)))

    async def ia(call):
        appels.append(("ai_task", call.service, dict(call.data)))
        rep = ia_reponse(call.data["instructions"]) if ia_reponse else "Texte"
        if rep == "lent":
            await asyncio.sleep(1)
        if isinstance(rep, Exception):
            raise rep
        return {"conversation_id": "x", "data": rep}

    hass.services.async_register("notify", "telephone", notif)
    hass.services.async_register("notify", "sms_test", notif)
    hass.services.async_register("ai_task", "generate_data", ia, supports_response=SupportsResponse.ONLY)
    return appels


async def _regler_messages(hass: HomeAssistant, entry, ia: str | None, canaux: dict | None):
    opts = hass.config_entries.options
    r = await opts.async_init(entry.entry_id)
    r = await opts.async_configure(r["flow_id"], {"next_step_id": "notifications"})
    r = await opts.async_configure(r["flow_id"], {"notify_service": "notify.telephone", "notify_level": "alerts"})
    await hass.async_block_till_done()
    r = await opts.async_init(entry.entry_id)
    r = _ecran(await opts.async_configure(r["flow_id"], {"next_step_id": "messages"}), "messages")
    data = dict(MESSAGES)
    if ia:
        data["ai_task_entity"] = ia
    if canaux is None:
        r = await opts.async_configure(r["flow_id"], data)
    else:
        r = _ecran(await opts.async_configure(r["flow_id"], {**data, "sms_entity": "notify.sms_test"}), "message_channels")
        r = await opts.async_configure(r["flow_id"], canaux)
    assert r["type"] is FlowResultType.CREATE_ENTRY, r
    await hass.async_block_till_done()
    return hass.config_entries.async_get_entry(entry.entry_id)


async def test_v150_sans_sms_ni_ia(hass: HomeAssistant) -> None:
    """Sans canal SMS : pas d'écran des canaux ; sans IA : texte fixe ; rien les jours sans rien à faire."""
    _environnement(hass)
    appels = _services_fictifs(hass)
    entry = await _assistant(hass)
    entry = await _regler_messages(hass, entry, None, None)
    assert entry.options["channel_alerts"] == "notification" and not entry.options.get("sms_entity")
    orch = entry.runtime_data

    from custom_components.chef_orchestre_energie import messages as M

    with patch.object(type(orch.messenger), "morning_facts", lambda self, now: M.MorningFacts(solar_kwh=0.5, soc=40)):
        assert await orch.messenger.async_morning() is None  # rien à faire : pas de message
        assert not appels
        await hass.services.async_call(DOMAIN, "send_message", {"message": "morning"}, blocking=True)
    assert [a[1] for a in appels] == ["telephone"], appels
    assert appels[0][2]["message"] == "Little sun: 0.5 kWh expected." and appels[0][2]["title"] == "SEE – advice of the day"
    ents = _entites(hass, entry)
    conseil = next(e for u, e in ents.items() if u.endswith("_daily_advice"))
    attrs = hass.states.get(conseil).attributes
    assert attrs["by_ai"] is False and attrs["sent"] is True and attrs["sent_at"]
    # v1.5.2 : le conseil envoyé reste dans la liste « Conseils reçus », même remplacé par un jour sans rien à faire
    assert [r["text"] for r in attrs["received"]] == ["Little sun: 0.5 kWh expected."]
    with patch.object(type(orch.messenger), "morning_facts", lambda self, now: M.MorningFacts(solar_kwh=0.4, soc=40)):
        assert await orch.messenger.async_morning() is None
    await hass.async_block_till_done()
    attrs = hass.states.get(conseil).attributes
    assert attrs["sent"] is False and attrs["sent_at"] is None
    assert [r["text"] for r in attrs["received"]] == ["Little sun: 0.5 kWh expected."]
    assert orch.messenger.dump()["messages"]["received"][0]["text"] == "Little sun: 0.5 kWh expected."
    assert any(u.endswith("_monthly_report") for u in ents)
    await _decharger(hass, entry)


async def test_v150_canaux_et_sms(hass: HomeAssistant) -> None:
    """Alerte par SMS, conseil par notification, bilan par SMS court : une fois chacun."""
    _environnement(hass)
    appels = _services_fictifs(hass)
    entry = await _assistant(hass)
    canaux = {"channel_morning": "notification", "channel_monthly": "sms", "channel_drift": "both",
              "channel_plan": "notification", "channel_alerts": "sms"}
    entry = await _regler_messages(hass, entry, None, canaux)
    orch = entry.runtime_data
    await orch._async_send("notify_power_alert", {"limit": "3000 W"})
    assert [a[1] for a in appels] == ["sms_test"], appels
    appels.clear()
    await hass.services.async_call(DOMAIN, "send_message", {"message": "morning"}, blocking=True)
    assert [a[1] for a in appels] == ["telephone"], appels
    appels.clear()
    await hass.services.async_call(DOMAIN, "send_message", {"message": "monthly"}, blocking=True)
    assert [a[1] for a in appels] == ["sms_test"], appels
    sms = appels[0][2]["message"]
    assert len(sms) <= 300 and sms.endswith("Details in the app."), sms
    await _decharger(hass, entry)


async def test_v150_ia_controlee(hass: HomeAssistant, caplog) -> None:
    """Chiffre inventé, IA en erreur ou trop lente : texte fixe et message dans le journal."""
    _environnement(hass)
    reponses = iter(["Sun: 17 kWh expected.", RuntimeError("panne"), "lent", "Sun: 14 kWh today, run things from 11 to 14."])
    appels = _services_fictifs(hass, lambda _i: next(reponses))
    entry = await _assistant(hass)
    entry = await _regler_messages(hass, entry, "ai_task.test", None)
    orch = entry.runtime_data

    from custom_components.chef_orchestre_energie import messages as M

    faits = M.MorningFacts(solar_kwh=14.0, surplus=(11, 14), soc=60)
    fixe = M.morning_text(faits, "en")
    with patch.object(type(orch.messenger), "morning_facts", lambda self, now: faits), \
         patch("custom_components.chef_orchestre_energie.messages.AI_TIMEOUT_S", 0.05):
        for _ in range(3):
            await orch.messenger.async_morning(force=True)
            assert orch.messenger.advice["text"] == fixe and orch.messenger.advice["ai"] is False
        await orch.messenger.async_morning(force=True)
    assert orch.messenger.advice["ai"] is True
    assert orch.messenger.advice["text"] == "Sun: 14 kWh today, run things from 11 to 14."
    journal = caplog.text
    assert "absents des données" in journal and "IA indisponible" in journal and "trop lente" in journal
    envoyes = [a[2]["instructions"] for a in appels if a[0] == "ai_task"]
    assert len(envoyes) == 4
    for texte in envoyes:
        assert hass.config.location_name not in texte and str(hass.config.latitude) not in texte
    await _decharger(hass, entry)


async def test_v150_anonymisation_derive_et_outils(hass: HomeAssistant, caplog) -> None:
    """Nom d'appareil jamais envoyé ; vrai nom dans le message reçu ; une alerte par mois ; outil cout."""
    from datetime import timedelta

    from homeassistant.helpers import area_registry as ar
    from homeassistant.helpers import llm
    from homeassistant.util import dt as dt_util

    _environnement(hass)
    envoyes: list[str] = []

    def ia(instructions):
        envoyes.append(instructions)
        return "[APPAREIL_1] uses 25 % more than last year."

    appels = _services_fictifs(hass, ia)
    ar.async_get(hass).async_create("Chambre des enfants")
    entry = await _assistant(hass)
    entry = await _regler_messages(hass, entry, "ai_task.test", None)
    charges = [{**entry.options.get("loads", entry.data.get("loads"))[0]},
               {"name": "Clim chambre des enfants", "kind": "other", "power_w": 900, "battery_powered": True,
                "energy_sensor": "sensor.clim_energie", "category": "air_conditioning"}]
    hass.config_entries.async_update_entry(entry, options={**entry.options, "loads": charges})
    await hass.async_block_till_done()
    entry = hass.config_entries.async_get_entry(entry.entry_id)
    orch = entry.runtime_data
    messenger = type(orch.messenger)
    maintenant = dt_util.now()

    async def series(self, ids, start, end):
        if "sensor.clim_energie" not in ids:
            return None
        if end > maintenant - timedelta(days=2):  # 30 derniers jours
            return {start + timedelta(hours=h): 32 / 720 for h in range(720)}
        if end < maintenant - timedelta(days=300):  # même saison l'an dernier
            return {start + timedelta(hours=h): 25.6 / 720 for h in range(720)}
        if start.month == 7 and end - start <= timedelta(days=31):  # question « cout 2026-07 »
            return {start: 2.0, start + timedelta(hours=1): 3.0}
        return None

    async def prix(self, start, end):
        return {start: 0.2, start + timedelta(hours=1): 0.3}

    with patch.object(messenger, "_series", series), patch.object(messenger, "_prices", prix):
        trouves = await orch.messenger.async_check_drift()
        assert len(trouves) == 1 and trouves[0]["pct"] == 25
        assert await orch.messenger.async_check_drift() == []  # pas deux alertes dans le mois
        # Outil de l'assistant (I4) : coût de la climatisation en juillet, sans rien commander
        from custom_components.chef_orchestre_energie.messenger import CostTool

        appels_avant = len(appels)
        rep = await CostTool(orch.messenger).answer({"periode": "2026-07", "appareil": "A/C"})
        assert rep["appareil"] == "air conditioning" and rep["energie_kwh"] == 5.0 and rep["cout_eur"] == 1.3, rep
        assert "Clim" not in str(rep) and len(appels) == appels_avant

    assert len(envoyes) == 1
    assert "[APPAREIL_" in envoyes[0] and "air conditioning" in envoyes[0]
    assert "Clim" not in envoyes[0] and "enfants" not in envoyes[0].lower()
    recus = [a[2]["message"] for a in appels if a[1] == "telephone"]
    assert recus == ["Clim chambre des enfants uses 25 % more than last year."], recus

    # Nom de pièce glissé dans les données : rien n'est envoyé, texte fixe
    texte, par_ia = await orch.messenger.compose("morning", {"note": "Chambre des enfants"}, "fixe", orch.messenger.anonymizer([]))
    assert (texte, par_ia) == ("fixe", False) and len(envoyes) == 1
    assert "donnée personnelle" in caplog.text
    # API déclarée pour les agents de conversation
    assert any(a.name == "Énergie – SEE" for a in llm.async_get_apis(hass))
    await _decharger(hass, entry)


async def test_v160_stockage_et_forcages(hass: HomeAssistant) -> None:
    """v1.6.0 : réserve, niveaux, puissances, « Charger la batterie » et « Chauffer l'eau »."""
    from pytest_homeassistant_custom_component.common import async_mock_service

    from homeassistant.exceptions import ServiceValidationError

    dev = _environnement(hass)
    reg = er.async_get(hass)
    bat = hass.config_entries.async_entries("zendure_local")[0]
    for key, state, attrs in (
        ("charge_power_limit", "2400", {"max": 2400}), ("discharge_power_limit", "2400", {"max": 2400}),
        ("excluded_power", "0", {"max": 12000}), ("peak_limit", "0", {"max": 12000, "measured_on": "total"}),
        ("charge_power_min", "0", {"max": 2400}), ("discharge_power_min", "0", {"max": 2400}),
    ):
        ent = reg.async_get_or_create(
            "number", "zendure_local", f"TESTSN0001_{key}", config_entry=bat, device_id=dev,
            translation_key=key, suggested_object_id=f"batterie_test_{key}")
        hass.states.async_set(ent.entity_id, state, attrs)
    entry = await _assistant(hass)  # avant le routeur, qui ajouterait un écran
    f1 = MockConfigEntry(domain="f1atb_routeur", title="Routeur test", unique_id="ROUTEUR1")
    f1.add_to_hass(hass)
    rdev = dr.async_get(hass).async_get_or_create(
        config_entry_id=f1.entry_id, identifiers={("f1atb_routeur", "ROUTEUR1")}, name="Routeur test").id
    for key, domain, state, attrs in (
        ("connected", "binary_sensor", "on", {}), ("control_enabled", "binary_sensor", "on", {}),
        ("routed_power", "sensor", "0", {"unit_of_measurement": "W"}),
        ("water_temperature", "sensor", "35", {"unit_of_measurement": "°C"}),
        ("water_heater_power", "sensor", "2000", {"unit_of_measurement": "W"}),
        ("force_opening", "number", "100", {"min": 5, "max": 100}),
    ):
        ent = reg.async_get_or_create(
            domain, "f1atb_routeur", f"ROUTEUR1_{key}", config_entry=f1, device_id=rdev,
            translation_key=key, suggested_object_id=f"routeur_test_{key}")
        hass.states.async_set(ent.entity_id, state, attrs)

    hass.config_entries.async_update_entry(
        entry, options={**entry.options, "subscribed_kva": 9,
                        "routers": [{"device_id": rdev, "name": "Ballon", "usage": "water_heater"}]})
    await hass.async_block_till_done()
    orch = entry.runtime_data
    ents = _entites(hass, entry)
    ent = {k: next(e for u, e in ents.items() if u.endswith(f"_{k}")) for k in (
        "reserve", "reserve_soc", "level_max", "charge_power_max", "charge_power_min", "auto_control", "night_plan")}

    # Réglages : cohérence vérifiée, valeurs « sans effet »
    assert hass.states.get(ent["reserve"]).state == "off"
    assert float(hass.states.get(ent["charge_power_max"]).state) == 2400
    await hass.services.async_call("number", "set_value", {"entity_id": ent["reserve_soc"], "value": 40}, blocking=True)
    await hass.services.async_call("switch", "turn_on", {"entity_id": ent["reserve"]}, blocking=True)
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call("number", "set_value", {"entity_id": ent["level_max"], "value": 30}, blocking=True)
    await hass.services.async_call("number", "set_value", {"entity_id": ent["charge_power_max"], "value": 1500}, blocking=True)
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call("number", "set_value", {"entity_id": ent["charge_power_min"], "value": 1600}, blocking=True)
    with pytest.raises(ServiceValidationError):  # pilotage coupé : refus expliqué
        await hass.services.async_call(DOMAIN, "force_charge", {"target_soc": 80}, blocking=True)

    # À partir d'ici, les commandes envoyées aux autres intégrations sont notées
    await hass.services.async_call("switch", "turn_on", {"entity_id": ent["auto_control"]}, blocking=True)
    nombres = async_mock_service(hass, "number", "set_value")
    modes = async_mock_service(hass, "select", "select_option")
    routeur = async_mock_service(hass, "f1atb_routeur", "set_mode")
    prises = async_mock_service(hass, "f1atb_routeur", "set_external_control")
    hass.states.async_set(
        "select.batterie_test_operating_mode", "smart",
        {"options": ["smart", "smart_charge", "grid_charge", "manual", "off"]})

    def ecrit(entite: str) -> list[float]:
        return [c.data["value"] for c in nombres if c.data["entity_id"] == entite]

    await hass.services.async_call(DOMAIN, "force_charge", {"target_soc": 80, "power_w": 1000}, blocking=True)
    await hass.async_block_till_done()
    assert modes[-1].data["option"] == "grid_charge"
    assert ecrit("number.batterie_test_charge_target_soc")[-1] == 80
    assert ecrit("number.batterie_test_charge_power_limit")[-1] == 1000  # au-dessus de toute autre limite
    assert ecrit("number.batterie_test_peak_limit")[-1] == 8500  # 95 % de 9 kVA
    attrs = hass.states.get(ent["night_plan"]).attributes
    assert attrs["forcing"]["battery"]["running"] and attrs["forcing"]["water"] is None
    assert attrs["storage"]["reserve_on"] and attrs["heaters"][0]["power_adjustable"]

    await hass.services.async_call(DOMAIN, "force_heating", {"temperature": 50, "power_w": 1000}, blocking=True)
    await hass.async_block_till_done()
    assert routeur[-1].data["mode"] == "forced" and prises
    assert ecrit("number.routeur_test_force_opening") == [50]
    hass.states.async_set("number.routeur_test_force_opening", "50", {"min": 5, "max": 100})

    # Température et niveau atteints : tout revient comme avant
    hass.states.async_set(
        "select.batterie_test_operating_mode", "grid_charge",
        {"options": ["smart", "smart_charge", "grid_charge", "manual", "off"]})
    hass.states.async_set("sensor.routeur_test_water_temperature", "50", {"unit_of_measurement": "°C"})
    hass.states.async_set("sensor.batterie_test_electric_level", "80", {"unit_of_measurement": "%"})
    await orch._control_tick()
    await hass.async_block_till_done()
    assert ecrit("number.routeur_test_force_opening") == [50, 100]
    assert not orch.forces and routeur[-1].data["mode"] == "off"  # batteries d'abord, gestion automatique
    # Sans prévision ni tarif : la charge ne continue pas toute seule, la puissance voulue revient
    assert modes[-1].data["option"] == "smart" and not orch.force_return
    assert ecrit("number.batterie_test_charge_power_limit")[-1] == 1500
    assert orch.force_last["water"]["reason"] == "done"

    # v1.7.0 : surplus solaire seulement, jamais de charge réseau ni de marche forcée
    orch._sun_up = lambda: True
    hass.states.async_set("sensor.routeur_test_water_temperature", "35", {"unit_of_measurement": "°C"})
    hass.states.async_set("sensor.batterie_test_electric_level", "50", {"unit_of_measurement": "%"})
    await hass.services.async_call(
        DOMAIN, "force_charge", {"target_soc": 80, "power_w": 1000, "solar_only": True}, blocking=True)
    await hass.async_block_till_done()
    assert modes[-1].data["option"] == "smart_charge"
    assert ecrit("number.batterie_test_charge_power_limit")[-1] == 1000
    attrs = hass.states.get(ent["night_plan"]).attributes
    assert attrs["forcing"]["battery"]["solar"]
    assert attrs["router_priority"] == "battery_first" and attrs["routers"]  # v1.7.1 : lus par la carte
    await hass.services.async_call(DOMAIN, "cancel_forcing", {"what": "battery"}, blocking=True)
    await hass.async_block_till_done()
    assert modes[-1].data["option"] == "smart"
    ouvertures = len(ecrit("number.routeur_test_force_opening"))
    await hass.services.async_call(
        DOMAIN, "force_heating", {"temperature": 50, "power_w": 1000, "solar_only": True}, blocking=True)
    await hass.async_block_till_done()
    assert routeur[-1].data["mode"] == "solar"
    assert ecrit("number.batterie_test_charge_power_limit")[-1] == 0  # l'eau passe avant la batterie
    assert len(ecrit("number.routeur_test_force_opening")) == ouvertures
    orch._sun_up = lambda: False  # coucher du soleil : la gestion automatique reprend
    await orch._control_tick()
    await hass.async_block_till_done()
    assert not orch.forces and routeur[-1].data["mode"] == "off"
    assert ecrit("number.batterie_test_charge_power_limit")[-1] == 1500
    assert orch.force_last["water"]["reason"] == "no_sun"

    await hass.services.async_call(DOMAIN, "set_card_devices", {"devices": ["sensor.puissance_tableau"]}, blocking=True)
    assert orch.card_devices == ["sensor.puissance_tableau"]
    # Intégration arrêtée : la limite posée au compteur est retirée
    hass.states.async_set("number.batterie_test_peak_limit", "8500", {"max": 12000, "measured_on": "total"})
    await _decharger(hass, entry)
    assert ecrit("number.batterie_test_peak_limit")[-1] == 0


async def test_v180_charger_la_voiture(hass: HomeAssistant, hass_storage) -> None:
    """v1.8.0 : « Charger la voiture » par un suivi de recharge fictif, plan, annulation et suppression."""
    from datetime import timedelta

    from pytest_homeassistant_custom_component.common import async_mock_service

    from homeassistant.exceptions import ServiceValidationError
    from homeassistant.util import dt as dt_util

    dev = _environnement(hass)
    reg = er.async_get(hass)
    bat = hass.config_entries.async_entries("zendure_local")[0]
    for key, valeur, maxi in (("charge_power_limit", "2400", 2400), ("discharge_power_limit", "2400", 2400), ("excluded_power", "0", 12000)):
        ent = reg.async_get_or_create(
            "number", "zendure_local", f"TESTSN0001_{key}", config_entry=bat, device_id=dev,
            translation_key=key, suggested_object_id=f"batterie_test_{key}")
        hass.states.async_set(ent.entity_id, valeur, {"max": maxi})
    entry = await _assistant(hass)
    orch = entry.runtime_data
    with pytest.raises(ServiceValidationError):  # pas de voiture : refus expliqué
        await hass.services.async_call(DOMAIN, "force_car_charge", {"target_soc": 80}, blocking=True)

    voiture = MockConfigEntry(domain="ev_charge_tracker", title="Exemple")
    voiture.add_to_hass(hass)
    vdev = dr.async_get(hass).async_get_or_create(
        config_entry_id=voiture.entry_id, identifiers={("ev_charge_tracker", "exemple")}, name="Exemple").id
    ids = {}
    for domain, key in (("binary_sensor", "en_charge"), ("sensor", "niveau_batterie"), ("sensor", "energie_restante"), ("sensor", "duree_restante")):
        ids[key] = reg.async_get_or_create(
            domain, "ev_charge_tracker", f"exemple_{key}", config_entry=voiture, device_id=vdev,
            translation_key=key, suggested_object_id=f"exemple_{key}").entity_id

    def etat(charge: bool, prise: str, niveau: float = 50) -> None:
        hass.states.async_set("switch.prise_exemple", prise)
        hass.states.async_set("sensor.prise_exemple", "1100" if charge else "0", {"unit_of_measurement": "W"})
        hass.states.async_set(ids["niveau_batterie"], str(niveau), {"unit_of_measurement": "%"})
        hass.states.async_set(ids["energie_restante"], "2.4", {"unit_of_measurement": "kWh"})
        hass.states.async_set(ids["duree_restante"], "72", {"unit_of_measurement": "min"})
        hass.states.async_set(ids["en_charge"], "on" if charge else "off", {
            "plug_switch_entity": "switch.prise_exemple", "plug_power_entity": "sensor.prise_exemple", "has_soc": True,
            "plugged": True, "charge_powers": [700, 1100, 1500, 2000], "display_name": "Exemple", "default_target": 80})

    etat(False, "off")
    departs = async_mock_service(hass, "ev_charge_tracker", "start_charge")
    arrets = async_mock_service(hass, "ev_charge_tracker", "stop_charge")
    async_mock_service(hass, "ev_charge_tracker", "set_charge_power")
    plan = next(e for u, e in _entites(hass, entry).items() if u.endswith("_night_plan"))

    # Départ choisi : dans le plan, rien n'est lancé
    depart = dt_util.now() + timedelta(hours=5)
    await hass.services.async_call(
        DOMAIN, "force_car_charge", {"target_soc": 80, "at": depart, "power_w": 1100, "entity_id": ids["en_charge"]}, blocking=True)
    await hass.async_block_till_done()
    assert not departs and orch.car_planned()[3] == 1100
    prevues = orch._ev_read(dt_util.now())
    assert len(prevues) == 1 and round((prevues[0].end - prevues[0].start).total_seconds() / 60) == 131  # 2,4 kWh à 1100 W
    attrs = hass.states.get(plan).attributes
    assert attrs["cars"][0]["soc"] == 50 and not attrs["forcing"]["car"]["running"]

    # Tout de suite, puis annulé
    await hass.services.async_call(DOMAIN, "force_car_charge", {"target_soc": 80, "power_w": 1100}, blocking=True)
    await hass.async_block_till_done()
    assert departs[-1].data == {"entity_id": ids["en_charge"], "target_soc": 80, "power": 1100}
    etat(True, "on")
    await hass.async_block_till_done()
    await hass.services.async_call(DOMAIN, "cancel_forcing", {"what": "car"}, blocking=True)
    await hass.async_block_till_done()
    assert len(arrets) == 1 and not orch.forces

    # Au surplus : les batteries ne couvrent pas la voiture ; SEE supprimé, la charge est arrêtée
    await hass.services.async_call("switch", "turn_on", {
        "entity_id": next(e for u, e in _entites(hass, entry).items() if u.endswith("_auto_control"))}, blocking=True)
    nombres = async_mock_service(hass, "number", "set_value")
    modes = async_mock_service(hass, "select", "select_option")
    orch._sun_up = lambda: True
    hass.states.async_set("sensor.puissance_tableau", "-100", {"device_class": "power", "unit_of_measurement": "W"})
    await hass.services.async_call(DOMAIN, "force_car_charge", {"target_soc": 80, "solar_only": True}, blocking=True)
    await hass.async_block_till_done()
    assert orch.car_pilot.on and orch._ev_read(dt_util.now()) == []
    assert orch.battery_piloted and orch.ceilings_ok and orch.plan is not None, (orch.auto_control, orch.plan)
    orch.sources_ok = True  # le plan, lui, manque de données : la voiture n'est pas couverte pour autant
    await orch._async_control_battery(dt_util.now())
    exclus = [c.data["value"] for c in nombres if c.data["entity_id"] == "number.batterie_test_excluded_power"]
    assert exclus and exclus[-1] == 1100
    hass.states.async_set("number.batterie_test_excluded_power", "1100", {"max": 12000})
    await hass.services.async_call(DOMAIN, "cancel_forcing", {"what": "car"}, blocking=True)
    await hass.async_block_till_done()
    orch.sources_ok = True
    await orch._async_control_battery(dt_util.now())
    exclus = [c.data["value"] for c in nombres if c.data["entity_id"] == "number.batterie_test_excluded_power"]
    assert exclus[-1] == 0 and len(arrets) == 2  # rendue à la fin, même sans plan
    await hass.services.async_call(DOMAIN, "force_car_charge", {"target_soc": 80, "battery_help": True}, blocking=True)
    await hass.async_block_till_done()
    # Choix assumé : la batterie retenue par le plan est remise en mode intelligent, même sans prévision
    mode = "select.batterie_test_operating_mode"
    hass.states.async_set(mode, "smart_charge", {"options": ["smart", "smart_charge", "grid_charge", "off"]})
    orch.sources_ok = True
    assert orch.forces["car"].solar and orch.car_on_battery
    await orch._async_control_battery(dt_util.now())
    assert [c.data["option"] for c in modes if c.data["entity_id"] == mode][-1] == "smart"
    assert await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert len(arrets) == 3


async def test_v161_mise_a_jour_depuis_la_160(hass: HomeAssistant, hass_storage) -> None:
    """v1.6.1 : options inutiles retirées, sans perdre la réserve ni toucher aux autres réglages."""
    _environnement(hass)
    entry = await _assistant(hass)
    cle = f"{DOMAIN}.{entry.entry_id}"
    avant = _entites(hass, entry)
    for memorisee, attendue in ((None, 35), (60, 60)):
        await _decharger(hass, entry)
        # Tel que la 1.6.0 l'a laissé ; sans valeur mémorisée, l'option donne la réserve
        if memorisee is None:
            hass_storage[cle]["data"].pop("reserve_soc")
        else:
            hass_storage[cle]["data"]["reserve_soc"] = memorisee
        hass.config_entries.async_update_entry(
            entry, options={**entry.options, "margin": 15, "reserve_soc": 35, "gauge_warn": 80, "gauge_crit": 95})
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        assert entry.runtime_data.reserve_soc == attendue
        assert hass_storage[cle]["data"]["reserve_soc"] == attendue
        assert not {"reserve_soc", "gauge_warn", "gauge_crit"} & {*entry.data, *entry.options}
        assert entry.options["margin"] == 15
        assert _entites(hass, entry) == avant
        # Encore là au démarrage suivant
        assert await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done()
        assert entry.runtime_data.reserve_soc == attendue

    # Écran Puissance sans les seuils de l'ancienne jauge
    opts = hass.config_entries.options
    r = await opts.async_init(entry.entry_id)
    r = _ecran(await opts.async_configure(r["flow_id"], {"next_step_id": "power"}), "power")
    assert not {"gauge_warn", "gauge_crit"} & {str(k) for k in r["data_schema"].schema}
    r = await opts.async_configure(r["flow_id"], {"margin": 12, "three_phase": False})
    assert r["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert entry.options["margin"] == 12
    await _decharger(hass, entry)


async def test_v161_service_retire_et_suppression(hass: HomeAssistant, hass_storage) -> None:
    """v1.6.1 : scripts restants nommés puis oubliés ; intégration supprimée, plus rien d'elle."""
    from datetime import timedelta

    from homeassistant.helpers import issue_registry as ir
    from homeassistant.setup import async_setup_component
    from homeassistant.util import dt as dt_util
    from pytest_homeassistant_custom_component.common import async_fire_time_changed

    ancien = {"action": "chef_orchestre_energie.plan_usage", "data": {"energy_kwh": 1}}
    voisin = {"action": "chef_orchestre_energie.recalculate"}
    assert await async_setup_component(hass, "script", {"script": {
        "ancien_test": {"alias": "Ancien test", "sequence": [
            {"if": [{"condition": "template", "value_template": "{{ true }}"}], "then": [ancien]}]},
        "voisin_test": {"alias": "Voisin test", "sequence": [voisin]}}})
    assert await async_setup_component(hass, "automation", {"automation": [
        {"id": "a1", "alias": "Auto test", "triggers": [{"trigger": "event", "event_type": "essai"}],
         "actions": [ancien]}]})
    _environnement(hass)
    entry = await _assistant(hass)
    registre = ir.async_get(hass)
    issue_id = f"{entry.entry_id}_removed_service"
    message = registre.async_get_issue(DOMAIN, issue_id)
    assert message is not None and message.translation_key == "removed_service"
    noms = message.translation_placeholders["users"]
    assert "Ancien test (script.ancien_test)" in noms and "Auto test (automation.auto_test)" in noms
    assert "voisin" not in noms.lower()
    assert hass.states.get("script.ancien_test") and hass.states.get("automation.auto_test")  # jamais touchés

    # Supprimés par l'utilisateur : le message part seul
    with patch("homeassistant.config.load_yaml_config_file", return_value={"script": {}, "automation": []}):
        await hass.services.async_call("script", "reload", blocking=True)
        await hass.services.async_call("automation", "reload", blocking=True)
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=16))
    await hass.async_block_till_done()
    assert registre.async_get_issue(DOMAIN, issue_id) is None

    # Suppression de SEE : données enregistrées, messages et entités partent
    entry.runtime_data._issue("essai", True, "battery_degraded")
    await entry.runtime_data.async_save_now()
    assert f"{DOMAIN}.{entry.entry_id}" in hass_storage
    entry.runtime_data._save()  # écriture en attente au moment de la suppression
    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(minutes=40))
    await hass.async_block_till_done()
    assert f"{DOMAIN}.{entry.entry_id}" not in hass_storage
    assert not [i for d, i in registre.issues if d == DOMAIN]
    assert not _entites(hass, entry)


async def test_v162_usure_lue_par_cycle(hass: HomeAssistant) -> None:
    """v1.6.2 : le coût de stockage, qui bondit quand la batterie sert peu, n'est jamais pris pour une usure."""
    _environnement(hass)
    entry = await _assistant(hass)
    orch = entry.runtime_data
    hass.config_entries.async_update_entry(entry, options={**entry.options, "wear_source": "solar_payback", "wear": 0.021})
    await hass.async_block_till_done()
    orch = entry.runtime_data
    bilan = MockConfigEntry(domain="solar_payback", title="Bilan test")
    bilan.add_to_hass(hass)
    reg = er.async_get(hass)

    def capteur(batterie: str, cle: str, valeur: str, capacite: float) -> str:
        ent = reg.async_get_or_create("sensor", "solar_payback", f"{batterie}_{cle}", config_entry=bilan, translation_key=cle)
        hass.states.async_set(ent.entity_id, valeur, {"usable_capacity": capacite, "unit_of_measurement": "EUR/kWh"})
        return ent.entity_id

    # Rentabilité d'avant la 1.0.5 : coût de stockage seul, la valeur saisie sert
    capteur("b1", "storage_cost", "0.44", 4.0)
    assert orch._wear() == 0.021 and orch.wear_source == "manual"
    # Mise à jour de la Rentabilité pendant que SEE tourne : trouvée sans redémarrage
    b1 = capteur("b1", "cycle_wear", "0.04", 4.0)
    assert orch._wear() == 0.04 and orch.wear_source == "solar_payback"
    # Pas encore calculée : valeur saisie, puis retour à la lecture
    hass.states.async_set(b1, "unavailable")
    assert orch._wear() == 0.021 and orch.wear_source == "manual"
    capteur("b1", "cycle_wear", "0.04", 4.0)
    assert orch._wear() == 0.04
    # Choix « Saisie » respecté
    hass.config_entries.async_update_entry(entry, options={**entry.options, "wear_source": "manual", "wear": 0.033})
    await hass.async_block_till_done()
    assert entry.runtime_data._wear() == 0.033 and entry.runtime_data.wear_source == "manual"
    await _decharger(hass, entry)
