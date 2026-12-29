"""v1.8.0 : « Charger la voiture » (carcharge.py et car_control.py), avec une maison simulée.

Toutes les valeurs sont inventées."""

import importlib
import types
from datetime import timedelta

import pytest

from conftest import carcharge as C
from test_storage_control import T0, clock, run, sc, see  # noqa: F401 - sc : bouchons de Home Assistant

MIN = timedelta(minutes=1)
PALIERS = [700.0, 1100.0, 1500.0, 2000.0]
VOITURE = "binary_sensor.exemple_en_charge"


# ---------------------------------------------------------------- règles seules
def test_puissances_permises():
    assert C.usable(PALIERS, None, None) == PALIERS
    assert C.usable(PALIERS, 1500, None) == PALIERS[:3]
    assert C.usable(PALIERS, 300, None) == [700.0]  # trop bas : le premier palier
    assert C.usable([], None, 1900) == [1900] and C.usable([], None, None) == [C.DEFAULT_W]


def test_surplus_disponible():
    # maison 300 W, soleil 2000 W : 1700 W pour la voiture, qu'elle charge déjà ou non
    assert C.available_solar(-1700, 0, 0, 0, False) == 1700
    assert C.available_solar(-200, 1500, 0, 0, False) == 1700
    assert C.available_solar(0, 0, 1200, 500, False) == 1700  # pris par la batterie et le ballon
    assert C.available_solar(0, 0, 1200, 500, True) == 500  # batterie d'abord
    assert C.available_solar(0, 1500, -600, 0, False) == 900  # une décharge n'est pas du soleil
    assert C.available_solar(None, 0, 0, 0, False) is None


def test_place_sous_le_contrat():
    assert C.available_contract(5000, 2000, 0, 5700) == 2700
    assert C.available_contract(5000, 0, 1500, 5700) == 2200  # la charge des batteries cède sa place
    assert C.available_contract(None, 0, 0, 5700) is None and C.available_contract(5000, 0, 0, 0) is None


def test_depart_apres_trois_minutes_de_surplus():
    p = C.CarPilot()
    assert p.decide(T0, 1300, PALIERS, True) == (C.KEEP, None)
    assert p.decide(T0 + 2 * MIN, 500, PALIERS, True) == (C.KEEP, None)  # nuage : on recompte
    assert p.decide(T0 + 3 * MIN, 1300, PALIERS, True) == (C.KEEP, None)
    assert p.decide(T0 + 6 * MIN, 1300, PALIERS, True) == (C.START, 1100)
    assert C.CarPilot().decide(T0, None, PALIERS, False) == (C.START, 2000)  # sans surplus : tout de suite
    assert C.CarPilot().decide(T0, None, PALIERS, True) == (C.KEEP, None)  # mesure absente


def test_baisse_vite_monte_rarement():
    p = C.CarPilot(on=True, power_w=1500, changed=T0)
    assert p.decide(T0 + MIN, 900, PALIERS, True) == (C.KEEP, None)  # les mesures ne suivent pas encore
    assert p.decide(T0 + 2 * MIN, 1460, PALIERS, True) == (C.KEEP, None)
    assert p.decide(T0 + 2 * MIN, 1200, PALIERS, True) == (C.SET, 1100)
    assert p.decide(T0 + 4 * MIN, 2500, PALIERS, True) == (C.KEEP, None)
    assert p.decide(T0 + 5 * MIN, 2500, PALIERS, True) == (C.SET, 2000)
    assert p.decide(T0 + 5 * MIN, 2050, PALIERS, True) == (C.KEEP, None)  # pas de va-et-vient
    # puissances apprises légèrement différentes : même palier
    assert p.decide(T0 + 5 * MIN, 1530, [690, 1080, 1520, 1990], True) == (C.KEEP, None)


