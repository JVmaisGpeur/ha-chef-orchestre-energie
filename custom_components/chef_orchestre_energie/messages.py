"""Messages de SEE (v1.7.0) : conseil du matin, bilan du mois, appareil qui dérive.

Module pur (sans Home Assistant), testé à part :
- textes fixes construits à partir des chiffres calculés par SEE ;
- anonymisation (I5) : catégories génériques, repères [APPAREIL_n], contrôle des noms
  connus avant tout envoi, remise des vrais noms une fois le texte revenu ;
- contrôle des chiffres d'un texte rédigé par une IA (aucun chiffre inventé) ;
- SMS de 300 caractères au plus (I6) ;
- détection d'un appareil qui dérive (I3).

L'IA ne décide de rien : elle met en phrases des chiffres que SEE a calculés.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
import json
import re
import unicodedata
from typing import Any

RECEIVED_MAX = 7  # conseils envoyés gardés pour la carte
SMS_MAX = 300
DRIFT_PCT = 0.20  # +20 % …
DRIFT_KWH = 5.0  # … et +5 kWh sur 30 jours
DRIFT_DAYS = 30
AI_TIMEOUT_S = 30
SURPLUS_KW = 0.6  # surplus solaire moyen qui vaut un conseil (kW)

CHANNELS = ["notification", "sms", "both"]
MESSAGE_KINDS = ["morning", "monthly", "drift", "plan", "alerts"]
MORNING_WHEN = ["time", "sunrise"]
WEEKDAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]

# Catégories envoyées à l'IA à la place du nom de l'appareil
CATEGORIES = [
    "water_heater", "heat_pump", "heating", "air_conditioning", "ev", "fridge", "freezer",
    "washing_machine", "dishwasher", "dryer", "oven", "pool", "other",
]
CATEGORY_LABELS = {
    "fr": {
        "water_heater": "ballon d'eau chaude", "heat_pump": "pompe à chaleur", "heating": "chauffage",
        "air_conditioning": "climatisation", "ev": "véhicule électrique", "fridge": "réfrigérateur",
        "freezer": "congélateur", "washing_machine": "lave-linge", "dishwasher": "lave-vaisselle",
        "dryer": "sèche-linge", "oven": "four", "pool": "piscine", "other": "appareil",
    },
    "en": {
        "water_heater": "water heater", "heat_pump": "heat pump", "heating": "heating",
        "air_conditioning": "air conditioning", "ev": "electric vehicle", "fridge": "fridge",
        "freezer": "freezer", "washing_machine": "washing machine", "dishwasher": "dishwasher",
        "dryer": "dryer", "oven": "oven", "pool": "pool", "other": "device",
    },
}
# Type de ligne déjà choisi dans SEE → catégorie proposée
KIND_TO_CATEGORY = {"water_heater": "water_heater", "heat_pump": "heat_pump", "ev": "ev", "other": "other"}
# Catégories dont la consommation suit le froid (dérive ramenée aux degrés-jours)
WEATHER_CATEGORIES = ("heat_pump", "heating")

# Pistes courantes d'une dérive, par catégorie (jamais un diagnostic)
DRIFT_HINTS = {
    "fr": {
        "fridge": "un joint de porte usé, du givre ou une grille encrassée",
        "freezer": "un joint de porte usé ou du givre",
        "water_heater": "du tartre, une fuite d'eau chaude ou un réglage de température plus haut",
        "heat_pump": "des filtres encrassés, un réglage plus haut ou un dégivrage fréquent",
        "heating": "un réglage plus haut, une fenêtre ouverte ou une sonde mal placée",
        "air_conditioning": "des filtres encrassés ou un réglage plus bas",
        "ev": "plus de trajets ou une recharge plus fréquente",
        "pool": "une filtration plus longue ou un filtre encrassé",
        "other": "un usage plus long ou un réglage changé",
    },
    "en": {
        "fridge": "a worn door seal, frost build-up or a dusty coil",
        "freezer": "a worn door seal or frost build-up",
        "water_heater": "scale, a hot water leak or a higher temperature setting",
        "heat_pump": "dirty filters, a higher setting or frequent defrosting",
        "heating": "a higher setting, an open window or a badly placed sensor",
        "air_conditioning": "dirty filters or a lower setting",
        "ev": "more trips or more frequent charging",
        "pool": "longer filtering or a dirty filter",
        "other": "longer use or a changed setting",
    },
}


# Mots qui désignent une catégorie (question à l'assistant, nom d'un appareil du tableau Énergie)
CATEGORY_WORDS = {
    "water_heater": ["ballon", "chauffe-eau", "chauffe eau", "cumulus", "eau chaude", "water heater", "boiler"],
    "heat_pump": ["pompe a chaleur", "pac", "heat pump"],
    "heating": ["chauffage", "radiateur", "convecteur", "heating", "heater", "radiator"],
    "air_conditioning": ["clim", "climatisation", "climatiseur", "a/c", "ac", "air conditioning", "air conditioner"],
    "ev": ["voiture", "vehicule", "borne", "wallbox", "ev", "car", "vehicle", "charger"],
    "fridge": ["frigo", "refrigerateur", "fridge", "refrigerator"],
    "freezer": ["congelateur", "congel", "freezer"],
    "washing_machine": ["lave-linge", "lave linge", "machine a laver", "washing machine", "washer"],
    "dishwasher": ["lave-vaisselle", "lave vaisselle", "dishwasher"],
    "dryer": ["seche-linge", "seche linge", "dryer"],
    "oven": ["four", "plaque", "cuisson", "oven", "cooker", "hob"],
    "pool": ["piscine", "pool", "spa"],
}
# Types d'offre de Tarifs → libellé générique (jamais le fournisseur ni le nom commercial)
OFFER_TYPES = {
    "fr": {"tempo": "offre Tempo", "hphc": "offre heures pleines / heures creuses", "base": "offre base"},
    "en": {"tempo": "Tempo offer", "hphc": "peak / off-peak offer", "base": "flat-rate offer"},
}


def _has_word(text: str, word: str) -> bool:
    return re.search(r"(?<![\w/])" + re.escape(word) + r"(?![\w/])", text) is not None


def guess_category(name: str | None, kind: str | None = None) -> str:
    """Catégorie d'un appareil : type de la ligne, sinon mots de son nom, sinon « appareil »."""
    if kind in KIND_TO_CATEGORY and kind != "other":
        return KIND_TO_CATEGORY[kind]
    folded = fold(name or "")
    for cat, words in CATEGORY_WORDS.items():
        if any(_has_word(folded, w) for w in words):
            return cat
    return "other"


