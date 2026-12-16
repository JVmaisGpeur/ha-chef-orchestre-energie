"""v1.4.2 (Q5) : neige sur les panneaux.

Module de calcul pur (sans Home Assistant), testé à part. Cinq signes, chacun facultatif,
consultés dans un ordre réglable ; le premier qui répond l'emporte.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

SRC_ANSWER, SRC_CAMERA, SRC_PRODUCTION, SRC_GROUND, SRC_WEATHER = "answer", "camera", "production", "ground", "weather"
SOURCES = [SRC_ANSWER, SRC_CAMERA, SRC_PRODUCTION, SRC_GROUND, SRC_WEATHER]
DEFAULT_ORDER = list(SOURCES)

STATE_NONE, STATE_FORECAST, STATE_OBSERVED, STATE_SEEN, STATE_CONFIRMED, STATE_MELTING = (
    "none", "forecast", "observed", "seen", "confirmed", "melting",
)
STATES = [STATE_NONE, STATE_FORECAST, STATE_OBSERVED, STATE_SEEN, STATE_CONFIRMED, STATE_MELTING]
ACTIVE = (STATE_FORECAST, STATE_OBSERVED, STATE_SEEN, STATE_CONFIRMED)

COLD_C = 2.0  # neige possible à 2 °C ou moins
WHITE_SNOW = 0.50  # au moins 50 % de blanc : neige vue
WHITE_CLEAR = 0.20  # moins de 20 % : dégagé
LOW_PRODUCTION = 0.20  # production sous 20 % de la prévision…
LOW_HOURS = 2  # … pendant deux heures consécutives…
EXPECTED_PEAK_SHARE = 0.30  # … alors que la prévision attend au moins 30 % de la puissance crête
MELT_PRODUCTION = 0.50  # production repassée au-dessus de 50 % de la prévision : dégagé
SNOW_WEATHER = ("snowy", "snowy-rainy")
SNOW_MEMORY_H = 72
GROUND_HOUR = 10  # zone « sol » encore blanche après 10 h : neige, pas givre
MELT_DAY_C = 5.0
DARK_LUMA = 40  # image trop sombre
UNIFORM_STD = 5  # image uniforme (objectif couvert, embué)


# ------------------------------------------------------------------ image
@dataclass
class Zone:
    """Rectangle tracé sur l'image, en pourcentage (indépendant de la résolution)."""

    x: float
    y: float
    w: float
    h: float
    kind: str  # "panels" ou "ground"

    @classmethod
    def load(cls, data: dict) -> Zone | None:
        try:
            z = cls(float(data["x"]), float(data["y"]), float(data["w"]), float(data["h"]), str(data["kind"]))
        except (KeyError, TypeError, ValueError):
            return None
        if z.kind not in ("panels", "ground") or z.w <= 0 or z.h <= 0:
            return None
        z.x, z.y = max(0.0, min(100.0, z.x)), max(0.0, min(100.0, z.y))
        z.w, z.h = min(z.w, 100.0 - z.x), min(z.h, 100.0 - z.y)
        return z

    def dump(self) -> dict:
        return {"x": round(self.x, 2), "y": round(self.y, 2), "w": round(self.w, 2), "h": round(self.h, 2), "kind": self.kind}

    def box(self, width: int, height: int) -> tuple[int, int, int, int]:
        left = int(width * self.x / 100)
        top = int(height * self.y / 100)
        right = max(left + 1, int(width * (self.x + self.w) / 100))
        bottom = max(top + 1, int(height * (self.y + self.h) / 100))
        return left, top, min(right, width), min(bottom, height)


def is_white(r: int, g: int, b: int) -> bool:
    """Pixel « blanc » : clair et peu coloré (la neige sous un ciel gris reste grise-blanche)."""
    hi, lo = max(r, g, b), min(r, g, b)
    return lo >= 150 and hi - lo <= 40


def white_share(pixels: list[tuple[int, int, int]]) -> tuple[float | None, str | None]:
    """Part de blanc d'une zone, ou (None, raison) : « dark » ou « uniform »."""
    if not pixels:
        return None, "empty"
    lumas = [0.299 * r + 0.587 * g + 0.114 * b for r, g, b in pixels]
    mean = sum(lumas) / len(lumas)
    if mean < DARK_LUMA:
        return None, "dark"
    var = sum((v - mean) ** 2 for v in lumas) / len(lumas)
    if var ** 0.5 < UNIFORM_STD and mean < 200:
        return None, "uniform"
    white = sum(1 for p in pixels if is_white(*p))
    return round(white / len(pixels), 3), None


