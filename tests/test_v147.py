"""v1.4.7 : l'hygiène passe avant « ballon chaud » (C9), une seule alerte (C10)."""

from datetime import datetime, timezone

from conftest import router_logic as rl

T0 = datetime(2026, 12, 3, 3, 0, tzinfo=timezone.utc)


def inp(**kw):
    base = dict(
        now=T0, priority=rl.BATTERY_FIRST, routed_w=0, load_w=2100, target_reached=False, on_slot=True,
        battery_w=0, max_charge_w=2400, all_full=False, grid_export=False, soc=20, summer_soc=90,
        batteries_sun_ok=False, ballon_sun_ok=False,
    )
    base.update(kw)
    return rl.RouterInputs(**base)


def test_ballon_chaud_par_hysteresis_n_empeche_pas_l_hygiene():
    """53 °C, « ballon chaud » tenu par l'hystérésis du routeur, 55 °C pas tenus depuis 24 h."""
    dec = rl.RouterLogic().step(inp(target_reached=True, hygiene_due=True))
    assert not dec.lock and dec.no_discharge
    # soleil demain en plus : toujours pas de blocage
    dec = rl.RouterLogic().step(inp(target_reached=True, hygiene_due=True, ballon_sun_ok=True))
    assert not dec.lock and dec.reason == rl.R_HYGIENE


def test_hygiene_faite_ballon_chaud_bloque_comme_avant():
    assert rl.RouterLogic().step(inp(target_reached=True, hygiene_due=False)).lock
    assert rl.RouterLogic().step(inp(ballon_sun_ok=True, hygiene_due=False)).lock
    assert not rl.RouterLogic().step(inp(hygiene_due=False)).lock  # ni chaud ni soleil : chauffe


def test_une_seule_alerte():
    assert not rl.chef_alerts_hygiene("on")  # F1ATB ≥ 1.2.0 alerte lui-même
    assert not rl.chef_alerts_hygiene("off")
    assert rl.chef_alerts_hygiene(None)  # F1ATB plus ancien : le Chef alerte
    assert rl.chef_alerts_hygiene("unavailable")  # entité présente mais muette : le Chef garde la main
