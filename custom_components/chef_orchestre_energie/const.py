"""Constantes du Chef d'orchestre énergie."""

from __future__ import annotations

DOMAIN = "chef_orchestre_energie"
VERSION = "1.8.0"
PLATFORMS = ["binary_sensor", "button", "datetime", "number", "select", "sensor", "switch", "time"]

# Intégrations lues et versions minimales (contrats, interface 1)
TARIFF_DOMAIN = "tarifs_electricite"
TARIFF_MIN_VERSION = "1.1.0"
BATTERY_DOMAIN = "zendure_local"
BATTERY_MIN_VERSION = "1.3.0"
SOLAR_DOMAINS = ("forecast_solar", "open_meteo_solar_forecast", "solcast_solar")

# Clés du contrat ha-tarifs-electricite (en français, comme le prévoit son contrat)
TARIFF_KEYS = ("puissance_souscrite", "offre", "prix_actuel", "tempo_demain")
TARIFF_REQUIRED = ("puissance_souscrite", "offre", "prix_actuel")
# Lues pour la carte Énergie (E3)
TARIFF_CARD_KEYS = ("periode", "prochain_changement", "prochain_prix", "tempo_aujourdhui", "tempo_demain")

# Clés du contrat ha-zendure-solarflow-local (en anglais)
BATTERY_KEYS = (
    "operating_mode",
    "import_limit",
    "charge_target_soc",
    "electric_level",
    "usable_capacity",
    "available_energy",
    "missing_energy",
    "battery_power",
    "max_charge_power",
    "max_discharge_power",
    "regulation_state",
)
# compteurs du pack, puis compteurs côté prise (AC) pour le rendement réel (C0, v1.4.0)
ENERGY_COUNTER_KEYS = ("energy_charged", "energy_discharged", "energy_grid_input", "energy_output_home")
# SOC minimum et maximum de chaque batterie (E2)
UNIT_SOC_KEYS = ("min_soc", "soc_set")
UNIT_SOC_BOUNDS = {"min_soc": (0, 50), "soc_set": (70, 100)}
# Pilote externe générique de ha-zendure-solarflow-local (≥ 1.4.0, D6)
EXTERNAL_CONTROL_SERVICE = "set_external_control"
EXTERNAL_CONTROL_RENEW_MIN = 15
# v1.4.12 : nouveau nom affiché (le domaine et les entités ne changent pas)
NAME = "SEE"
OLD_NAME = "Chef d'orchestre énergie"
MODEL = "SEE – Superviseur d'énergie électrique"
CONTROLLER_NAME = NAME
# ha-zendure-solarflow-local ≥ 1.6.0 : plafonds, puissance à ne pas couvrir, calibration
# (détectés par leurs entités, jamais par la version)
CEILING_KEYS = ("charge_power_limit", "discharge_power_limit", "excluded_power")
# ha-zendure-solarflow-local ≥ 1.9.0 : puissances minimales (v1.6.0), facultatives
POWER_MIN_KEYS = ("charge_power_min", "discharge_power_min")
CARD_DEVICES_MAX = 4  # gros appareils montrés dans les flux de la carte
UNIT_CAL_KEYS = ("calibrating",)
# ha-zendure-solarflow-local ≥ 1.7.0 : provenance de l'énergie de charge (v1.4.0, C1/C2)
PROVENANCE_KEYS = (
    "energy_charged_grid",
    "energy_charged_solar",
    "stored_energy_grid",
    "stored_energy_solar",
    "stored_solar_share",
)
PROVENANCE_REQUIRED = PROVENANCE_KEYS[:4]
# ha-tarifs-electricite ≥ 1.2.0 : prix de revente du surplus (C3), facultatif
TARIFF_OPTIONAL_KEYS = ("prix_revente",)
# Rentabilité solaire (C4) : usure par kWh restitué
PAYBACK_DOMAIN = "solar_payback"
PAYBACK_WEAR_KEY = "cycle_wear"  # ≥ 1.0.5 ; jamais `storage_cost`, qui monte quand la batterie sert peu

# v1.4.11 : suivi de charge VE (ha-ev-charge-tracker, facultatif), lu par translation_key
EV_DOMAIN = "ev_charge_tracker"
EV_KEYS = ("en_charge", "depart_programme", "energie_restante", "duree_restante", "arret_programme")
EV_CAR_KEYS = ("en_charge", "niveau_batterie", "energie_restante", "duree_restante")  # v1.8.0 : « Charger la voiture »