def test_pause_puis_reprise_dix_minutes_apres():
    p = C.CarPilot(on=True, power_w=1100, changed=T0)
    assert p.decide(T0 + 5 * MIN, 400, PALIERS, True) == (C.SET, 700)
    p.power_w = 700
    assert p.decide(T0 + 7 * MIN, 400, PALIERS, True) == (C.KEEP, None)
    assert p.decide(T0 + 8 * MIN, 400, PALIERS, True) == (C.PAUSE_CAR, None)
    p.switch(T0 + 8 * MIN, False)
    assert p.decide(T0 + 9 * MIN, 2500, PALIERS, True) == (C.KEEP, None)
    assert p.decide(T0 + 17 * MIN, 2500, PALIERS, True) == (C.KEEP, None)
    assert p.decide(T0 + 18 * MIN, 2500, PALIERS, True) == (C.START, 2000)


# ---------------------------------------------------------------- maison simulée
class Maison:
    """Soleil, maison, réseau et suivi de recharge fictifs ; une minute à la fois."""

    def __init__(self, sc, soc=50.0, paliers=PALIERS, **k):  # noqa: F811
        self.o = o = see(sc)
        self.sc, self.soc, self.paliers = sc, soc, paliers
        self.soleil, self.conso, self.batterie, self.minute = 0.0, 300.0, 0.0, 0
        self.prise, self.puissance, self.cible, self.branchee, self.refus = "off", None, None, True, False
        self.ordres = []
        o.hass.cars = [{"en_charge": VOITURE, "niveau_batterie": "soc_voiture", "energie_restante": "reste", "duree_restante": "duree"}]
        o.hass.services.async_call = self._call
        self.publier()

    @property
    def watts(self):
        return (self.puissance or 2000.0) if self.prise == "on" and self.branchee else 0.0

    async def _call(self, domain, service, data, blocking=False):
        if domain != "ev_charge_tracker":
            return
        self.ordres.append((self.minute, service, data.get("power")))
        if self.refus:
            raise RuntimeError("refus simulé")
        if service == "start_charge":
            self.prise, self.cible, self.puissance = "on", data["target_soc"], data.get("power")
        elif service == "set_charge_power":
            self.puissance = data["power"]
        elif service == "stop_charge":
            self.prise = "off"
        self.publier()

    def publier(self):
        v = self.o.hass.values
        v.update({
            VOITURE: "on" if self.watts else "off", "soc_voiture": self.soc, "prise": self.prise, "pvoiture": self.watts,
            "pbat": self.batterie, "tableau": self.conso + self.watts + self.batterie - self.soleil, "reste": 2.4, "duree": 72,
        })
        self.o.hass.attrs[VOITURE] = {
            "plug_switch_entity": "prise", "plug_power_entity": "pvoiture", "has_soc": True, "plugged": True,
            "charge_powers": self.paliers, "display_name": "Exemple", "default_target": 80, "stopping": None}

    def avance(self, minutes, soleil=None):
        if soleil is not None:
            self.soleil = float(soleil)
        for _ in range(minutes):
            self.minute += 1
            self.soc += self.watts / 1000 / 60 / 0.08  # 0,08 kWh par point
            if self.cible and self.cible < 100 and self.soc >= self.cible:
                self.prise = "off"  # arrêt en douceur du suivi
            self.publier()
            run(self.o._async_step_forces(clock(self.minute)))

    def noms(self):
        return [o[1] for o in self.ordres]


def test_charge_au_reseau_jusqu_au_niveau(sc):  # noqa: F811
    m = Maison(sc, soc=70)
    run(m.o.async_force_car(80, power_w=1500))
    assert m.ordres == [(0, "start_charge", 1500.0)] and m.cible == 80
    m.avance(90)
    assert m.noms() == ["start_charge"]  # le suivi a arrêté lui-même, SEE ne coupe rien
    assert not m.o.forces and m.o.force_last["car"]["reason"] == "done"
    assert 80 <= m.soc < 81
    run(m.o._async_notify_forces())
    assert m.o.sent == []


