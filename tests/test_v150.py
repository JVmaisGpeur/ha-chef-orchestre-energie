"""v1.5.0 (spécification 1.7.0) : messages, anonymisation, contrôle des chiffres, SMS, dérive."""

from datetime import date

from conftest import messages as M


def anonymiseur():
    return M.Anonymizer(
        lang="fr",
        devices=[("Clim chambre des enfants", "air_conditioning"), ("Frigo cuisine", "fridge")],
        forbidden=["Cuisine", "Chambre des enfants", "Fournisseur Exemple", "Maison Test"],
    )


# ---------------------------------------------------------------- textes fixes
def test_conseil_fixe_contient_les_memes_chiffres():
    f = M.MorningFacts(solar_kwh=14.04, surplus=(11, 14), soc=62, night="charge", night_start=2, night_soc=80)
    text = M.morning_text(f, "fr")
    assert "14 kWh" in text and "11 h" in text and "14 h" in text and "2 h" in text and "80 %" in text
    assert not M.invented_numbers(text, M.allowed_numbers(f.payload()))
    en = M.morning_text(f, "en")
    assert "14 kWh" in en and "11 am" in en and "2 pm" in en


def test_jour_sans_soleil_ni_action_pas_de_conseil():
    f = M.MorningFacts(solar_kwh=0.8, soc=40)
    assert not f.actionable
    assert M.MorningFacts(solar_kwh=9, surplus=(12, 14)).actionable
    assert M.MorningFacts(tempo="rouge").actionable


def test_creneau_de_surplus_au_moins_une_heure():
    pas = [(10, 0.2), (11, 0.9), (11, 1.0), (11, 1.2), (11, 1.1), (12, 1.5), (12, 1.4), (12, 0.3), (13, 0.9)]
    assert M.surplus_window(pas, 4) == (11, 13)
    assert M.surplus_window([(12, 1.0), (12, 1.0)], 4) is None


def test_bilan_fixe_et_sms_court():
    f = M.MonthlyFacts(month="2026-11", grid_kwh=212.46, grid_cost=48.33, solar_share=31.4, battery_savings=9.87,
                       last_year_kwh=240.0, offer_saving=61.2, offer_type="offre Tempo")
    full, short = M.monthly_text(f, "fr")
    assert "novembre 2026" in full and "212,5 kWh" in full and "48,30 €" in full and "31 %" in full
    assert "novembre 2025" in full and "27,5 kWh de moins" in full
    assert not M.invented_numbers(full, M.allowed_numbers(f.payload()))
    sms = M.sms_text(full, "fr", short=short)
    assert len(sms) <= M.SMS_MAX and sms.endswith("Détail dans l'application.")
    long = "Phrase de test numéro un assez longue pour remplir. " * 12
    assert len(M.sms_text(long, "fr")) <= M.SMS_MAX


# ---------------------------------------------------------------- contrôle des chiffres
def test_chiffre_invente_rejete():
    payload = {"soleil_prevu_kwh": 14.0, "creneau_conseille": {"debut_h": 11, "fin_h": 14}}
    allowed = M.allowed_numbers(payload)
    assert not M.invented_numbers("Beau temps : 14 kWh. Lancez [APPAREIL_2] entre 11 h et 14 h.", allowed)
    assert M.invented_numbers("Beau temps : 17 kWh prévus.", allowed) == [17.0]
    assert not M.invented_numbers("14,0 kWh", allowed)


# ---------------------------------------------------------------- anonymisation (I5)
def test_nom_remplace_par_repere_et_categorie():
    a = anonymiseur()
    tag = a.tag("Clim chambre des enfants")
    assert tag == "[APPAREIL_1]" and a.legend()[tag] == "climatisation"
    payload = M.drift_payload(tag, {"basis": "last_year", "recent_kwh": 32, "ref_kwh": 25.6, "pct": 0.25, "delta_kwh": 6.4})
    sent = M.ai_instructions("drift", "fr", payload, a.legend())
    assert "[APPAREIL_1]" in sent and "climatisation" in sent
    assert "Clim chambre" not in sent and "enfants" not in sent
    assert not a.leaks(sent)
    recu = a.restore("[APPAREIL_1] consomme 25 % de plus.")
    assert recu == "Clim chambre des enfants consomme 25 % de plus."


def test_nom_glisse_dans_les_donnees_bloque_l_envoi():
    a = anonymiseur()
    assert a.leaks("La cuisine consomme plus") == ["Cuisine"]
    assert "Fournisseur Exemple" in a.leaks('{"offre": "Fournisseur Exemple"}')
    assert a.leaks("Écrire à test@example.com") == ["e-mail"]
    assert a.leaks("Compteur 12345678901234") == ["number"]
    assert a.leaks("Position 45.123456, 4.567890") == ["gps"]
    assert a.leaks("Appelez le 06 12 34 56 78") == ["phone"]