# ------------------------------------------------------------------ signes
@dataclass
class SnowInputs:
    now: datetime
    temperature: float | None = None  # sonde extérieure, sinon météo
    temp_max_today: float | None = None
    answer: str | None = None  # "yes" / "no", encore valable
    camera_white: float | None = None  # zone panneaux, None : pas de conclusion
    ground_white: float | None = None
    ground_after_10: bool = False  # zone sol encore blanche après 10 h
    low_production: bool = False  # sous 20 % de la prévision 2 h de suite, prévision ≥ 30 % de la crête
    production_recovered: bool = False  # au-dessus de 50 % de la prévision pendant une heure
    weather_configured: bool = False
    snowed_recently: bool = False  # la météo a dit « neige » dans les 72 h
    snow_forecast: bool = False  # neige dans les 24 h passées ou la nuit à venir, ≤ 2 °C au lever
    snow_coming: bool = False  # v1.4.6 : neige encore à venir (pas déjà tombée), ≤ 2 °C au lever


def _cold(t: float | None) -> bool:
    return t is not None and t <= COLD_C


def ground_fell(i: SnowInputs) -> bool:
    """Zone « sol » : il a neigé (givre écarté), jamais seule « panneaux couverts »."""
    return (
        i.ground_white is not None
        and i.ground_white >= WHITE_SNOW
        and _cold(i.temperature)
        and (i.ground_after_10 or i.snow_forecast)
    )


def signal(source: str, i: SnowInputs) -> str | None:
    """« yes », « no » ou None (pas de réponse) pour un signe."""
    if source == SRC_ANSWER:
        # v1.4.14 : « Non, dégagés » vaut pour la neige déjà tombée ; il ne cache pas
        # la neige encore annoncée (les autres signes en décident alors)
        if i.answer == "no" and i.snow_coming:
            return None
        return i.answer if i.answer in ("yes", "no") else None
    if source == SRC_CAMERA:
        if i.camera_white is None:
            return None
        if i.camera_white < WHITE_CLEAR:
            return "no"
        if i.camera_white >= WHITE_SNOW and _cold(i.temperature):
            return "yes"
        return None
    if source == SRC_PRODUCTION:
        if i.production_recovered:
            # v1.4.6 : panneaux dégagés maintenant, ce qui ne dit rien de la neige à venir
            return None if i.snow_coming else "no"
        if i.low_production and _cold(i.temperature):
            if i.weather_configured and not (i.snowed_recently or ground_fell(i)):
                return None  # un nuage imprévu
            return "yes"
        return None
    if source == SRC_GROUND:
        if i.production_recovered:
            return None  # jamais « couverts » quand la production est revenue
        return "yes" if ground_fell(i) else None
    if source == SRC_WEATHER:
        if i.production_recovered:
            # v1.4.6 : la neige déjà tombée a fondu, seule la neige à venir compte encore
            return "yes" if i.snow_coming else None
        return "yes" if i.snow_forecast else None
    return None


STATE_FOR = {
    SRC_ANSWER: STATE_CONFIRMED,
    SRC_CAMERA: STATE_SEEN,
    SRC_PRODUCTION: STATE_OBSERVED,
    SRC_GROUND: STATE_FORECAST,
    SRC_WEATHER: STATE_FORECAST,
}