def test_pleine_puissance_sans_limite(sc):  # noqa: F811
    m = Maison(sc)
    run(m.o.async_force_car(80))
    assert m.ordres == [(0, "start_charge", None)]
    assert m.o.car_solar_w() == 0  # les batteries aident comme d'habitude


def test_surplus_suit_le_soleil(sc):  # noqa: F811
    m = Maison(sc)
    m.soleil = 1700
    m.publier()
    run(m.o.async_force_car(80, solar=True))
    assert m.ordres == [] and m.o.storage_attributes()["forcing"]["car"]["paused"]
    m.avance(4)
    assert m.ordres[-1][1:] == ("start_charge", 1100.0)
    assert m.o.car_solar_w() == 1100  # les batteries ne la couvrent pas
    m.avance(10, soleil=2600)
    assert m.ordres[-1][1:] == ("set_charge_power", 2000.0)
    m.avance(2, soleil=1500)
    assert m.ordres[-1][1:] == ("set_charge_power", 1100.0)
    m.avance(8, soleil=400)  # gros nuage : palier bas, puis pause en douceur
    assert [o[1:] for o in m.ordres[-2:]] == [("set_charge_power", 700.0), ("stop_charge", None)]
    assert m.o.car_solar_w() == 0 and m.o.forces["car"].paused
    n = len(m.ordres)
    m.avance(4, soleil=2600)
    assert len(m.ordres) == n  # pause de dix minutes au moins
    m.avance(10)
    assert m.ordres[-1][1:] == ("start_charge", 2000.0)


def test_soleil_changeant_peu_d_ordres(sc):  # noqa: F811
    m = Maison(sc, soc=10)
    run(m.o.async_force_car(100, solar=True))
    for k in range(60):
        m.avance(3, soleil=2400 if k % 2 else 500)
    departs = m.noms().count("start_charge")
    assert departs <= 180 / 13 and m.noms().count("stop_charge") <= departs


def test_coucher_du_soleil(sc):  # noqa: F811
    m = Maison(sc)
    run(m.o.async_force_car(80, solar=True))
    m.avance(5, soleil=2000)
    m.o.soleil = False
    m.avance(1)
    assert m.noms()[-1] == "stop_charge" and m.o.force_last["car"]["reason"] == "no_sun" and not m.o.forces


def test_batterie_demandee_passe_avant(sc):  # noqa: F811
    m = Maison(sc)
    m.batterie, m.soleil = 1500.0, 2000.0  # le soleil va dans la batterie
    m.publier()
    run(m.o.async_force_charge(100, solar=True))
    run(m.o.async_force_car(80, solar=True))
    m.avance(10)
    assert m.ordres == []
    run(m.o.async_cancel_forcing(["battery"]))
    m.avance(4)
    assert m.noms() == ["start_charge"]


def test_limite_du_contrat_baisse_puis_pause(sc):  # noqa: F811
    m = Maison(sc)  # 6 kVA : 5700 W
    m.conso = 3000.0
    m.publier()
    run(m.o.async_force_car(100))
    assert m.ordres == [(0, "start_charge", None)]
    m.conso = 4300.0
    m.avance(1)
    assert m.ordres[-1][1:] == ("set_charge_power", 1100.0)
    m.conso = 5400.0
    m.avance(3)
    assert [o[1:] for o in m.ordres[-2:]] == [("set_charge_power", 700.0), ("stop_charge", None)]
    assert m.o.forces["car"].paused and not m.o.forces["car"].solar
    m.conso = 1000.0
    m.avance(12)
    assert m.noms()[-1] == "start_charge" and not m.o.forces["car"].paused


def test_baisse_refusee_puis_reessayee(sc):  # noqa: F811
    m = Maison(sc)
    m.conso = 3000.0
    m.publier()
    run(m.o.async_force_car(100))
    m.conso, m.refus = 4300.0, True
    m.avance(1)
    assert m.o.car_pilot.power_w == 2000 and m.watts == 2000  # SEE sait que rien n'a baissé
    m.refus = False
    m.avance(2)
    assert m.ordres[-1][1:] == ("set_charge_power", 1100.0) and m.watts == 1100


