"""v1.4.2 : le Chef devient plus précis avec le temps (partie Home Assistant).

Journal des prévisions (Q1), indice de confiance (Q2), marge automatique (Q3), solaire
corrigé par le niveau et les ombres apprises (Q4), neige sur les panneaux (Q5). Les calculs
sont dans forecast.py et snow.py ; ce module les relie aux sources et au plan.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta
from io import BytesIO
import logging
from typing import TYPE_CHECKING, Any

from homeassistant.util import dt as dt_util

from . import sources as src
from .const import (
    CONF_HISTORY_WEEKS,
    CONF_NOTIFY_LEVEL,
    CONF_NOTIFY_SERVICE,
    CONF_OUTDOOR_TEMP,
    CONF_SNOW_CAMERA,
    CONF_SNOW_ORDER,
    CONF_SNOW_RISK,
    CONF_SOLAR_CORRECTION,
    CONF_WEATHER_ENTITY,
    DOMAIN,
    PROFILES,
    SNOW_ACTIONS,
)
from .consumption import WEEKDAY, day_type, fill_missing_hours, replay_hours
from .forecast import (
    SMOOTH_READS,
    Blend,
    Confidence,
    Journal,
    LevelNotice,
    Margin,
    battery_fills,
    blend,
    blend_weight,
    confidence,
    coverage,
    current_mask,
    level_factor,
    level_notice,
    margin,
    recent_solar_mean,
    replay_need,
    shaded_hours,
    smoothed,
)
from .usage import (
    DONE,
    EVENING_HOURS,
    LEARN_DAYS,
    SOURCE_ANNOUNCED,
    SOURCE_PROFILE,
    Evening,
    Usages,
    apply as apply_usage,
    learn as learn_usage,
    target_day,
)
from .snow import (
    DEFAULT_ORDER,
    SNOW_WEATHER,
    SnowInputs,
    SnowTracker,
    Zone,
    low_production,
    morning_check_due,
    production_recovered,
    solar_share,
    white_share,
)

if TYPE_CHECKING:
    from .planner import Battery, Step

_LOGGER = logging.getLogger(__name__)
SNOW_TICK = timedelta(minutes=10)
WEATHER_TICK = timedelta(hours=1)


def _hours_by_day(series: dict[datetime, float]) -> dict[date, list[float]]:
    """Valeurs horaires regroupées par jour local, 24 cases (heure locale). Une journée à
    une heure manquante est gardée, l'heure complétée par ses voisines (v1.4.10)."""
    out: dict[date, list[float | None]] = defaultdict(lambda: [None] * 24)
    for ts, v in series.items():
        lt = dt_util.as_local(ts)
        cur = out[lt.date()][lt.hour]
        out[lt.date()][lt.hour] = (cur or 0.0) + max(0.0, v)
    return {d: fill_missing_hours(v) for d, v in out.items() if sum(x is not None for x in v) >= 23}


def _image_white(content: bytes, zones: list[Zone]) -> dict[str, tuple[float | None, str | None]]:
    """Part de blanc par sorte de zone (exécuté hors de la boucle de Home Assistant)."""
    from PIL import Image  # Pillow est fourni avec Home Assistant

    img = Image.open(BytesIO(content)).convert("RGB")
    img.thumbnail((320, 320))
    w, h = img.size
    pixels: dict[str, list[tuple[int, int, int]]] = defaultdict(list)
    for z in zones:
        pixels[z.kind] += list(img.crop(z.box(w, h)).getdata())
    return {kind: white_share(px) for kind, px in pixels.items()}