# ha-routeur-f1atb (domaine f1atb_routeur) : contrat de pilotage externe
ROUTER_DOMAIN = "f1atb_routeur"
ROUTER_KEYS = (
    "operating_mode",
    "routed_power",
    "routed_energy_total",
    "water_temperature",
    "target_reached",
    "boost_active",
    "external_control",
    "connected",
    "control_enabled",
    # ha-routeur-f1atb 1.1.x : plage du planning (« on » pendant une plage ON, même
    # verrouillé), état (« on_slot » seulement s'il n'est pas bloqué) et puissance du ballon
    "planning",
    "status",
    "water_heater_power",
    # demandés au cahier des charges du routeur, pas encore livrés (lus s'ils apparaissent)
    "load_power",
    "on_slot_active",
    "routing_power_threshold",
    # ha-routeur-f1atb ≥ 1.2.0 (hygiène du ballon) : lu s'il existe
    "hygiene_due",
    # puissance d'une marche forcée (micrologiciel 17), pour « Chauffer l'eau » (v1.6.0)
    "force_opening",
)
ROUTER_REQUIRED = ("routed_power", "connected")
# Clés acceptées par set_external_control : mode, boost, target_temperature
ROUTER_CONTROLLED_KEYS = ["mode"]
ROUTER_RENEW_MIN = 15  # la prise de main expire au bout de 30 min
ROUTER_USAGES = ["water_heater", "pool", "heating", "other"]
INTERFACE_VERSION = 1

# ------------------------------------------------------------------ configuration
CONF_TARIFF_ENTRY = "tariff_entry_id"
CONF_BATTERY_DEVICE = "battery_device_id"
CONF_SOLAR_ENTRIES = "solar_entry_ids"
CONF_HOUSE_SENSOR = "house_energy_sensor"
CONF_GRID_IMPORT = "grid_import_sensor"
CONF_GRID_EXPORT = "grid_export_sensor"
CONF_SOLAR_ACTUAL = "solar_actual_sensor"
CONF_DAILY_KWH = "daily_kwh"
CONF_EFFICIENCY = "efficiency"  # %
CONF_WEAR = "wear"  # €/kWh
CONF_WEAR_SOURCE = "wear_source"  # C4 : solar_payback (lue dans la Rentabilité) ou manual
WEAR_SOURCES = ["solar_payback", "manual"]
CONF_GAIN_THRESHOLD = "gain_threshold"  # €/kWh
CONF_PROFILE = "profile"
CONF_SUBSCRIBED_KVA = "subscribed_kva"
CONF_THREE_PHASE = "three_phase"
CONF_MARGIN = "margin"  # %
CONF_NOTIFY_SERVICE = "notify_service"
CONF_NOTIFY_LEVEL = "notify_level"
CONF_HISTORY_WEEKS = "history_weeks"
CONF_SOLAR_CORRECTION = "solar_correction"
CONF_TEMPO_ASSUMPTION = "tempo_assumption"
CONF_FINISH_ADVANCE = "finish_advance"  # min
CONF_LOADS = "loads"
CONF_NIGHT_ON_BATTERY = "night_on_battery"  # P1 (v1.4.0) : nuit sur batterie quand le soleil suffit
CONF_NIGHT_RESERVE = "night_reserve"  # kWh gardés en plus du besoin des prochaines heures pleines
CONF_POWER_SENSOR = "power_sensor"  # puissance au tableau (E4)
CONF_AUTO_START = "auto_start"  # pilotage activé à la fin de l'assistant
# v1.3.0
CONF_ROUTERS = "routers"  # [{device_id, name, usage}]
CONF_ROUTER_PRIORITY = "router_priority"  # battery_first / router_first
CONF_SUMMER_SOC = "summer_soc"  # % : exception été de la surveillance
CONF_FULL_CHARGE_DAYS = "full_charge_days"  # seuil d'anticipation (N3)
CONF_FULL_CHARGE_AUTO = "full_charge_auto"
CONF_ROUTER_DAILY_KWH = "router_daily_kwh"  # besoin du ballon, si l'historique manque
# v1.3.4 : le Chef peut déplacer la chauffe de la plage ON dans les heures creuses
CONF_ROUTER_SHIFT = "router_shift"
# v1.4.6 (C8) : moment de la charge réseau
CONF_CHARGE_TIMING = "charge_timing"
CHARGE_TIMINGS = ["spread", "late"]
# v1.4.2 (Q5) : neige sur les panneaux, sources facultatives
CONF_WEATHER_ENTITY = "weather_entity"
CONF_OUTDOOR_TEMP = "outdoor_temperature"
CONF_SNOW_CAMERA = "snow_camera"
CONF_SNOW_ORDER = "snow_order"
CONF_SNOW_RISK = "snow_risk"
SNOW_RISKS = ["auto", "off"]
SNOW_SOURCES = ["answer", "camera", "production", "ground", "weather"]
SNOW_ACTIONS = {"yes": "CHEF_ORCHESTRE_SNOW_YES", "no": "CHEF_ORCHESTRE_SNOW_NO"}

# v1.5.0 (spécification 1.7.0) : messages rédigés, bilan, dérive, SMS
CONF_AI_TASK = "ai_task_entity"
CONF_MORNING = "morning_advice"
CONF_MORNING_WHEN = "morning_when"
CONF_MORNING_TIME = "morning_time"
CONF_MORNING_DAYS = "morning_days"
CONF_MORNING_USEFUL = "morning_only_useful"
CONF_MONTHLY = "monthly_report"
CONF_DRIFT = "drift_alerts"
CONF_SMS_ENTITY = "sms_entity"