def test_voiture_sans_reglage_de_puissance(sc):  # noqa: F811
    m = Maison(sc, paliers=[])
    with pytest.raises(Exception, match="force_car_no_power"):
        run(m.o.async_force_car(80, solar=True))
    run(m.o.async_force_car(80, power_w=1000))
    assert m.ordres == [(0, "start_charge", None)] and m.o.forces["car"].power_w is None


def test_annulation_arrete_en_douceur(sc):  # noqa: F811
    m = Maison(sc)
    run(m.o.async_force_car(80))
    run(m.o.async_cancel_forcing(["car"]))
    assert m.noms() == ["start_charge", "stop_charge"] and not m.o.forces
    assert m.o.force_last["car"]["reason"] == "cancelled"


def test_prise_coupee_ailleurs_jamais_rallumee(sc):  # noqa: F811
    m = Maison(sc)
    run(m.o.async_force_car(80))
    m.avance(5)
    m.prise = "off"
    m.avance(30)
    assert m.noms() == ["start_charge"] and m.o.force_last["car"]["reason"] == "cut"
    run(m.o._async_notify_forces())
    assert m.o.sent == []


def test_charge_reprise_ailleurs_pendant_une_pause(sc):  # noqa: F811
    m = Maison(sc)
    run(m.o.async_force_car(80, solar=True))
    m.avance(5, soleil=2000)
    m.avance(8, soleil=0)
    assert m.noms()[-1] == "stop_charge"
    m.prise, n = "on", len(m.ordres)  # l'utilisateur relance depuis la carte du suivi
    m.avance(3)
    assert len(m.ordres) == n and m.o.force_last["car"]["reason"] == "cut"


def test_cable_debranche(sc):  # noqa: F811
    m = Maison(sc)
    m.branchee = False
    run(m.o.async_force_car(80))
    m.avance(12)
    assert m.noms() == ["start_charge", "stop_charge"] and m.o.force_last["car"]["reason"] == "no_charge"
    run(m.o._async_notify_forces())
    assert m.o.sent == ["notify_force_stopped_car"]


def test_depart_refuse_par_le_suivi(sc):  # noqa: F811
    m = Maison(sc)
    m.refus = True
    run(m.o.async_force_car(80))
    m.avance(12)
    assert not m.o.forces and m.o.force_last["car"]["reason"] == "no_charge"
    assert set(m.noms()) == {"start_charge"}


def test_charge_complete_laisse_la_prise(sc):  # noqa: F811
    m = Maison(sc, soc=95)
    run(m.o.async_force_car(100))
    m.avance(5)
    m.branchee = False  # la voiture a fini : plus rien n'est pris
    m.avance(10)
    assert m.noms() == ["start_charge"] and m.prise == "on"
    assert m.o.force_last["car"]["reason"] == "done"


def test_deja_en_charge_reprise_au_surplus(sc):  # noqa: F811
    m = Maison(sc)
    m.prise = "on"
    m.publier()
    run(m.o.async_force_car(80, solar=True))  # pas de soleil : palier bas, puis pause
    assert m.ordres == [(0, "start_charge", 700.0)]
    m.avance(8)
    assert m.noms()[-1] == "stop_charge" and "car" in m.o.forces


def test_redemarrage_ne_relance_pas(sc):  # noqa: F811
    m = Maison(sc)
    run(m.o.async_force_car(80, solar=True))
    m.avance(5, soleil=2000)
    garde = m.o._storage_dump()
    n = len(m.ordres)
    m.o._storage_init()
    m.o._storage_restore(garde)
    assert m.o.car_pilot.on
    m.avance(3)
    assert len(m.ordres) == n and m.o.force_state["car"] == "run"