class PrecisionMixin:
    """Ajouté au Chef d'orchestre (manager.Orchestrator)."""

    def _precision_init(self) -> None:
        self.journal = Journal()
        self.snow = SnowTracker()
        self.usages = Usages()
        self.evenings: dict[str, Evening] = {}
        self.evening_need: float | None = None
        self.camera_zones: list[Zone] = []
        self.confidence_info: Confidence | None = None
        self.margin_info: Margin | None = None
        self.shade_mask: list[float] = [1.0] * 24
        self.shade_days = 0
        self.shade_month: str | None = None
        self.notice: LevelNotice | None = None
        self.camera_white: dict[str, float | None] = {}
        self.camera_reason: str | None = None
        self._camera_checked: datetime | None = None
        self._ground_after_10 = False
        self._snow_checked: datetime | None = None
        self._weather_checked: datetime | None = None
        self._weather_hourly: list[dict] = []
        self._weather_daily: dict[str, float] = {}  # jour → maximum annoncé
        self._production: tuple[bool, bool] = (False, False)
        self._snow_day: str | None = None
        # v1.4.8 (D3) : poids du mélange, lectures du soir, solaire par jour civil
        self.blend_info: Blend | None = None
        self.solar_reads: dict[str, dict[str, float]] = {}
        self.solar_days: dict[str, dict[str, float | None]] = {}

    def _precision_restore(self, data: dict) -> None:
        self.journal = Journal(data.get("journal"))
        self.snow = SnowTracker.load(data.get("snow"))
        self.camera_zones = [z for z in (Zone.load(d) for d in data.get("camera_zones") or []) if z]
        self.usages = Usages(data.get("usages"))
        self.solar_reads = {k: dict(v) for k, v in (data.get("solar_reads") or {}).items() if isinstance(v, dict)}

    def _precision_dump(self) -> dict:
        return {
            "journal": self.journal.dump(),
            "snow": self.snow.dump(),
            "camera_zones": [z.dump() for z in self.camera_zones],
            "usages": self.usages.dump(),
            "solar_reads": self.solar_reads,
        }

    # -------------------------------------------------------------- solaire (Q4, Q5)
    @property
    def snow_enabled(self) -> bool:
        return self.cfg.get(CONF_SNOW_RISK, "auto") != "off"

    def solar_step_factor(self, start: datetime) -> float:
        """Niveau × ombre de l'heure × part comptée pendant la neige."""
        lt = dt_util.as_local(start)
        level = self.solar_factor if self.cfg[CONF_SOLAR_CORRECTION] else 1.0
        shade = self.shade_mask[lt.hour] if self.cfg[CONF_SOLAR_CORRECTION] else 1.0
        share = 1.0
        if self.snow_enabled and self.snow.active:
            share = solar_share(
                self.snow.state, self.snow.morning_only, lt.hour, self._weather_daily.get(lt.date().isoformat())
            )
        return level * shade * share

    def _blend_solar(self, periods, now: datetime) -> dict[date, float]:
        """D3 (v1.4.8) : facteur à appliquer au solaire corrigé de chaque jour civil.

        Jours à venir : médiane des 3 dernières lectures horaires de la prévision (un pic
        isolé ne change pas le plan du soir). Puis mélange avec la moyenne réelle récente,
        avec le poids mesuré sur le journal. Pas de mélange pendant la neige ni sans
        correction du solaire. Le total du jour est réparti selon la forme de la prévision.
        """
        today = dt_util.as_local(now).date()
        raw: dict[date, float] = defaultdict(float)
        corr: dict[date, float] = defaultdict(float)
        for s, _e, kwh in periods:
            d = dt_util.as_local(s).date()
            raw[d] += kwh
            corr[d] += kwh * self.solar_step_factor(s)
        self.blend_info = blend_weight(self.journal, today)
        hour_key = dt_util.as_local(now).replace(minute=0, second=0, microsecond=0).isoformat()
        use_mean = bool(self.cfg[CONF_SOLAR_CORRECTION]) and not (self.snow_enabled and self.snow.active)
        factors: dict[date, float] = {}
        days: dict[str, dict[str, float | None]] = {}
        for d in sorted(raw):
            if d < today:
                continue
            smooth = 1.0
            if d > today and raw[d] > 0:
                reads = self.solar_reads.setdefault(d.isoformat(), {})
                reads[hour_key] = round(raw[d], 3)
                for k in sorted(reads)[:-SMOOTH_READS]:
                    del reads[k]
                med = smoothed([reads[k] for k in sorted(reads)])
                smooth = med / raw[d] if med is not None else 1.0
            corrected = corr[d] * smooth
            mean = recent_solar_mean(self.journal, d) if use_mean else None
            used = blend(corrected, mean, self.blend_info.weight)
            if corr[d] > 0.05:
                factors[d] = used / corr[d]
            else:  # prévision nulle : rien à répartir heure par heure
                used = corr[d]
                factors[d] = 1.0
            days[d.isoformat()] = {
                "raw": round(raw[d], 2),
                "corrected": round(corrected, 2),
                "mean": None if mean is None else round(mean, 2),
                "used": round(used, 2),
            }
        self.solar_reads = {k: v for k, v in self.solar_reads.items() if k > today.isoformat()}
        self.solar_days = days
        return factors

    # -------------------------------------------------------------- journal (Q1) et marge (Q3)
    @staticmethod
    def _target_day(steps: list[Step]) -> date | None:
        """Journée que sert la prochaine charge de nuit : celle des heures pleines après la fenêtre."""
        seen_off = False
        for st in steps:
            if st.off_peak:
                seen_off = True
            elif seen_off:
                return dt_util.as_local(st.start).date()
        for st in steps:
            if not st.off_peak:
                return dt_util.as_local(st.start).date()
        return None

    def _precision_plan_inputs(self, steps: list[Step], battery: Battery, now: datetime, periods) -> float:
        """Avant le plan : journal du soir et marge du jour visé. Retourne la marge (fraction)."""
        fixed = PROFILES.get(self.profile_name, 0.10)
        target = self._target_day(steps)
        if target is None:
            self.margin_info = None
            return fixed
        day_steps = [st for st in steps if dt_util.as_local(st.start).date() == target]
        hp = [st for st in day_steps if not st.off_peak]
        need = sum(max(0.0, st.consumption_kwh - st.solar_kwh) for st in hp)
        priced = [st for st in hp if st.price is not None]
        if priced:
            weights = [max(0.0, st.consumption_kwh - st.solar_kwh) for st in priced]
            total = sum(weights)
            peak_price = (
                sum(w * st.price for w, st in zip(weights, priced)) / total if total > 0
                else sum(st.price for st in priced) / len(priced)
            )
        else:
            peak_price = 0.0
        first_hp = hp[0].start if hp else None
        tonight = [st for st in steps if st.off_peak and (first_hp is None or st.start < first_hp)]
        charge_price = min((st.price for st in tonight if st.price is not None), default=None)
        if charge_price is None:
            charge_price = min((st.price for st in steps if st.price is not None), default=0.0)
        night = sum(st.consumption_kwh for st in steps if first_hp is not None and st.start < first_hp)
        surplus = sum(max(0.0, st.solar_kwh - st.consumption_kwh) for st in day_steps)
        eff = self.efficiency_used
        eta_c = self.eta_charge or eff ** 0.5
        fills = battery_fills(battery.energy_kwh, night, need, surplus, eta_c, battery.range_kwh)
        n, reason = coverage(peak_price or 0.0, charge_price, eff, self.resale_price or 0.0, fills, self.profile_name, self._wear())
        self.margin_info = margin(self.journal, target, need, fixed, n, reason)
        self.confidence_info = confidence(self.journal, target)
        if now.hour >= 18:
            self._record_evening(steps, now, periods)
        return self.margin_info.fraction

    def _apply_usages(self, steps: list[Step], battery: Battery, now: datetime, margin_fraction: float) -> None:
        """U2 : après le journal et la marge, ajoute les usages annoncés au plan."""
        today = dt_util.as_local(now).date()
        self.usages.prune(today)
        local = [dt_util.as_local(st.start) for st in steps]
        step_h = (steps[1].start - steps[0].start).total_seconds() / 3600 if len(steps) > 1 else 0.25
        self.evenings = {}
        for key, ann in self.usages.plans.items():
            self.evenings[key] = apply_usage(
                steps, local, date.fromisoformat(key), ann, self.usages.learned,
                margin_fraction, battery.max_discharge_w, step_h,
            )
            # N2d (v1.4.9) : la journée reste comparable, sans l'énergie annoncée. La quantité
            # annoncée en entier : la part ajoutée au plan (extra_kwh) retombe à 0 une fois le
            # soir passé, et la prévision du soir, enregistrée avant les annonces, n'en a rien.
            self.journal.set_extra_real(date.fromisoformat(key), self.evenings[key].asked_kwh)
        day = today if any(
            t.date() == today and t.hour >= EVENING_HOURS.start and not st.off_peak for t, st in zip(local, steps)
        ) else today + timedelta(days=1)
        self.evening_need = round(sum(
            max(0.0, st.consumption_kwh - st.solar_kwh)
            for t, st in zip(local, steps)
            if t.date() == day and t.hour >= EVENING_HOURS.start and not st.off_peak
        ), 2)
        self.evening_day = day

    def usage_attributes(self) -> dict[str, Any]:
        now = dt_util.now()
        day = getattr(self, "evening_day", None)
        ev = self.evenings.get(day.isoformat()) if day else None
        plans = {}
        for when in ("today", "tomorrow"):
            e = self.evenings.get(target_day(now, when).isoformat())
            if e is not None and e.state != DONE:
                plans[when] = {"kwh": e.asked_kwh, "state": e.state, "capped": e.capped}
        return {
            "evening_need_kwh": self.evening_need,
            "evening_extra_kwh": ev.extra_kwh if ev else 0.0,
            "evening_source": SOURCE_ANNOUNCED if ev else SOURCE_PROFILE,
            "evening_power_capped": bool(ev and ev.capped),
            "usage_plans": plans,
            "usage_learned_kwh": self.usages.learned.kwh,
            "usage_learned": self.usages.learned.known,
        }

    async def async_plan_usage(self, when: str, kwh: float | None, power_w: float | None, cancel: bool) -> None:
        day = target_day(dt_util.now(), when)
        if cancel:
            self.usages.cancel(day)
        else:
            self.usages.announce(day, kwh, power_w)
        self._save()
        await self.async_update_plan()

    def _record_evening(self, steps: list[Step], now: datetime, periods) -> None:
        tomorrow = (now + timedelta(days=1)).date()
        day_steps = [st for st in steps if dt_util.as_local(st.start).date() == tomorrow]
        if not day_steps:
            return
        raw = [0.0] * 24
        for s, _e, kwh in periods:
            lt = dt_util.as_local(s)
            if lt.date() == tomorrow:
                raw[lt.hour] += kwh
        hp_hours = sorted({dt_util.as_local(st.start).hour for st in day_steps if not st.off_peak})
        # v1.4.8 (D3) : prévision corrigée (lissée) et valeur mélangée, gardées toutes deux
        info = self.solar_days.get(tomorrow.isoformat()) or {}
        used = sum(st.solar_kwh for st in day_steps)
        self.journal.record_forecast(
            tomorrow,
            day_type=day_type(tomorrow),
            consumption=sum(st.consumption_kwh for st in day_steps),
            solar=info["corrected"] if info.get("corrected") is not None else used,
            solar_raw=sum(raw),
            solar_hours_raw=raw,
            need=sum(max(0.0, st.consumption_kwh - st.solar_kwh) for st in day_steps if not st.off_peak),
            hp_hours=hp_hours,
            solar_blend=info.get("used"),
        )

    def _precision_learn(self, consumption: dict[datetime, float], solar: dict[datetime, float] | None, end: datetime) -> None:
        """La nuit : le réel des journées passées, puis niveau, ombres et confiance."""
        today = dt_util.as_local(end).date()
        # v1.4.5 (U2) : soirs de semaine complets des 28 derniers jours
        evenings: dict[date, dict[int, float]] = defaultdict(dict)
        for ts, v in consumption.items():
            lt = dt_util.as_local(ts)
            if lt.hour in EVENING_HOURS and day_type(lt.date()) == WEEKDAY and 0 < (today - lt.date()).days <= LEARN_DAYS:
                evenings[lt.date()][lt.hour] = max(0.0, v)
        self.usages.learned = learn_usage(
            [[e[h] for h in EVENING_HOURS] for e in evenings.values() if len(e) == len(EVENING_HOURS)]
        )
        cons_days = _hours_by_day(consumption)
        sol_days = _hours_by_day(solar) if solar is not None else {}
        # D6 (v1.4.8) : réel relu dans les statistiques pour les journées migrées
        for key in sorted(self.journal.rebuild):
            d = date.fromisoformat(key)
            if d in cons_days:
                self.journal.rebuild_day(
                    d, consumption_hours=cons_days[d], solar_hours=sol_days.get(d) if solar is not None else None
                )
        for key, rec in list(self.journal.days.items()):
            d = date.fromisoformat(key)
            if rec.closed or d >= today:
                continue
            self.journal.close_day(
                d,
                consumption_hours=cons_days.get(d),
                solar_hours=sol_days.get(d) if solar is not None else None,
                snow=self.snow.is_snow_day(d),
                announced=self.usages.was_announced(d),
            )
        # N2e (v1.4.9) : prévisions effacées par une migration, rejouées sur les seules
        # données d'avant chaque journée
        for rec in self.journal.replay_candidates():
            day_start = dt_util.start_of_local_day(date.fromisoformat(rec.day))
            hours = replay_hours(
                list(consumption.items()), day_start, int(self.cfg[CONF_HISTORY_WEEKS]),
                self.profile.daily_kwh_fallback,
            )
            replay_need(rec, hours)
        if solar is not None and self.cfg[CONF_SOLAR_CORRECTION]:
            pairs = [
                (r.solar_raw, r.solar_real)
                for k, r in self.journal.days.items()
                if r.closed and not r.snow_covered and r.solar_raw is not None and r.solar_real is not None
                and (today - date.fromisoformat(k)).days <= 14
            ]
            if len(pairs) < 3:  # premiers jours de la v1.4.2 : l'ancienne mémoire du soir
                pairs += [
                    (self.solar_history[d], sum(sol_days[date.fromisoformat(d)]))
                    for d in self.solar_history
                    if date.fromisoformat(d) in sol_days and d < today.isoformat()
                ]
            self.solar_factor = level_factor(pairs)
            self.shade_mask, self.shade_days, self.shade_month = current_mask(self.journal, today, self.solar_factor)
            self.notice = level_notice(self.journal, today, self.solar_factor)
            self._issue(
                "solar_level_bound",
                self.notice.alert,
                "solar_level_bound",
                {"level": self._fmt_num(self.solar_factor, 2)},
            )
        self.confidence_info = confidence(self.journal, today)

    # -------------------------------------------------------------- affichage
    def precision_attributes(self) -> dict[str, Any]:
        m = self.margin_info
        return {
            "margin_kwh": None if m is None else m.kwh,
            "margin_source": None if m is None else m.source,
            "margin_coverage": None if m is None or m.coverage is None else round(m.coverage * 100),
            "margin_reason": None if m is None else m.reason,
            "snow": self.snow.state if self.snow_enabled else "none",
            "snow_source": self.snow.source if self.snow_enabled and self.snow.state != "none" else None,
            "snow_morning_only": self.snow.morning_only,
            "snow_detection": self.snow_detection,
            "camera_entity": self.cfg.get(CONF_SNOW_CAMERA) or None,
            "camera_zones": [z.dump() for z in self.camera_zones],
            "camera_white": self.camera_white,
        }

    @property
    def snow_detection(self) -> str:
        """« off », « none » (aucune source) ou « on »."""
        if not self.snow_enabled:
            return "off"
        if not any(self.cfg.get(k) for k in (CONF_WEATHER_ENTITY, CONF_OUTDOOR_TEMP, CONF_SNOW_CAMERA)):
            return "none"
        return "on"

    def solar_attributes(self) -> dict[str, Any]:
        n = self.notice
        return {
            "correction_factor": self.solar_factor,
            "shade_mask": self.shade_mask,
            "shade_month": self.shade_month,
            "shade_days": self.shade_days,
            "shaded_hours": [{"start": a, "end": b, "loss": c} for a, b, c in shaded_hours(self.shade_mask)],
            "level_notice": bool(n and n.show),
            "level_alert": bool(n and n.alert),
            # v1.4.8 (D3) : mélange avec la moyenne récente
            "blend_weight": None if self.blend_info is None else self.blend_info.weight,
            "blend_learning": None if self.blend_info is None else self.blend_info.learning,
            "blend_days": None if self.blend_info is None else self.blend_info.days,
            "blend_error_forecast": None if self.blend_info is None else self.blend_info.error_forecast,
            "blend_error_mean": None if self.blend_info is None else self.blend_info.error_mean,
            "solar_days": self.solar_days,
        }

    def confidence_attributes(self) -> dict[str, Any]:
        c = self.confidence_info
        excluded = self.journal.excluded(dt_util.now().date()) if self.journal else {}
        if c is None:
            return {"note": "learning", "days": 0, "excluded": excluded}
        return {
            "excluded": excluded,
            "note": c.note,
            "error_90": c.error_90,
            "days": c.days,
            "mean_need": c.mean_need,
            "consumption_error": c.mean_consumption_error,
            "solar_error": c.mean_solar_error,
        }

    # -------------------------------------------------------------- services
    async def async_snow_answer(self, answer: str) -> None:
        now = dt_util.now()
        self.snow.set_answer(answer, now)
        self._snow_checked = None
        await self._async_snow_tick(now, force=True)

    async def async_set_camera_zones(self, zones: list[dict]) -> None:
        self.camera_zones = [z for z in (Zone.load(d) for d in zones) if z]
        self._save()
        self._notify_listeners()

    async def async_dismiss_solar_notice(self) -> None:
        self.journal.notice_dismissed = self.solar_factor
        if self.notice:
            self.notice.show = False
        self._save()
        self._notify_listeners()

    async def async_on_notification_action(self, action: str) -> None:
        if action == SNOW_ACTIONS["yes"]:
            await self.async_snow_answer("yes")
        elif action == SNOW_ACTIONS["no"]:
            await self.async_snow_answer("no")

    # -------------------------------------------------------------- neige (Q5)
    def _temperature(self) -> float | None:
        t = src.state_float(self.hass, self.cfg.get(CONF_OUTDOOR_TEMP))
        if t is not None:
            return t
        w = self.cfg.get(CONF_WEATHER_ENTITY)
        st = self.hass.states.get(w) if w else None
        try:
            return float(st.attributes.get("temperature")) if st else None
        except (TypeError, ValueError):
            return None

    async def _async_weather(self, now: datetime) -> None:
        w = self.cfg.get(CONF_WEATHER_ENTITY)
        if not w:
            return
        st = self.hass.states.get(w)
        self.snow.note_weather(st.state if st else None, now)
        if self._weather_checked and now - self._weather_checked < WEATHER_TICK:
            return
        self._weather_checked = now
        for kind in ("hourly", "daily"):
            try:
                resp = await self.hass.services.async_call(
                    "weather", "get_forecasts", {"entity_id": w, "type": kind}, blocking=True, return_response=True
                )
            except Exception as err:  # noqa: BLE001 - une météo sans ce type de prévision
                _LOGGER.debug("Prévision météo %s indisponible : %s", kind, err)
                continue
            items = ((resp or {}).get(w) or {}).get("forecast") or []
            if kind == "hourly":
                self._weather_hourly = items
            else:
                daily: dict[str, float] = {}
                for it in items:
                    when = dt_util.parse_datetime(str(it.get("datetime", "")))
                    if when is not None and it.get("temperature") is not None:
                        daily[dt_util.as_local(when).date().isoformat()] = float(it["temperature"])
                self._weather_daily = daily
        if self._weather_hourly and not self._weather_daily:
            daily = defaultdict(lambda: -100.0)
            for it in self._weather_hourly:
                when = dt_util.parse_datetime(str(it.get("datetime", "")))
                if when is not None and it.get("temperature") is not None:
                    k = dt_util.as_local(when).date().isoformat()
                    daily[k] = max(daily[k], float(it["temperature"]))
            self._weather_daily = dict(daily)

    def _snow_forecast(self, now: datetime, sunrise: datetime | None) -> tuple[bool, bool]:
        """(neige dans les 24 h passées ou à venir, neige encore à venir), avec 2 °C ou moins au lever."""
        if not self.cfg.get(CONF_WEATHER_ENTITY):
            return False, False
        recent = bool(self.snow.last_snow_weather) and now - (
            dt_util.parse_datetime(self.snow.last_snow_weather) or now - timedelta(days=9)
        ) <= timedelta(hours=24)
        horizon = now + timedelta(hours=18)
        coming = False
        cold = None
        for it in self._weather_hourly:
            when = dt_util.parse_datetime(str(it.get("datetime", "")))
            if when is None or when < now - timedelta(hours=1) or when > horizon:
                continue
            if it.get("condition") in SNOW_WEATHER:
                coming = True
            if sunrise is not None and abs((when - sunrise).total_seconds()) <= 5400 and it.get("temperature") is not None:
                cold = float(it["temperature"]) if cold is None else min(cold, float(it["temperature"]))
        if cold is None:
            cold = self._temperature()
        cold_ok = cold is not None and cold <= 2.0
        return (recent or coming) and cold_ok, coming and cold_ok

    def _sunrise(self, now: datetime) -> datetime | None:
        from homeassistant.helpers.sun import get_astral_event_date

        when = get_astral_event_date(self.hass, "sunrise", dt_util.as_local(now).date())
        if when is not None and when < now - timedelta(hours=12):
            when = get_astral_event_date(self.hass, "sunrise", dt_util.as_local(now).date() + timedelta(days=1))
        return dt_util.as_local(when) if when else None

    def _next_sunrise(self, now: datetime) -> datetime | None:
        """Prochain lever (le soir, celui de demain) : c'est lui que regarde la météo prévue."""
        from homeassistant.helpers.sun import get_astral_event_date

        day = dt_util.as_local(now).date()
        when = get_astral_event_date(self.hass, "sunrise", day)
        if when is not None and when < now:
            when = get_astral_event_date(self.hass, "sunrise", day + timedelta(days=1))
        return dt_util.as_local(when) if when else None

    async def _async_camera(self, now: datetime, temperature: float | None, sunrise: datetime | None) -> None:
        cam = self.cfg.get(CONF_SNOW_CAMERA)
        if not cam or not self.camera_zones:
            return
        if temperature is None or temperature > 2.0:
            return
        if not morning_check_due(now, sunrise, self._camera_checked):
            return
        self._camera_checked = now
        try:
            from homeassistant.components.camera import async_get_image

            image = await async_get_image(self.hass, cam, timeout=15)
            result = await self.hass.async_add_executor_job(_image_white, image.content, self.camera_zones)
        except Exception as err:  # noqa: BLE001 - caméra absente, Pillow manquant, image illisible
            _LOGGER.debug("Image de la caméra illisible : %s", err)
            return
        self.camera_white = {k: v[0] for k, v in result.items()}
        self.camera_reason = next((v[1] for v in result.values() if v[1]), None)
        ground = self.camera_white.get("ground")
        if ground is not None and ground >= 0.5 and now.hour >= 10:
            self._ground_after_10 = True

    async def _async_production(self, now: datetime) -> None:
        """Production d'aujourd'hui, heure par heure, comparée à la prévision corrigée."""
        ids = self._solar_actual_ids
        if not ids:
            self._production = (False, False)
            return
        start = dt_util.start_of_local_day(now)
        end = now.replace(minute=0, second=0, microsecond=0)
        if end <= start:
            return
        try:
            got = await src.async_hourly_sums(self.hass, ids, start - timedelta(hours=1), end)
        except Exception:  # noqa: BLE001
            return
        from .consumption import hourly_changes

        real = [0.0] * 24
        for pts in got.values():
            for ts, v in hourly_changes(pts):
                lt = dt_util.as_local(ts)
                if lt.date() == start.date():
                    real[lt.hour] += max(0.0, v)
        periods, _read = await src.async_solar_periods(self.hass, self.cfg.get("solar_entry_ids") or [])
        expected = [0.0] * 24
        for s, _e, kwh in periods:
            lt = dt_util.as_local(s)
            if lt.date() == start.date():
                level = self.solar_factor if self.cfg[CONF_SOLAR_CORRECTION] else 1.0
                expected[lt.hour] += kwh * level * self.shade_mask[lt.hour]
        hours = dt_util.as_local(end).hour
        real, expected = real[:hours], expected[:hours]
        self._production = (
            low_production(real, expected, self.journal.peak_kwh),
            production_recovered(real[-1:], expected[-1:]),
        )

    async def _async_snow_tick(self, now: datetime, *, force: bool = False) -> bool:
        """Toutes les 10 minutes : signes de neige. Retourne True si le plan doit être refait."""
        if not self.snow_enabled:
            if self.snow.state != "none":
                self.snow.state, self.snow.source = "none", None
                return True
            return False
        if not force and self._snow_checked and now - self._snow_checked < SNOW_TICK:
            return False
        self._snow_checked = now
        today = dt_util.as_local(now).date().isoformat()
        if self._snow_day != today:
            if self._snow_day is not None:
                y = self._weather_daily.get(self._snow_day)
                self.snow.new_day(y, self.journal.days.get(self._snow_day) is not None and bool(
                    (self.journal.days[self._snow_day].solar_real or 0) > 0.5 * (self.journal.days[self._snow_day].solar_prev or 1e9)
                ))
            self._snow_day = today
            self._ground_after_10 = False
            self.camera_white = {}
        await self._async_weather(now)
        temperature = self._temperature()
        sunrise = self._sunrise(now)
        await self._async_camera(now, temperature, sunrise)
        if sunrise is not None and now >= sunrise:
            await self._async_production(now)
        else:
            self._production = (False, False)
        forecast, coming = self._snow_forecast(now, self._next_sunrise(now))
        inputs = SnowInputs(
            now=now,
            temperature=temperature,
            temp_max_today=self._weather_daily.get(today),
            answer=self.snow.valid_answer(now),
            camera_white=self.camera_white.get("panels"),
            ground_white=self.camera_white.get("ground"),
            ground_after_10=self._ground_after_10,
            low_production=self._production[0],
            production_recovered=self._production[1],
            weather_configured=bool(self.cfg.get(CONF_WEATHER_ENTITY)),
            snowed_recently=self.snow.snowed_recently(now),
            snow_forecast=forecast,
            snow_coming=coming,
        )
        before = (self.snow.state, self.snow.morning_only)
        order = [s for s in (self.cfg.get(CONF_SNOW_ORDER) or DEFAULT_ORDER)]
        state, first = self.snow.evaluate(inputs, order)
        if first:
            self.snow.notified = today
            await self._async_snow_question()
        self._save()
        changed = (state, self.snow.morning_only) != before
        if changed:
            self._notify_listeners()
        return changed

    async def _async_snow_question(self) -> None:
        """Au premier signe : « Neige sur les panneaux ? Oui / Non » (niveau « alertes »)."""
        service = (self.cfg.get(CONF_NOTIFY_SERVICE) or "").strip().removeprefix("notify.")
        if not service or self.cfg[CONF_NOTIFY_LEVEL] == "none":
            return
        from homeassistant.helpers.translation import async_get_translations

        lang = self.hass.config.language
        texts = await async_get_translations(self.hass, lang, "exceptions", {DOMAIN})
        base = f"component.{DOMAIN}.exceptions"
        message = texts.get(f"{base}.notify_snow.message", "Snow on the panels?")
        title = texts.get(f"{base}.notify_title.message", "Chef d'orchestre")
        yes = texts.get(f"{base}.notify_snow_yes.message", "Yes")
        no = texts.get(f"{base}.notify_snow_no.message", "No")
        data = {"actions": [{"action": SNOW_ACTIONS["yes"], "title": yes}, {"action": SNOW_ACTIONS["no"], "title": no}]}
        try:
            await self.hass.services.async_call(
                "notify", service, {"title": title, "message": message, "data": data}, blocking=False
            )
        except Exception as err:  # noqa: BLE001
            _LOGGER.warning("Notification impossible (%s) : %s", service, err)