def offer_label(offer_type: str | None, lang: str) -> str | None:
    if not offer_type:
        return None
    return OFFER_TYPES[lang].get(offer_type, "autre offre" if lang == "fr" else "other offer")


def lang_of(language: str | None) -> str:
    return "fr" if (language or "").startswith("fr") else "en"


def category_label(category: str | None, lang: str) -> str:
    labels = CATEGORY_LABELS[lang]
    return labels.get(category or "other", labels["other"])


# ------------------------------------------------------------------ arrondis (I5)
def round_kwh(v: float | None) -> float | None:
    return None if v is None else round(float(v), 1)


def round_eur(v: float | None) -> float | None:
    """Montants à 0,10 € près."""
    return None if v is None else round(round(float(v) * 10) / 10, 2)


def fmt_num(v: float, lang: str, digits: int = 1) -> str:
    text = f"{v:.{digits}f}"
    if digits and text.endswith("0" * digits):
        text = text[: -(digits + 1)]  # 14.0 → 14
    return text.replace(".", ",") if lang == "fr" else text


def fmt_kwh(v: float, lang: str) -> str:
    return f"{fmt_num(v, lang)} kWh"


def fmt_eur(v: float, lang: str) -> str:
    text = f"{abs(v):.2f}"
    sign = "−" if v < 0 else ""
    return f"{sign}{text.replace('.', ',')} €" if lang == "fr" else f"{sign}€{text}"