def test_suivi_muet(sc):  # noqa: F811
    m = Maison(sc)
    run(m.o.async_force_car(80))
    m.o.hass.values[VOITURE] = "unavailable"
    run(m.o._async_step_forces(clock(1)))
    assert "car" in m.o.forces
    run(m.o._async_step_forces(clock(12)))
    assert m.o.force_last["car"]["reason"] == "mute"


def test_refus_clairs_et_plan(sc):  # noqa: F811
    m = Maison(sc)
    with pytest.raises(Exception, match="force_already_there"):
        run(m.o.async_force_car(40))
    run(m.o.async_force_car(80, at=T0 + timedelta(hours=9), power_w=1100))
    assert m.ordres == []
    voiture, depart, kwh, watts = m.o.car_planned()
    assert (voiture, depart, watts) == (VOITURE, T0 + timedelta(hours=9), 1100) and kwh == pytest.approx(2.4)
    assert m.o.storage_attributes()["cars"][0]["kwh_per_point"] == 0.08
    m.o.hass.cars = []
    assert m.o.storage_attributes()["cars"] == []
    with pytest.raises(Exception, match="force_no_car"):
        run(m.o.async_force_car(80))


def test_see_supprime_pendant_une_charge_au_surplus(sc):  # noqa: F811
    m = Maison(sc)
    run(m.o.async_force_car(80, solar=True))
    m.avance(5, soleil=2000)
    voiture = importlib.import_module("coe_pkg.car_control")
    run(voiture.async_stop_removed(m.o.hass, m.o._storage_dump()))
    assert m.noms()[-1] == "stop_charge"
    n = len(m.ordres)
    for rien in (None, {}, {"forces": []}):
        run(voiture.async_stop_removed(m.o.hass, rien))
    assert len(m.ordres) == n


# ---------------------------------------------------------------- « Solaire et batteries »
def pas(heures, soleil_kw, conso_kw=0.3):
    """Pas du plan à partir de T0 : soleil constant pendant `heures`, puis plus rien."""
    return [types.SimpleNamespace(start=T0 + 15 * k * MIN, solar_kwh=(soleil_kw if k < heures * 4 else 0) / 4,
                                  consumption_kwh=conso_kw / 4, soc=50) for k in range(96)]


def test_soleil_restant_apres_le_plein():
    # 6 h à 2 kW comptés à 80 %, moins 0,3 kW de maison : 7,8 kWh ; il manque 4 kWh aux batteries
    assert C.refill_spare(pas(6, 2.0), T0, 8, 50, 1.0) == pytest.approx(3.8)
    assert C.refill_spare(pas(6, 2.0), T0 + 180 * MIN, 8, 50, 1.0) == pytest.approx(-0.1)  # plus tard : trop juste
    assert C.refill_spare(pas(6, 0.3), T0, 8, 50, 1.0) == -4  # hiver
    assert C.refill_spare([], T0, 8, 50, 1.0) is None and C.refill_spare(pas(6, 2), T0, 0, 50, 1.0) is None


class MaisonBatterie(Maison):
    """La batterie équilibre la maison, comme Zendure en mode intelligent."""

    def __init__(self, sc, heures=7, prevu=2.5, niveau=60.0, mode="smart"):  # noqa: F811
        self.niveau, self.mode, self.achat = niveau, mode, 0.0
        super().__init__(sc, soc=20)
        o = self.o
        o.plan = types.SimpleNamespace(steps=pas(heures, prevu), soc_min=5.0, forced=None)
        o.efficiency_used = 0.9
        o.battery_entities.update(operating_mode="mode", usable_capacity="cap", max_discharge_power="maxd")
        o.hass.values.update(mode=self.mode, cap=8.0, maxd=2400, capd=2400)
        self.publier()

    def publier(self):
        exclu = self.o.car_solar_w() if hasattr(self, "o") else 0.0
        besoin = self.conso + self.watts - self.soleil
        if besoin > 0:
            self.batterie = -min(2400.0, max(0.0, besoin - exclu)) if self.mode == "smart" and self.niveau > 5 else 0.0
        else:
            self.batterie = min(2400.0, -besoin) if self.niveau < 100 else 0.0
        super().publier()
        self.o.hass.values["soc"] = self.niveau

    def avance(self, minutes, soleil=None):
        for _ in range(minutes):
            super().avance(1, soleil)
            self.niveau = min(100.0, max(0.0, self.niveau + self.batterie / 1000 / 60 / 8 * 100))
            self.achat += max(0.0, self.conso + self.watts + self.batterie - self.soleil) / 60000


