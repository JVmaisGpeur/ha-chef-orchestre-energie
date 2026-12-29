"""v1.6.0 : liaison entre réglages, forçages et appareils (storage_control.py), sans Home Assistant.

Home Assistant est remplacé par quelques bouchons ; le chargement réel est testé par la CI.
"""

import asyncio
import importlib
import sys
import types
from datetime import datetime, timedelta, timezone

import pytest

from conftest import BASE

T0 = datetime(2026, 11, 24, 14, tzinfo=timezone.utc)
CONTRAT, OUV, MINC = "number.contrat", "number.ouverture", "number.min_charge"


class Refus(Exception):
    def __init__(self, translation_domain=None, translation_key=None):
        super().__init__(translation_key)


@pytest.fixture
def sc(monkeypatch):
    """Le module réel, chargé dans un faux paquet avec les bouchons de Home Assistant."""
    ha = {n: types.ModuleType(n) for n in ("homeassistant", "homeassistant.exceptions", "homeassistant.util", "homeassistant.util.dt")}
    ha["homeassistant.exceptions"].ServiceValidationError = Refus
    dt = ha["homeassistant.util.dt"]
    dt.clock = T0
    dt.now, dt.as_local = (lambda: dt.clock), (lambda t: t)
    ha["homeassistant.util"].dt = dt
    pkg = types.ModuleType("coe_pkg")
    pkg.__path__ = [str(BASE)]
    src = types.ModuleType("coe_pkg.sources")

    def value(hass, eid):
        v = hass.values.get(eid)
        return None if v is None else float(v)

    src.state_float = src.power_w = value
    src.state_str = lambda hass, eid: hass.values.get(eid)
    src.device_name = lambda hass, dev: dev
    src.find_entities = lambda *a, **k: {}
    src.ev_vehicles = lambda hass, domain, keys: hass.cars
    pkg.sources = src
    for name, mod in {**ha, "coe_pkg": pkg, "coe_pkg.sources": src}.items():
        monkeypatch.setitem(sys.modules, name, mod)
    mod = importlib.import_module("coe_pkg.storage_control")
    yield mod
    for name in [n for n in sys.modules if n.startswith("coe_pkg")]:
        sys.modules.pop(name)


class Hass:
    def __init__(self):
        self.values, self.attrs, self.calls = {}, {}, []
        self.cars = []  # voitures du suivi de recharge (test_voiture.py)
        self.states = types.SimpleNamespace(
            get=lambda e: types.SimpleNamespace(state=self.values[e], attributes=self.attrs.get(e, {})) if e in self.values else None)
        self.services = types.SimpleNamespace(async_call=self._call, has_service=lambda d, s: bool(self.cars))

    async def _call(self, _domain, _service, data, blocking=False):
        self.calls.append((data["entity_id"], data["value"]))
        self.values[data["entity_id"]] = data["value"]


def see(sc, **values):
    class See(sc.StorageMixin):
        battery_piloted = auto_control = sources_ok = ceilings_ok = e2_ok = True
        calibrating_units, fc_action, plan, _battery_mode = [], None, None, None
        reserve_soc, subscribed_kva = 40.0, 6
        user_soc = {"min": 5, "max": 100}
        soleil = True

        def __init__(self):
            self.hass = Hass()
            self.saved, self.sent, self.plans = 0, [], 0
            self.cfg = {"three_phase": False, "loads": [], "battery_device_id": "bat"}
            self.battery_entities = {"electric_level": "soc", "battery_power": "pbat"}
            self.ceiling_entities = {"charge_power_limit": "capc", "discharge_power_limit": "capd"}
            self.routers = [{"device_id": "r1", "name": "Ballon"}]
            self.router_control = {"r1": True}
            self.router_entities = {"r1": {
                "connected": "conn", "water_temperature": "temp", "routed_power": "routed", "force_opening": OUV}}
            self._store = types.SimpleNamespace(async_save=self._async_save)
            self.router_decisions, self.router_status = {}, []
            self._storage_init()
            self.peak_entity = CONTRAT
            self.min_entities = {"charge_power_min": MINC, "discharge_power_min": "min_decharge"}
            self.hass.values.update({
                "soc": 60, "pbat": 0, "conn": "on", "temp": 30, "routed": 2000, OUV: 100, CONTRAT: 0, "tableau": 500, **values})
            self.hass.attrs[CONTRAT] = {"measured_on": "total"}

        async def _async_save(self, data):
            self.saved += 1

        def _sun_up(self):
            return self.soleil

        def _dump(self):
            return self._storage_dump()

        def _save(self):
            self.saved += 1

        def _notify_listeners(self):
            pass

        async def async_update_plan(self):
            self.plans += 1
            await self._async_step_forces(sys.modules["homeassistant.util.dt"].now())

        async def _async_send(self, key, _values):
            self.sent.append(key)

        def _entity_max(self, eid):
            return {"capc": 2400.0, "capd": 2400.0, CONTRAT: 12000.0}.get(eid)

        def _router_power_w(self, dev, ents):
            return 2000.0

        @property
        def board_power_w(self):
            return self.hass.values.get("tableau")

    return See()