def fmt_hour(h: int, lang: str) -> str:
    if lang == "fr":
        return f"{h} h"
    return f"{h % 12 or 12} {'am' if h < 12 else 'pm'}"


# ------------------------------------------------------------------ anonymisation (I5)
def fold(text: str) -> str:
    """Minuscules sans accents, pour comparer les noms."""
    text = unicodedata.normalize("NFKD", str(text))
    return "".join(c for c in text if not unicodedata.combining(c)).lower()


TAG_RE = re.compile(r"\[?\s*APPAREIL_(\d+)\s*\]?")
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
PHONE_RE = re.compile(r"(?:\+\d{2}\s?|\b0)[1-9](?:[\s.-]?\d{2}){4}\b")
LONG_DIGITS_RE = re.compile(r"\d{9,}")  # numéro de compteur, de série, de point de livraison
GPS_RE = re.compile(r"-?\d{1,3}\.\d{4,}")  # coordonnées


@dataclass
class Anonymizer:
    """Remplace les appareils par [APPAREIL_n] + catégorie ; contrôle ce qui part."""

    lang: str = "fr"
    devices: list[tuple[str, str]] = field(default_factory=list)  # (vrai nom, catégorie)
    forbidden: list[str] = field(default_factory=list)  # pièces, personnes, maison, fournisseur…

    def __post_init__(self) -> None:
        self._tags: dict[str, str] = {}
        self._names: dict[str, str] = {}
        self._cats: dict[str, str] = {}
        for i, (name, cat) in enumerate(self.devices, start=1):
            tag = f"[APPAREIL_{i}]"
            self._tags[fold(name)] = tag
            self._names[str(i)] = name
            self._cats[tag] = category_label(cat, self.lang)

    def tag(self, name: str) -> str:
        """Repère d'un appareil connu ; un nom inconnu n'est jamais renvoyé tel quel."""
        return self._tags.get(fold(name), f"[APPAREIL_{len(self._names) + 1}]")

    def legend(self) -> dict[str, str]:
        """Repère → catégorie générique, joint aux données envoyées."""
        return dict(self._cats)

    def restore(self, text: str) -> str:
        """Remet les vrais noms dans le texte reçu (à la maison, avant l'envoi au téléphone)."""

        def sub(m: re.Match) -> str:
            return self._names.get(m.group(1), category_label("other", self.lang))

        return TAG_RE.sub(sub, text)

    def _generic(self) -> set[str]:
        """Mots qui sont des catégories : un appareil nommé « Climatisation » n'est pas un nom propre."""
        return {fold(v) for labels in CATEGORY_LABELS.values() for v in labels.values()}

    def leaks(self, text: str) -> list[str]:
        """Noms connus ou données personnelles trouvés dans le texte (vide = envoi possible)."""
        folded = fold(text)
        generic = self._generic()
        found: list[str] = []
        names = [n for n, _ in self.devices] + list(self.forbidden)
        for name in names:
            f = fold(name).strip()
            if len(f) < 3 or f in generic:
                continue
            if re.search(r"(?<!\w)" + re.escape(f) + r"(?!\w)", folded):
                found.append(name)
        for rx, label in ((EMAIL_RE, "e-mail"), (PHONE_RE, "phone"), (LONG_DIGITS_RE, "number"), (GPS_RE, "gps")):
            if rx.search(text):
                found.append(label)
        return found


# ------------------------------------------------------------------ contrôle des chiffres
NUM_RE = re.compile(r"\d+(?:[.,]\d+)?")


def numbers(text: str) -> list[float]:
    """Nombres d'un texte (les repères [APPAREIL_n] ne comptent pas)."""
    text = TAG_RE.sub(" ", text)
    out = []
    for m in NUM_RE.finditer(text):
        try:
            out.append(float(m.group(0).replace(",", ".")))
        except ValueError:
            continue
    return out


def allowed_numbers(payload: Any) -> set[float]:
    """Tous les nombres présents dans les données envoyées (valeurs, heures, dates)."""
    text = json.dumps(payload, ensure_ascii=False) if not isinstance(payload, str) else payload
    vals = set(numbers(text))
    # « 14.0 » envoyé peut s'écrire « 14 » ; une valeur négative peut s'écrire sans signe
    return vals | {float(int(v)) for v in vals if v == int(v)}