def test_midi_en_ete_les_batteries_aident(sc):  # noqa: F811
    m = MaisonBatterie(sc)
    m.soleil = 1500.0
    m.publier()
    run(m.o.async_force_car(100, battery_help=True))
    assert m.o.forces["car"].solar
    m.avance(5)
    assert m.ordres[-1][1:] == ("start_charge", 2000.0) and m.o.car_solar_w() == 0
    assert m.o.storage_attributes()["forcing"]["car"]["helped"] and m.batterie == -800
    n = len(m.ordres)
    m.avance(15, soleil=0)  # gros nuage : la voiture continue sur les batteries
    assert len(m.ordres) == n and m.watts == 2000 and m.achat < 0.02
    m.avance(20, soleil=2500)
    assert len(m.ordres) == n and m.achat < 0.02


def test_les_batteries_cessent_d_aider(sc):  # noqa: F811
    m = MaisonBatterie(sc, heures=5, prevu=2.0, niveau=50)
    m.soleil = 1500.0
    m.publier()
    run(m.o.async_force_car(100, battery_help=True))
    m.avance(5)
    assert m.o.car_pilot.helped and m.watts == 2000
    m.avance(120)  # le soleil restant ne suffit plus à remplir : seulement le surplus
    assert not m.o.car_pilot.helped and m.watts == 1100 and m.o.car_solar_w() == 1100
    assert m.niveau > 35
    m.avance(10, soleil=0)
    assert m.noms()[-1] == "stop_charge"


@pytest.mark.parametrize("cas", ["hiver", "sans_plan", "retenue", "basse", "reserve", "batterie_demandee", "charge_complete", "plafond_zero"])
def test_les_batteries_restent_en_dehors(sc, cas):  # noqa: F811
    m = MaisonBatterie(sc, prevu=0.5 if cas == "hiver" else 2.5, niveau=12 if cas == "basse" else 60.0,
                       mode="smart_charge" if cas == "retenue" else "smart")
    if cas == "sans_plan":
        m.o.plan = None
    elif cas == "reserve":
        m.o.levels.reserve_on, m.o.reserve_soc = True, 55.0
    elif cas == "batterie_demandee":
        run(m.o.async_force_charge(100, solar=True))
    elif cas == "charge_complete":
        m.o.fc_action = "tonight"
    elif cas == "plafond_zero":
        m.o.hass.values["capd"] = 0
    run(m.o.async_force_car(100, battery_help=True))
    m.avance(8, soleil=700)
    assert m.ordres == [] and not m.o.car_pilot.helped


def test_surplus_seul_n_utilise_jamais_les_batteries(sc):  # noqa: F811
    m = MaisonBatterie(sc)
    m.soleil = 1500.0
    m.publier()
    run(m.o.async_force_car(100, solar=True))
    m.avance(10)
    assert m.ordres == [(3, "start_charge", 1100.0)] and m.o.car_solar_w() == 1100


def test_aide_gardee_au_redemarrage(sc):  # noqa: F811
    m = MaisonBatterie(sc)
    run(m.o.async_force_car(100, battery_help=True))
    m.avance(5, soleil=1500)
    garde, n = m.o._storage_dump(), len(m.ordres)
    m.o._storage_init()
    m.o._storage_restore(garde)
    assert m.o.forces["car"].help
    m.avance(3)
    assert m.o.car_pilot.helped and len(m.ordres) == n