run = asyncio.run


def clock(minutes):
    sys.modules["homeassistant.util.dt"].clock = T0 + timedelta(minutes=minutes)
    return T0 + timedelta(minutes=minutes)


# ---------------------------------------------------------------- réglages
def test_reglages_coherents(sc):
    o = see(sc)
    run(o.async_set_reserve(True))
    with pytest.raises(Refus, match="level_order"):
        run(o.async_set_level_max(40))
    run(o.async_set_level_max(80))
    assert o.levels.level_max_until == T0.replace(hour=22, minute=55)
    with pytest.raises(Refus, match="level_order"):
        run(o.async_set_reserve_soc(85))
    run(o.async_set_level_max(100))
    assert o.levels.level_max_until is None
    run(o.async_set_reserve_soc(100))  # tout garder reste possible
    run(o.async_set_power("charge_power_min", 300))
    with pytest.raises(Refus, match="power_order"):
        run(o.async_set_power("charge_power_max", 250))
    run(o.async_set_power("charge_power_max", 2400))
    assert o.levels.charge_power_max is None and o.power_setting("charge_power_max") == 2400
    run(o.async_set_power("charge_power_min", 0))
    assert o.levels.charge_power_min is None and o.power_setting("charge_power_min") == 0


def test_zendure_ancien_reglages_indisponibles(sc):
    o = see(sc)
    o.min_entities = {}
    assert o.power_top("charge_power_min") is None and o.power_top("charge_power_max") == 2400
    o.ceilings_ok = False
    assert o.power_top("charge_power_max") is None


def test_niveau_maximum_ne_bloque_pas_une_charge_demandee(sc):
    o = see(sc, soc=80)
    o.levels.level_max = 80.0
    assert o._update_level_hold()
    o.force_state["battery"] = "run"
    assert not o._update_level_hold()
    o.force_state.clear()
    o.fc_action = "now"
    assert not o._update_level_hold()


def test_sous_le_minimum(sc):
    assert see(sc, soc=4).below_min and not see(sc, soc=5).below_min


# ---------------------------------------------------------------- limite du contrat
def test_contrat_pose_puis_retire(sc):
    o = see(sc)
    run(o._async_sync_peak())
    assert o.hass.calls == [] and o.peak_state == "off"
    o.levels.reserve_on = True
    run(o._async_sync_peak())
    run(o._async_sync_peak())
    assert o.hass.calls == [(CONTRAT, 5700.0)] and o.peak_state == "on"
    o.subscribed_kva = 9  # contrat changé
    run(o._async_sync_peak())
    assert o.hass.calls[-1] == (CONTRAT, 8500.0)
    run(o._async_sync_peak(release=True))
    assert o.hass.calls[-1] == (CONTRAT, 0.0) and o.peak_written is None


def test_contrat_choix_de_l_utilisateur_jamais_ecrase(sc):
    o = see(sc, **{CONTRAT: 4000})
    o.levels.reserve_on = True
    run(o._async_sync_peak())
    run(o._async_sync_peak(release=True))
    assert o.hass.calls == [] and o.peak_written is None
    o = see(sc)
    o.levels.reserve_on = True
    run(o._async_sync_peak())
    o.hass.values[CONTRAT] = 4500  # changée par l'utilisateur après la pose
    run(o._async_sync_peak())
    assert o.peak_state == "user"
    run(o._async_sync_peak(release=True))
    assert o.hass.values[CONTRAT] == 4500