def invented_numbers(text: str, allowed: set[float]) -> list[float]:
    """Chiffres du texte absents des données (tolérance d'arrondi d'affichage)."""
    bad = []
    for v in numbers(text):
        if any(abs(v - a) < 0.051 or (a and abs(v - a) / abs(a) < 0.006) for a in allowed):
            continue
        bad.append(v)
    return bad


# ------------------------------------------------------------------ journal
def short_error(err: object, limit: int = 120) -> str:
    """Cause d'une erreur de l'IA en une ligne (une réponse d'erreur complète peut faire 2 000 caractères)."""
    text = str(err)
    low = text.lower()
    if "429" in text or "quota" in low or "resource_exhausted" in low or "rate limit" in low:
        return "quota de l'IA dépassé"
    if "401" in text or "403" in text or "api key" in low or "permission" in low:
        return "accès refusé par le fournisseur de l'IA"
    if "timeout" in low or "timed out" in low:
        return "délai dépassé"
    first = " ".join(text.split(":", 1)[0].split()) if ":" in text[:limit] else " ".join(text.split())
    first = first or type(err).__name__
    return first if len(first) <= limit else first[: limit - 1] + "…"


# ------------------------------------------------------------------ SMS (I6)
def sms_text(text: str, lang: str, short: str | None = None) -> str:
    """Un SMS ne dépasse jamais 300 caractères ; le détail reste dans l'application."""
    detail = " Détail dans l'application." if lang == "fr" else " Details in the app."
    base = (short or text).strip()
    if len(base) <= SMS_MAX and short is None:
        return base
    if short is not None and len(base) + len(detail) <= SMS_MAX:
        return base + detail
    room = SMS_MAX - len(detail)
    cut = base[:room]
    # coupe à la dernière fin de phrase, sinon au dernier espace
    end = max(cut.rfind(". "), cut.rfind(" ; "))
    if end > room // 3:
        cut = cut[: end + 1]
    else:
        cut = cut[: cut.rfind(" ")] if " " in cut else cut
        cut = cut.rstrip(" ,;:") + "…"
    return (cut.strip() + detail)[:SMS_MAX]


def channels(kind: str, cfg: dict[str, Any], sms_ready: bool) -> list[str]:
    """Canaux d'un type de message : notification, sms, ou les deux."""
    choice = cfg.get(f"channel_{kind}") or "notification"
    if not sms_ready and choice in ("sms", "both"):
        choice = "notification"
    return ["notification", "sms"] if choice == "both" else [choice]


def message_kind(key: str) -> str:
    """Type d'un message des versions précédentes (clé de traduction) → canal."""
    if key.startswith("notify_plan_"):
        return "plan"
    return "alerts"