def test_rien_de_personnel_dans_les_consignes_envoyees():
    a = anonymiseur()
    f = M.MonthlyFacts(month="2026-11", grid_kwh=212.4, grid_cost=48.3, offer_saving=61.2,
                       offer_type=M.offer_label("tempo", "fr"))
    sent = M.ai_instructions("monthly", "fr", f.payload(), a.legend())
    assert not a.leaks(sent)
    assert "offre Tempo" in sent
    assert "Fournisseur" not in sent and "@" not in sent


def test_arrondis():
    assert M.round_kwh(12.345) == 12.3 and M.round_eur(4.26) == 4.3 and M.round_eur(4.24) == 4.2


# ---------------------------------------------------------------- canaux (I6)
def test_canaux_par_type_de_message():
    cfg = {"channel_alerts": "sms", "channel_morning": "notification", "channel_monthly": "both"}
    assert M.channels("alerts", cfg, sms_ready=True) == ["sms"]
    assert M.channels("morning", cfg, sms_ready=True) == ["notification"]
    assert M.channels("monthly", cfg, sms_ready=True) == ["notification", "sms"]
    assert M.channels("alerts", cfg, sms_ready=False) == ["notification"]
    assert M.message_kind("notify_plan_charge") == "plan" and M.message_kind("notify_power_alert") == "alerts"


# ---------------------------------------------------------------- dérive (I3)
def test_derive_refrigerateur_25_pourcent_6_kwh():
    d = M.drift(30.0, last_year_kwh=24.0)
    assert d and d["basis"] == "last_year" and round(d["pct"], 2) == 0.25
    assert M.drift(30.0, last_year_kwh=27.0) is None  # +11 %
    assert M.drift(6.0, last_year_kwh=4.0) is None  # +50 % mais 2 kWh
    assert M.drift(40.0, previous_kwh=30.0)["basis"] == "previous"
    assert M.drift(40.0, last_year_kwh=30.0, weather_factor=1.3) is None  # plus froid : normal
    text = M.drift_text("Frigo cuisine", "fridge", d, "fr")
    assert "Frigo cuisine" in text and "25 %" in text and "pas un diagnostic" in text


# ---------------------------------------------------------------- questions (I4)
def test_periodes():
    today = date(2026, 12, 16)
    assert M.parse_period("2026-07", today) == (date(2026, 7, 1), date(2026, 8, 1))
    assert M.parse_period("2026-07-14", today) == (date(2026, 7, 14), date(2026, 7, 15))
    assert M.parse_period("mois dernier", today) == (date(2026, 11, 1), date(2026, 12, 1))
    assert M.parse_period("ce mois", today) == (date(2026, 12, 1), date(2026, 12, 17))
    assert M.parse_period("été", today) == (date(2026, 6, 1), date(2026, 9, 1))
    assert M.parse_period("hiver", today) == (date(2026, 12, 1), date(2026, 12, 17))
    assert M.parse_period("2027", today) is None and M.parse_period("n'importe quoi", today) is None


def test_appareil_par_nom_ou_categorie():
    devs = [{"name": "Clim chambre des enfants", "category": "air_conditioning"},
            {"name": "Frigo cuisine", "category": "fridge"}]
    assert M.match_device("A/C", devs) == [devs[0]]
    assert M.match_device("la clim", devs) == [devs[0]]
    assert M.match_device("frigo cuisine", devs) == [devs[1]]
    assert M.match_device("réfrigérateur", devs) == [devs[1]]
    assert M.match_device("piscine", devs) == []
    assert M.guess_category("Congélateur garage") == "freezer"
    assert M.guess_category("Prise bureau") == "other"
    assert M.guess_category("Ballon", "water_heater") == "water_heater"


def test_cout_d_une_serie():
    energy = {1: 2.0, 2: 1.0, 3: 0.0}
    assert M.energy_cost(energy, {1: 0.2, 2: 0.3}) == (3.0, 0.7000000000000001) or abs(M.energy_cost(energy, {1: 0.2, 2: 0.3})[1] - 0.7) < 1e-9
    assert M.energy_cost(energy, {1: 0.2})[1] is None  # prix manquants


def test_erreur_de_l_ia_sur_une_ligne():
    long = 'Sorry, I had a problem: {"error": {"code": 429, "status": "RESOURCE_EXHAUSTED", "message": "' + "x" * 2000 + '"}}'
    assert M.short_error(long) == "quota de l'IA dépassé"
    assert M.short_error("Invalid API key provided") == "accès refusé par le fournisseur de l'IA"
    assert M.short_error(RuntimeError("panne")) == "panne"
    assert len(M.short_error("y" * 500)) <= 120