def test_contrat_retire_apres_un_redemarrage(sc):
    o = see(sc)
    o.levels.reserve_on = True
    run(o._async_sync_peak())
    p = see(sc, **{CONTRAT: 5700})
    p._storage_restore(o._storage_dump())
    p.levels.reserve_on = False
    run(p._async_sync_peak())
    assert p.hass.values[CONTRAT] == 0


# ---------------------------------------------------------------- charge demandée
def test_charge_demandee_du_depart_a_la_fin(sc):
    o = see(sc)
    run(o.async_force_charge(80, T0 + timedelta(minutes=30), 1000))
    assert o.battery_forced is None and o.forces["battery"].power_w == 1000
    assert run(o._async_step_forces(clock(30))) and o.battery_forced.target == 80
    assert not run(o._async_step_forces(clock(31)))
    o.hass.values["soc"] = 80
    assert run(o._async_step_forces(clock(90)))
    assert o.battery_forced is None and o.force_last["battery"]["reason"] == "done"
    run(o._async_notify_forces())
    assert o.sent == []  # fini normalement : pas de message


def test_charge_refusee_ou_bornee(sc):
    o = see(sc)
    with pytest.raises(Refus, match="force_already_there"):
        run(o.async_force_charge(60))
    with pytest.raises(Refus, match="force_bad_time"):
        run(o.async_force_charge(80, T0 - timedelta(hours=1)))
    o.user_soc = {"min": 5, "max": 90}
    run(o.async_force_charge(100, power_w=2400))
    assert (o.forces["battery"].target, o.forces["battery"].power_w) == (90, None)
    o.battery_piloted = False
    with pytest.raises(Refus, match="force_needs_battery_control"):
        run(o.async_force_charge(80))
    assert run(o._async_step_forces(clock(1))) and not o.forces  # gestion coupée : forçage annulé


def test_depart_manque_previent(sc):
    o = see(sc)
    run(o.async_force_charge(80, T0 + timedelta(minutes=5)))
    assert run(o._async_step_forces(clock(200)))
    run(o._async_notify_forces())
    assert o.sent == ["notify_force_missed_battery"]


# ---------------------------------------------------------------- chauffe demandée
def test_chauffe_et_ouverture_rendue(sc):
    o = see(sc)
    run(o.async_force_heating(50, power_w=1000))
    dec = o._water_decision("r1")
    assert dec.force and dec.no_discharge and dec.reason == "forced_heat"
    run(o._async_apply_opening("r1"))
    run(o._async_apply_opening("r1"))
    assert o.hass.calls == [(OUV, 50.0)]
    o.hass.values["temp"] = 50
    run(o._async_step_forces(clock(60)))
    assert o.hass.calls[-1] == (OUV, 100.0) and not o.opening_memo and o._water_decision("r1") is None


def test_ouverture_changee_par_l_utilisateur_respectee(sc):
    o = see(sc)
    run(o.async_force_heating(50, power_w=1000))
    run(o._async_apply_opening("r1"))
    o.hass.values[OUV] = 70
    run(o.async_cancel_forcing())
    assert o.hass.values[OUV] == 70 and not o.opening_memo


def test_ouverture_rendue_apres_redemarrage_ou_routeur_absent(sc):
    o = see(sc)
    run(o.async_force_heating(50, power_w=1000))
    run(o._async_apply_opening("r1"))
    p = see(sc, **{OUV: None})
    p._storage_restore(o._storage_dump())
    p.forces.clear()
    run(p._async_check_openings())
    assert p.opening_memo  # routeur absent : on réessaie
    p.hass.values[OUV] = 50
    run(p._async_check_openings())
    assert p.hass.values[OUV] == 100 and not p.opening_memo


def test_pleine_puissance_aucune_ecriture_dans_le_routeur(sc):
    o = see(sc)
    run(o.async_force_heating(50))
    run(o._async_apply_opening("r1"))
    assert o.hass.calls == []


def test_contrat_presque_atteint_la_chauffe_attend(sc):
    o = see(sc, tableau=5900)
    run(o.async_force_heating(50))
    dec = o._water_decision("r1")
    assert dec.lock and dec.reason == "forced_pause"
    o.hass.values.update(tableau=5000, pbat=2000)  # une charge de batterie cède sa place au ballon
    run(o._async_step_forces(clock(2)))
    assert o._water_decision("r1").force