# ------------------------------------------------------------------ conseil du matin (I1)
@dataclass
class MorningFacts:
    solar_kwh: float | None = None  # prévision de production aujourd'hui
    surplus: tuple[int, int] | None = None  # créneau conseillé (heures de début / fin)
    soc: float | None = None  # niveau de la batterie
    tempo: str | None = None  # couleur du jour (offres Tempo)
    special_day: str | None = None  # jour spécial du fournisseur (nom générique)
    night: str = "none"  # charge / battery / none
    night_start: int | None = None  # heure de début de la charge réseau
    night_soc: float | None = None  # niveau visé
    ev: list[int] = field(default_factory=list)  # heures de départ de charge des véhicules

    def payload(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        if self.solar_kwh is not None:
            out["soleil_prevu_kwh"] = round_kwh(self.solar_kwh)
        if self.surplus:
            out["creneau_conseille"] = {"debut_h": self.surplus[0], "fin_h": self.surplus[1]}
        if self.soc is not None:
            out["batterie_pourcent"] = round(self.soc)
        if self.tempo:
            out["couleur_tempo"] = self.tempo
        if self.special_day:
            out["jour_special"] = True
        if self.night != "none":
            out["nuit"] = {"mode": self.night}
            if self.night_start is not None:
                out["nuit"]["debut_h"] = self.night_start
            if self.night_soc is not None:
                out["nuit"]["niveau_vise_pourcent"] = round(self.night_soc)
        if self.ev:
            out["vehicule_charge_h"] = self.ev
        return out

    @property
    def actionable(self) -> bool:
        """Y a-t-il quelque chose à faire aujourd'hui ?"""
        return bool(self.surplus or self.tempo == "rouge" or self.special_day or self.night == "charge" or self.ev)


def morning_text(f: MorningFacts, lang: str) -> str:
    fr = lang == "fr"
    parts: list[str] = []
    if f.solar_kwh is not None:
        kwh = fmt_kwh(round_kwh(f.solar_kwh), lang)
        if f.solar_kwh >= 5:
            parts.append(f"Soleil : {kwh} prévus." if fr else f"Sun: {kwh} expected.")
        else:
            parts.append(f"Peu de soleil : {kwh} prévus." if fr else f"Little sun: {kwh} expected.")
    if f.surplus:
        a, b = fmt_hour(f.surplus[0], lang), fmt_hour(f.surplus[1], lang)
        parts.append(
            f"Lancez les appareils à départ différé entre {a} et {b}." if fr
            else f"Start delay-start appliances between {a} and {b}."
        )
    if f.ev:
        hours = ", ".join(fmt_hour(h, lang) for h in f.ev)
        parts.append(f"Le véhicule chargera à {hours}." if fr else f"The vehicle will charge at {hours}.")
    if f.tempo == "rouge":
        parts.append(
            "Jour rouge : l'électricité est très chère en heures pleines, décalez les gros appareils si possible." if fr
            else "Red day: electricity is very expensive in peak hours, delay big appliances if you can."
        )
    elif f.special_day:
        parts.append(
            "Jour spécial de votre offre : vérifiez les prix avant de lancer les gros appareils." if fr
            else "Special day of your offer: check prices before starting big appliances."
        )
    if f.night == "charge" and f.night_start is not None:
        soc = f" jusqu'à {round(f.night_soc)} %" if fr and f.night_soc is not None else (
            f" up to {round(f.night_soc)} %" if f.night_soc is not None else "")
        parts.append(
            f"Cette nuit, la batterie se chargera sur le réseau à partir de {fmt_hour(f.night_start, lang)}{soc}." if fr
            else f"Tonight, the battery will charge from the grid from {fmt_hour(f.night_start, lang)}{soc}."
        )
    elif f.night == "battery":
        parts.append("Cette nuit, la maison restera sur la batterie." if fr else "Tonight, the home will run on the battery.")
    if not parts and f.soc is not None:
        parts.append(f"Batterie à {round(f.soc)} %." if fr else f"Battery at {round(f.soc)} %.")
    return " ".join(parts)


def surplus_window(steps: list[tuple[int, float]], min_steps: int = 4) -> tuple[int, int] | None:
    """Plus long créneau continu de surplus solaire.

    steps : (heure locale du pas, surplus moyen en kW). Retourne (heure de début, heure de fin
    arrondie à l'heure suivante) si le créneau dure au moins `min_steps` pas (une heure)."""
    best: tuple[int, int] | None = None
    run_start: int | None = None
    run_len = best_len = 0
    for i, (hour, surplus_kw) in enumerate(steps):
        if surplus_kw >= SURPLUS_KW:
            if run_start is None:
                run_start, run_len = i, 0
            run_len += 1
            if run_len > best_len:
                best_len, best = run_len, (steps[run_start][0], hour + 1)
        else:
            run_start = None
    return best if best_len >= min_steps else None


# ------------------------------------------------------------------ bilan du mois (I2)
@dataclass
class MonthlyFacts:
    month: str  # « AAAA-MM »
    grid_kwh: float | None = None
    grid_cost: float | None = None
    solar_share: float | None = None  # % de la consommation couvert par le soleil
    battery_savings: float | None = None
    last_year_kwh: float | None = None
    last_year_cost: float | None = None
    offer_saving: float | None = None  # €/an avec l'offre la moins chère (comparatif)
    offer_type: str | None = None  # type générique de cette offre

    def payload(self) -> dict[str, Any]:
        out: dict[str, Any] = {"mois": self.month}
        for key, val, fn in (
            ("achete_kwh", self.grid_kwh, round_kwh), ("cout_eur", self.grid_cost, round_eur),
            ("economies_batterie_eur", self.battery_savings, round_eur),
            ("an_dernier_kwh", self.last_year_kwh, round_kwh), ("an_dernier_cout_eur", self.last_year_cost, round_eur),
            ("autre_offre_economie_eur_an", self.offer_saving, round_eur),
        ):
            if val is not None:
                out[key] = fn(val)
        if self.solar_share is not None:
            out["part_soleil_pourcent"] = round(self.solar_share)
        if self.last_year_kwh is not None:
            out["mois_an_dernier"] = f"{int(self.month[:4]) - 1}{self.month[4:]}"
            if self.grid_kwh is not None:
                out["ecart_kwh"] = round_kwh(abs(round_kwh(self.grid_kwh) - round_kwh(self.last_year_kwh)))
        if self.offer_type:
            out["autre_offre_type"] = self.offer_type
        return out


MONTHS = {
    "fr": ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre"],
    "en": ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"],
}


def month_label(month: str, lang: str) -> str:
    y, m = month.split("-")
    return f"{MONTHS[lang][int(m) - 1]} {y}"


def monthly_text(f: MonthlyFacts, lang: str) -> tuple[str, str]:
    """(texte complet, version courte pour un SMS)."""
    fr = lang == "fr"
    label = month_label(f.month, lang)
    parts: list[str] = []
    if f.grid_kwh is not None:
        kwh = fmt_kwh(round_kwh(f.grid_kwh), lang)
        if f.grid_cost is not None:
            eur = fmt_eur(round_eur(f.grid_cost), lang)
            parts.append(f"Bilan de {label} : {kwh} achetés au réseau pour {eur}." if fr
                         else f"{label} report: {kwh} bought from the grid for {eur}.")
        else:
            parts.append(f"Bilan de {label} : {kwh} achetés au réseau." if fr
                         else f"{label} report: {kwh} bought from the grid.")
    else:
        parts.append(f"Bilan de {label}." if fr else f"{label} report.")
    if f.solar_share is not None:
        parts.append(f"Le soleil a couvert {round(f.solar_share)} % de la consommation." if fr
                     else f"The sun covered {round(f.solar_share)} % of consumption.")
    if f.battery_savings is not None and f.battery_savings > 0:
        eur = fmt_eur(round_eur(f.battery_savings), lang)
        parts.append(f"La batterie a fait économiser {eur}." if fr else f"The battery saved {eur}.")
    if f.last_year_kwh is not None and f.grid_kwh is not None:
        last = month_label(f"{int(f.month[:4]) - 1}{f.month[4:]}", lang)
        diff = round_kwh(round_kwh(f.grid_kwh) - round_kwh(f.last_year_kwh))
        if abs(diff) >= 0.1:
            word = ("de plus" if diff > 0 else "de moins") if fr else ("more" if diff > 0 else "less")
            kwh = fmt_kwh(abs(diff), lang)
            parts.append(f"Par rapport à {last} : {kwh} {word}." if fr else f"Compared with {last}: {kwh} {word}.")
    if f.offer_saving is not None and f.offer_saving > 0:
        eur = fmt_eur(round_eur(f.offer_saving), lang)
        kind = f" ({f.offer_type})" if f.offer_type else ""
        parts.append(f"Une autre offre{kind} coûterait {eur} de moins par an." if fr
                     else f"Another offer{kind} would cost {eur} less per year.")
    full = " ".join(parts)
    short = " ".join(parts[:2])
    return full, short


# ------------------------------------------------------------------ appareil qui dérive (I3)
def degree_days(daily_means: list[float], base: float = 18.0) -> float:
    return sum(max(0.0, base - t) for t in daily_means)


def drift(
    recent_kwh: float | None,
    last_year_kwh: float | None = None,
    previous_kwh: float | None = None,
    *,
    weather_factor: float | None = None,
) -> dict[str, Any] | None:
    """Écart de consommation sur 30 jours ; None sans dérive.

    Référence : la même période de l'an passé, sinon la moyenne des 3 mois précédents
    (ramenée à 30 jours par l'appelant). weather_factor : degrés-jours récents ÷ degrés-jours
    de la référence (appareils qui suivent le froid), borné entre 0,5 et 2."""
    if recent_kwh is None:
        return None
    if last_year_kwh is not None and last_year_kwh > 0:
        ref, basis = last_year_kwh, "last_year"
    elif previous_kwh is not None and previous_kwh > 0:
        ref, basis = previous_kwh, "previous"
    else:
        return None
    if weather_factor:
        ref *= min(2.0, max(0.5, weather_factor))
    delta = recent_kwh - ref
    pct = delta / ref
    if pct > DRIFT_PCT and delta > DRIFT_KWH:
        return {"basis": basis, "recent_kwh": recent_kwh, "ref_kwh": ref, "pct": pct, "delta_kwh": delta}
    return None


def drift_text(name: str, category: str, d: dict[str, Any], lang: str) -> str:
    fr = lang == "fr"
    pct = round(d["pct"] * 100)
    a, b = fmt_num(round_kwh(d["recent_kwh"]), lang), fmt_num(round_kwh(d["ref_kwh"]), lang)
    if fr:
        ref = "l'an dernier à la même saison" if d["basis"] == "last_year" else "les 3 mois précédents"
        hint = DRIFT_HINTS["fr"].get(category, DRIFT_HINTS["fr"]["other"])
        return (f"{name} consomme {pct} % de plus que {ref} ({a} kWh contre {b} sur 30 jours). "
                f"Pistes possibles, pas un diagnostic : {hint}.")
    ref = "last year in the same season" if d["basis"] == "last_year" else "the previous 3 months"
    hint = DRIFT_HINTS["en"].get(category, DRIFT_HINTS["en"]["other"])
    return (f"{name} uses {pct} % more than {ref} ({a} kWh against {b} over 30 days). "
            f"Possible leads, not a diagnosis: {hint}.")


def drift_payload(tag: str, d: dict[str, Any]) -> dict[str, Any]:
    return {
        "appareil": tag, "base": d["basis"], "kwh_30_jours": round_kwh(d["recent_kwh"]),
        "kwh_reference": round_kwh(d["ref_kwh"]), "ecart_pourcent": round(d["pct"] * 100),
    }


# ------------------------------------------------------------------ questions à l'assistant (I4)
SEASONS = {"ete": (6, 8), "summer": (6, 8), "hiver": (12, 2), "winter": (12, 2),
           "printemps": (3, 5), "spring": (3, 5), "automne": (9, 11), "autumn": (9, 11), "fall": (9, 11)}


def parse_period(text: str | None, today: date) -> tuple[date, date] | None:
    """Période d'une question → (premier jour, lendemain du dernier jour), sans dépasser aujourd'hui.

    Accepte AAAA, AAAA-MM, AAAA-MM-JJ, aujourd'hui / hier / ce mois / mois dernier / cette année,
    et les saisons (la dernière commencée)."""
    t = fold(text or "").strip().replace("_", " ")
    tomorrow = today + timedelta(days=1)

    def month(y: int, m: int) -> tuple[date, date]:
        end = date(y + (m == 12), m % 12 + 1, 1)
        return date(y, m, 1), end

    if not t or t in ("aujourd'hui", "aujourdhui", "today"):
        return today, tomorrow
    if t in ("hier", "yesterday"):
        return today - timedelta(days=1), today
    if t in ("ce mois", "ce mois-ci", "this month", "mois en cours"):
        return date(today.year, today.month, 1), tomorrow
    if t in ("mois dernier", "le mois dernier", "last month"):
        y, m = (today.year - 1, 12) if today.month == 1 else (today.year, today.month - 1)
        return month(y, m)
    if t in ("cette annee", "this year", "annee en cours"):
        return date(today.year, 1, 1), tomorrow
    if t in ("annee derniere", "l'annee derniere", "last year"):
        return date(today.year - 1, 1, 1), date(today.year, 1, 1)
    for word, (m1, m2) in SEASONS.items():
        if t.startswith(word) or t.startswith("cet " + word) or t.startswith("this " + word):
            y = today.year
            m = re.search(r"(\d{4})", t)
            if m:
                y = int(m.group(1))
            start = date(y, m1, 1)
            if start > today:
                start = date(start.year - 1, start.month, 1)
            end_y = start.year + (m1 > m2)
            end = month(end_y, m2)[1]
            return start, min(end, tomorrow)
    m = re.fullmatch(r"(\d{4})(?:-(\d{1,2}))?(?:-(\d{1,2}))?", t)
    if not m:
        return None
    try:
        y = int(m.group(1))
        if m.group(3):
            d = date(y, int(m.group(2)), int(m.group(3)))
            return (d, d + timedelta(days=1)) if d <= today else None
        if m.group(2):
            start, end = month(y, int(m.group(2)))
        else:
            start, end = date(y, 1, 1), date(y + 1, 1, 1)
    except ValueError:
        return None
    if start > today:
        return None
    return start, min(end, tomorrow)


def match_device(text: str | None, devices: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Appareils désignés dans une question : par leur nom, sinon par leur catégorie."""
    t = fold(text or "").strip()
    if not t:
        return []
    by_name = [d for d in devices if fold(d["name"]) == t] or [
        d for d in devices if t in fold(d["name"]) or fold(d["name"]) in t
    ]
    if by_name:
        return by_name
    cats = {cat for cat, words in CATEGORY_WORDS.items() if any(_has_word(t, w) or t == w for w in words)}
    cats |= {cat for lang in CATEGORY_LABELS.values() for cat, label in lang.items() if fold(label) == t}
    return [d for d in devices if d["category"] in cats]


def energy_cost(energy: dict[Any, float], prices: dict[Any, float]) -> tuple[float, float | None]:
    """(énergie kWh, coût €) d'une série horaire ; coût None si moins de 90 % des heures ont un prix."""
    kwh = sum(max(0.0, v) for v in energy.values())
    if kwh <= 0:
        return 0.0, 0.0
    priced = [(v, prices[ts]) for ts, v in energy.items() if v > 0 and ts in prices]
    covered = sum(v for v, _ in priced)
    if covered < 0.9 * kwh:
        return kwh, None
    cost = sum(v * p for v, p in priced) * kwh / covered
    return kwh, cost


# ------------------------------------------------------------------ consignes pour l'IA
def ai_instructions(kind: str, lang: str, payload: dict[str, Any], legend: dict[str, str], short: bool = False) -> str:
    """Consigne + données (déjà anonymes). L'IA ne fait que rédiger."""
    language = "en français" if lang == "fr" else "in English"
    if kind == "morning":
        what = "un conseil du matin pour profiter de la journée, 3 phrases au plus"
    elif kind == "monthly":
        what = ("le bilan du mois en 2 phrases" if short
                else "le bilan du mois en 5 à 8 phrases, en mettant en avant ce qui a changé et pourquoi")
    else:
        what = ("une alerte courte sur un appareil qui consomme plus que d'habitude, avec 1 ou 2 causes "
                "courantes présentées comme des pistes et non un diagnostic")
    data = {"donnees": payload}
    if legend:
        data["appareils"] = legend
    return (
        f"Rédige {language} {what}, sans jargon, pour l'occupant d'une maison. "
        "Utilise seulement les chiffres des données ci-dessous, sans en ajouter, sans calcul nouveau. "
        "Écris les appareils avec leur repère entre crochets, par exemple [APPAREIL_1], jamais autrement. "
        "Réponds par le texte seul.\n"
        + json.dumps(data, ensure_ascii=False, sort_keys=True)
    )