@dataclass
class SnowTracker:
    state: str = STATE_NONE
    source: str | None = None
    since: str | None = None  # jour du premier signe
    answer: str | None = None
    answer_until: str | None = None  # ISO
    answer_at: str | None = None  # ISO, moment de la réponse
    last_snow_weather: str | None = None  # ISO, dernière fois que la météo a dit « neige »
    notified: str | None = None  # jour de la dernière notification
    morning_only: bool = False  # zone sol seule : prudence le matin
    snow_days: list[str] = field(default_factory=list)

    @classmethod
    def load(cls, data: dict | None) -> SnowTracker:
        data = data or {}
        known = {k: data[k] for k in cls.__dataclass_fields__ if k in data}
        t = cls(**known)
        if t.state not in STATES:
            t.state = STATE_NONE
        return t

    def dump(self) -> dict:
        return dict(self.__dict__)

    @property
    def active(self) -> bool:
        return self.state in ACTIVE

    def set_answer(self, answer: str, now: datetime) -> None:
        """Votre réponse vaut jusqu'à la fonte, au plus jusqu'à la fin du lendemain."""
        self.answer = answer
        self.answer_at = now.isoformat()
        end = datetime.combine(now.date() + timedelta(days=2), datetime.min.time(), now.tzinfo)
        self.answer_until = end.isoformat()

    def _answered_recently(self, now: datetime) -> bool:
        try:
            return bool(self.answer_at) and now - datetime.fromisoformat(self.answer_at) < timedelta(hours=1)
        except ValueError:
            return False

    def valid_answer(self, now: datetime) -> str | None:
        if not self.answer or not self.answer_until:
            return None
        try:
            until = datetime.fromisoformat(self.answer_until)
        except ValueError:
            return None
        return self.answer if now < until else None

    def note_weather(self, condition: str | None, now: datetime) -> None:
        if condition in SNOW_WEATHER:
            self.last_snow_weather = now.isoformat()

    def snowed_recently(self, now: datetime) -> bool:
        if not self.last_snow_weather:
            return False
        try:
            return now - datetime.fromisoformat(self.last_snow_weather) <= timedelta(hours=SNOW_MEMORY_H)
        except ValueError:
            return False

    def evaluate(self, i: SnowInputs, order: list[str]) -> tuple[str, bool]:
        """Met l'état à jour. Retourne (état, premier signe du jour ?)."""
        was_active = self.active
        order = [s for s in order if s in SOURCES] or DEFAULT_ORDER
        # v1.4.14 : votre réponse passe toujours en premier, quel que soit l'ordre choisi
        # (avant, une météo placée devant elle décidait seule et les boutons semblaient sans effet)
        order = [SRC_ANSWER] + [s for s in order if s != SRC_ANSWER]
        verdict, source = None, None
        if was_active and i.production_recovered and not i.snow_coming and not self._answered_recently(i.now):
            # v1.4.4 : panneaux dégagés, quel que soit le signe qui avait parlé (une réponse
            # « Oui » ou une image du matin ne retient plus la neige)
            verdict, source, order = "no", SRC_PRODUCTION, []
        for s in order:
            v = signal(s, i)
            if v is not None:
                verdict, source = v, s
                break
        today = i.now.date().isoformat()
        first = False
        if verdict == "yes":
            self.state = STATE_FOR[source]
            self.source = source
            self.morning_only = source == SRC_GROUND
            if not was_active:
                self.since = today
                first = self.notified != today
            # Neige seulement annoncée l'après-midi : c'est demain qui est concerné
            day = today
            if self.state == STATE_FORECAST and source == SRC_WEATHER and i.now.hour >= 12:
                day = (i.now.date() + timedelta(days=1)).isoformat()
            if day not in self.snow_days:
                self.snow_days = (self.snow_days + [day])[-60:]
        elif verdict == "no":
            if was_active:
                self.state = STATE_MELTING
                self.source = source
            elif self.state == STATE_MELTING and self.since != today:
                self.state = STATE_NONE
            self.morning_only = False
            if source != SRC_ANSWER:
                self.answer = None  # fonte constatée : la réponse ne vaut plus
        elif self.state == STATE_MELTING and self.since != today:
            self.state = STATE_NONE
            self.source = None
        return self.state, first

    def new_day(self, yesterday_max: float | None, yesterday_sunny: bool) -> None:
        """Une journée au-dessus de 5 °C avec du soleil : panneaux dégagés."""
        if self.active and yesterday_max is not None and yesterday_max > MELT_DAY_C and yesterday_sunny:
            self.state = STATE_MELTING
            self.answer = None
            self.morning_only = False

    def is_snow_day(self, d: date) -> bool:
        return d.isoformat() in self.snow_days


def solar_share(state: str, morning_only: bool, hour: int, temp_max: float | None) -> float:
    """Part de la prévision solaire comptée pendant la neige (Q5, validé le 29/11/2026)."""
    if state not in ACTIVE:
        return 1.0
    if morning_only:
        return 0.0 if hour < 12 else 1.0
    if temp_max is not None and temp_max <= 0:
        return 0.0  # la neige ne fond pas
    return 0.0 if hour < 12 else 0.5


def morning_check_due(now: datetime, sunrise: datetime | None, last: datetime | None) -> bool:
    """Caméra : 30 min après le lever du soleil, puis toutes les heures jusqu'à midi."""
    if sunrise is None:
        return False
    start = sunrise + timedelta(minutes=30)
    noon = now.replace(hour=12, minute=0, second=0, microsecond=0)
    if not (start <= now <= noon):
        return False
    return last is None or last < start or now - last >= timedelta(hours=1)


def low_production(actual: list[float], expected: list[float], peak_kwh: float) -> bool:
    """Deux heures consécutives sous 20 % de la prévision, quand elle attend ≥ 30 % de la crête."""
    run = 0
    for a, e in zip(actual, expected):
        if peak_kwh > 0 and e >= EXPECTED_PEAK_SHARE * peak_kwh and a < LOW_PRODUCTION * e:
            run += 1
            if run >= LOW_HOURS:
                return True
        else:
            run = 0
    return False


def production_recovered(actual: list[float], expected: list[float]) -> bool:
    """Une heure au-dessus de 50 % de la prévision (prévision non nulle)."""
    return any(e > 0.05 and a > MELT_PRODUCTION * e for a, e in zip(actual, expected))