# v1.6.1 : nettoyage. Options des versions d'avant, retirées de l'entrée à la mise à jour
OLD_RESERVE_SOC = "reserve_soc"  # % : valeur de départ de la réserve, si SEE n'en a pas mémorisé
OBSOLETE_OPTIONS = (OLD_RESERVE_SOC, "gauge_warn", "gauge_crit")
DEFAULT_RESERVE_SOC = 50
# Services retirés : les scripts et automatisations qui les appellent sont nommés dans Réparations
REMOVED_SERVICES = ("plan_usage",)

# Gros consommateurs
LOAD_NAME = "name"
LOAD_KIND = "kind"
LOAD_POWER = "power_w"
LOAD_POWER_SENSOR = "power_sensor"
LOAD_THRESHOLD = "threshold_w"
LOAD_STATE_ENTITY = "state_entity"
LOAD_ENERGY_SENSOR = "energy_sensor"
LOAD_WINDOW = "usual_window"
LOAD_BATTERY = "battery_powered"  # N1 : les batteries peuvent-elles l'alimenter ?
LOAD_ROUTER = "router_device_id"  # ligne venant d'un routeur F1ATB
LOAD_KINDS = ["water_heater", "heat_pump", "ev", "other"]
LOAD_CATEGORY = "category"  # v1.5.0 : catégorie envoyée à l'IA à la place du nom

DEFAULTS = {
    CONF_DAILY_KWH: 10.0,
    CONF_EFFICIENCY: 85,
    CONF_WEAR: 0.0,
    CONF_WEAR_SOURCE: "solar_payback",
    CONF_GAIN_THRESHOLD: 0.02,
    CONF_PROFILE: "balanced",
    CONF_THREE_PHASE: False,
    CONF_MARGIN: 10,
    CONF_NOTIFY_SERVICE: "",
    CONF_NOTIFY_LEVEL: "alerts",
    CONF_MORNING: False,
    CONF_MORNING_WHEN: "time",
    CONF_MORNING_TIME: "07:30:00",
    CONF_MORNING_DAYS: ["mon", "tue", "wed", "thu", "fri", "sat", "sun"],
    CONF_MORNING_USEFUL: True,
    CONF_MONTHLY: False,
    CONF_DRIFT: False,
    CONF_HISTORY_WEEKS: 4,
    CONF_SOLAR_CORRECTION: True,
    CONF_TEMPO_ASSUMPTION: "blanc",
    CONF_FINISH_ADVANCE: 30,
    CONF_NIGHT_ON_BATTERY: True,
    CONF_NIGHT_RESERVE: 2.0,
    CONF_AUTO_START: True,
    CONF_ROUTER_PRIORITY: "battery_first",
    CONF_SUMMER_SOC: 90,
    CONF_FULL_CHARGE_DAYS: 20,
    CONF_FULL_CHARGE_AUTO: True,
    CONF_ROUTER_DAILY_KWH: 3.0,
    CONF_ROUTER_SHIFT: False,
    CONF_CHARGE_TIMING: "spread",
    CONF_SNOW_RISK: "auto",
    CONF_SNOW_ORDER: ["answer", "camera", "production", "ground", "weather"],
}
ROUTER_PRIORITIES = ["battery_first", "router_first"]
FULL_CHARGE_OPTIONS = ["auto", "next_sun", "tonight", "now", "scheduled", "skip"]
CALIBRATION_DAYS = 30
MIN_MARGIN = 10  # % : la régulation peut dépasser la limite 2 à 5 s

PROFILES = {"cautious": 0.20, "balanced": 0.10, "economical": 0.0}
NOTIFY_LEVELS = ["all", "alerts", "none"]
TEMPO_COLORS = ["bleu", "blanc", "rouge"]

# ------------------------------------------------------------------ fonctionnement
STEP_MINUTES = 15
HORIZON_HOURS = 48
PLAN_INTERVAL_MIN = 15
CONTROL_INTERVAL_S = 60
EFFICIENCY_DAYS = 30
CYCLE_EFFICIENCY_DAYS = 90  # F2 (v1.4.1) : rendement sur cycles, corrigé du niveau de charge
SOLAR_FACTOR_DAYS = 14
STORE_VERSION = 1

SERVICE_RECALCULATE = "recalculate"
SERVICE_FORCE_NIGHT = "force_night"
SERVICE_FULL_CHARGE = "full_charge"
# v1.4.2
SERVICE_SNOW_ANSWER = "snow_answer"
SERVICE_CAMERA_ZONES = "set_camera_zones"
SERVICE_DISMISS_SOLAR_NOTICE = "dismiss_solar_notice"
# v1.6.0 : boutons « Charger la batterie » et « Chauffer l'eau », appareils de la carte
SERVICE_FORCE_CHARGE = "force_charge"
SERVICE_FORCE_HEATING = "force_heating"
SERVICE_FORCE_CAR = "force_car_charge"  # v1.8.0
SERVICE_CANCEL_FORCING = "cancel_forcing"
SERVICE_SET_CARD_DEVICES = "set_card_devices"
SERVICE_SEND_MESSAGE = "send_message"  # v1.5.0 : envoyer un message tout de suite, pour l'essayer
MESSAGE_TYPES = ["morning", "monthly", "drift"]

SIGNAL_UPDATE = f"{DOMAIN}_update_{{}}"