def test_ballon_exclu_des_batteries_decharge_permise(sc):
    o = see(sc)
    o.cfg["loads"] = [{"router_device_id": "r1", "battery_powered": False}]
    key = sys.modules["coe_pkg.const"]
    o.cfg["loads"] = [{key.LOAD_ROUTER: "r1", key.LOAD_BATTERY: False}]
    run(o.async_force_heating(50))
    assert not o._water_decision("r1").no_discharge


def test_chauffe_refusee(sc):
    o = see(sc, temp=None)
    with pytest.raises(Refus, match="force_no_temperature"):
        run(o.async_force_heating(50))
    o.hass.values["temp"] = 52
    with pytest.raises(Refus, match="force_already_there"):
        run(o.async_force_heating(50))
    o.router_control["r1"] = False
    with pytest.raises(Refus, match="force_needs_router_control"):
        run(o.async_force_heating(60))
    o.routers = []
    with pytest.raises(Refus, match="force_no_router"):
        run(o.async_force_heating(60))


def test_appareils_de_la_carte(sc):
    o = see(sc)
    run(o.async_set_card_devices(["sensor.a", "sensor.b", "sensor.a"]))
    p = see(sc)
    p._storage_restore(o._storage_dump())
    assert p.card_devices == ["sensor.a", "sensor.b"]


def test_contrat_garde_tant_que_la_puissance_souscrite_n_est_pas_lue(sc):
    o = see(sc)
    o.levels.reserve_on = True
    run(o._async_sync_peak())
    p = see(sc, **{CONTRAT: 5700})
    p._storage_restore(o._storage_dump())
    p.subscribed_kva = None  # redémarrage : Tarifs pas encore chargée
    run(p._async_sync_peak())
    assert p.hass.calls == [] and p.hass.values[CONTRAT] == 5700 and p.peak_written == 5700
    p.subscribed_kva = 6
    run(p._async_sync_peak())
    assert p.hass.calls == [] and p.peak_state == "on"


def test_retour_note_apres_une_charge_commencee(sc):
    o = see(sc)
    run(o.async_force_charge(80))
    assert o.force_return is False
    run(o._async_end_force("battery", None))
    assert o.force_return is True
    p = see(sc)
    p._storage_restore(o._storage_dump())
    assert p.force_return is True


# ---------------------------------------------------------------- v1.7.0 : surplus solaire seulement
def test_batterie_au_surplus(sc):
    o = see(sc)
    run(o.async_force_charge(80, power_w=1000, solar=True))
    assert o.battery_forced is None and o.battery_solar.power_w == 1000  # jamais de charge réseau
    assert o.storage_attributes()["forcing"]["battery"]["solar"]
    o.soleil = False
    assert run(o._async_step_forces(clock(120))) and not o.forces
    assert o.force_last["battery"]["reason"] == "no_sun"
    run(o._async_notify_forces())
    assert o.sent == []  # fin normale : montrée dans la carte


def test_eau_au_surplus(sc):
    o = see(sc, routed=0, tableau=5900)
    run(o.async_force_heating(50, power_w=1000, solar=True))
    # ni marche forcée, ni puissance écrite, ni pause pour la limite du contrat
    assert o.forces["water"].power_w is None and o._water_decision("r1") is None
    assert o.water_solar("r1") is not None and o.water_solar("r2") is None
    run(o._async_apply_opening("r1"))
    assert o.hass.calls == []


def test_eau_au_surplus_le_ballon_ne_prend_plus_rien(sc):
    o = see(sc, routed=0, tableau=-800)
    run(o.async_force_heating(50, solar=True))
    regle = importlib.import_module("coe_pkg.router_logic")
    o.router_decisions["r1"] = regle.RouterDecision(True, regle.R_LOCKED)
    assert not o._surplus_refused("r1")  # bloqué par SEE : ce n'est pas un refus
    o.router_decisions["r1"] = regle.RouterDecision(False, regle.R_SUN, solar=True)
    assert o._surplus_refused("r1")
    o.hass.values["tableau"] = 300  # pas de surplus : rien à prendre
    assert not o._surplus_refused("r1")
    o.hass.values["pbat"] = 700  # surplus repris par les batteries : toujours refusé par le ballon
    run(o._async_step_forces(clock(10)))
    run(o._async_step_forces(clock(30)))
    assert not o.forces and o.force_last["water"]["reason"] == "not_taken"
