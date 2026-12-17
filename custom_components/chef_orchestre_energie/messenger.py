"""v1.5.0 (spécification 1.7.0) : SEE parle.

Conseil du matin, bilan du mois, appareil qui dérive, canaux (notification, SMS ou les
deux), rédaction par l'IA de Home Assistant (entité ai_task) et API en lecture seule pour
les assistants. L'IA ne décide de rien et ne commande rien : elle met en phrases des
chiffres anonymes calculés ici. Sans IA, les mêmes messages partent avec un texte fixe.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import date, datetime, time, timedelta
import json
import logging
from typing import TYPE_CHECKING, Any

import voluptuous as vol

from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry as ar, llm
from homeassistant.helpers.event import async_track_sunrise, async_track_time_change
from homeassistant.helpers.translation import async_get_translations
from homeassistant.util import dt as dt_util

from . import messages as M
from . import sources as src
from .consumption import energy_dashboard_stats, hourly_changes
from .const import (
    CONF_AI_TASK,
    CONF_DRIFT,
    CONF_GRID_EXPORT,
    CONF_GRID_IMPORT,
    CONF_LOADS,
    CONF_MONTHLY,
    CONF_MORNING,
    CONF_MORNING_DAYS,
    CONF_MORNING_TIME,
    CONF_MORNING_USEFUL,
    CONF_MORNING_WHEN,
    CONF_NOTIFY_SERVICE,
    CONF_OUTDOOR_TEMP,
    CONF_SMS_ENTITY,
    CONF_SOLAR_ACTUAL,
    CONF_TARIFF_ENTRY,
    CONTROLLER_NAME,
    DEFAULTS,
    DOMAIN,
    LOAD_CATEGORY,
    LOAD_ENERGY_SENSOR,
    LOAD_KIND,
    LOAD_NAME,
    STEP_MINUTES,
    TARIFF_DOMAIN,
)
from .planner import PLAN_CHARGE

if TYPE_CHECKING:
    from .manager import Orchestrator

_LOGGER = logging.getLogger(__name__)
REPORT_HOUR = 8  # le bilan du 1er et la recherche des dérives partent à 8 h 05
TEMPO_COLORS = {"rouge": "rouge", "red": "rouge", "blanc": "blanc", "white": "blanc", "bleu": "bleu", "blue": "bleu"}
API_NAME = "Énergie – SEE"


class Messenger:
    """Messages de SEE ; un par entrée de configuration, porté par l'orchestrateur."""

    def __init__(self, orch: Orchestrator) -> None:
        self.orch = orch
        self.hass: HomeAssistant = orch.hass
        self.advice: dict[str, Any] | None = None  # dernier conseil du matin
        self.received: list[dict] = []
        self.report: dict[str, Any] | None = None  # dernier bilan du mois
        self.drift_sent: dict[str, str] = {}  # appareil → mois de la dernière alerte
        self.drift_found: list[dict[str, Any]] = []
        self.last_ai_error: str | None = None

    # ------------------------------------------------------------ réglages, mémoire
    @property
    def cfg(self) -> dict[str, Any]:
        return self.orch.cfg

    @property
    def lang(self) -> str:
        return M.lang_of(self.hass.config.language)

    def restore(self, data: dict) -> None:
        m = data.get("messages") or {}
        self.advice = m.get("advice")
        # v1.5.2 : conseils réellement envoyés, pour les retrouver dans la carte
        self.received = list(m.get("received") or [])
        if not self.received and self.advice and self.advice.get("sent"):
            a = self.advice
            self.received = [{"at": a.get("at") or a.get("date"), "text": a.get("text"), "ai": bool(a.get("ai"))}]
        self.report = m.get("report")
        self.drift_sent = dict(m.get("drift_sent") or {})

    def dump(self) -> dict:
        return {"messages": {"advice": self.advice, "received": self.received, "report": self.report,
                             "drift_sent": self.drift_sent}}

    def start(self) -> list[Callable[[], None]]:
        hass, cfg = self.hass, self.cfg
        unsubs: list[Callable[[], None]] = []
        if cfg.get(CONF_MORNING):
            if cfg.get(CONF_MORNING_WHEN) == "sunrise":
                unsubs.append(async_track_sunrise(hass, self._on_morning))
            else:
                try:
                    t = time.fromisoformat(str(cfg.get(CONF_MORNING_TIME) or DEFAULTS[CONF_MORNING_TIME]))
                except ValueError:
                    t = time(7, 30)
                unsubs.append(async_track_time_change(hass, self._on_morning, hour=t.hour, minute=t.minute, second=0))
        if cfg.get(CONF_MONTHLY) or cfg.get(CONF_DRIFT):
            unsubs.append(async_track_time_change(hass, self._on_daily, hour=REPORT_HOUR, minute=5, second=0))
        try:
            unsubs.append(llm.async_register_api(hass, SeeApi(hass, self)))
        except Exception as err:  # noqa: BLE001 - API déjà déclarée, assistant absent
            _LOGGER.debug("API pour l'assistant non déclarée : %s", err)
        return unsubs

    async def _on_morning(self, *_args) -> None:
        await self.async_morning()

    async def _on_daily(self, *_args) -> None:
        now = dt_util.now()
        if self.cfg.get(CONF_MONTHLY) and now.day == 1:
            await self.async_monthly()
        if self.cfg.get(CONF_DRIFT):
            await self.async_check_drift()

    async def _title(self, key: str) -> str:
        lang = self.hass.config.language
        texts = await async_get_translations(self.hass, lang, "exceptions", {DOMAIN})
        if not texts and lang != "en":
            texts = await async_get_translations(self.hass, "en", "exceptions", {DOMAIN})
        return texts.get(f"component.{DOMAIN}.exceptions.{key}.message", CONTROLLER_NAME)

    # ------------------------------------------------------------ canaux (I6)
    @property
    def sms_target(self) -> str | None:
        return (self.cfg.get(CONF_SMS_ENTITY) or "").strip() or None

    async def deliver(self, kind: str, title: str, text: str, short: str | None = None) -> list[str]:
        """Envoie un message par le ou les canaux choisis pour son type ; un envoi par canal."""
        sent: list[str] = []
        for channel in M.channels(kind, self.cfg, bool(self.sms_target)):
            try:
                if channel == "notification":
                    service = (self.cfg.get(CONF_NOTIFY_SERVICE) or "").strip().removeprefix("notify.")
                    if not service:
                        continue
                    await self.hass.services.async_call(
                        "notify", service, {"title": title, "message": text}, blocking=False
                    )
                else:
                    await self._send_sms(M.sms_text(text, self.lang, short))
                sent.append(channel)
            except Exception as err:  # noqa: BLE001
                _LOGGER.warning("Message %s non envoyé par %s : %s", kind, channel, err)
        return sent

    async def _send_sms(self, text: str) -> None:
        target = self.sms_target
        if not target:
            return
        if self.hass.states.get(target) is not None:
            # Entité de notification : action standard
            await self.hass.services.async_call(
                "notify", "send_message", {"entity_id": target, "message": text}, blocking=False
            )
        else:
            # Ancien service de notification (par exemple notify.free_mobile)
            await self.hass.services.async_call(
                "notify", target.removeprefix("notify."), {"message": text}, blocking=False
            )

    # ------------------------------------------------------------ anonymisation (I5)
    def devices(self, prefs: dict | None = None) -> list[dict[str, Any]]:
        """Appareils connus : lignes de SEE (avec compteur d'énergie) et tableau Énergie."""
        out: list[dict[str, Any]] = []
        seen: set[str] = set()
        for load in self.cfg.get(CONF_LOADS) or []:
            name = load.get(LOAD_NAME) or ""
            sensor = load.get(LOAD_ENERGY_SENSOR)
            out.append({
                "key": sensor or f"load:{name}", "name": name, "sensor": sensor,
                "category": load.get(LOAD_CATEGORY) or M.guess_category(name, load.get(LOAD_KIND)),
            })
            if sensor:
                seen.add(sensor)
        for d in (prefs or {}).get("device_consumption") or []:
            stat = d.get("stat_consumption")
            if not stat or stat in seen:
                continue
            seen.add(stat)
            st = self.hass.states.get(stat)
            name = d.get("name") or (st.name if st else stat)
            out.append({"key": stat, "name": name, "sensor": stat, "category": M.guess_category(name)})
        return out

    def _forbidden(self) -> list[str]:
        """Noms qui ne quittent jamais la maison : lieu, pièces, personnes, fournisseurs, offres."""
        hass = self.hass
        names: list[str] = [hass.config.location_name or ""]
        try:
            names += [a.name for a in ar.async_get(hass).async_list_areas()]
        except Exception:  # noqa: BLE001
            pass
        names += [st.name for st in hass.states.async_all("person")]
        for key in ("offre",):
            eid = self.orch.tariff_entities.get(key)
            st = hass.states.get(eid) if eid else None
            if st:
                names += [st.state] + [str(st.attributes.get(a) or "") for a in ("fournisseur", "nom_offre", "offre")]
        for line in self._offer_lines():
            names += [str(line.get("fournisseur") or ""), str(line.get("offre") or "")]
        generic = {M.fold(w) for labels in M.OFFER_TYPES.values() for label in labels.values() for w in [label, *label.split()]}
        generic |= {"tempo", "base", "home", "maison", "unknown", "unavailable", "offre", "offer"}
        return [n for n in dict.fromkeys(names) if n and M.fold(n).strip() not in generic]

    def anonymizer(self, devices: list[dict[str, Any]] | None = None) -> M.Anonymizer:
        devs = devices if devices is not None else self.devices()
        return M.Anonymizer(
            lang=self.lang, devices=[(d["name"], d["category"]) for d in devs], forbidden=self._forbidden()
        )

    # ------------------------------------------------------------ rédaction par l'IA
    async def compose(
        self, kind: str, payload: dict[str, Any], fixed: str, anon: M.Anonymizer, *, short: bool = False
    ) -> tuple[str, bool]:
        """Texte rédigé par l'IA (vrais noms remis), ou le texte fixe. Retourne (texte, par l'IA)."""
        entity = (self.cfg.get(CONF_AI_TASK) or "").strip()
        if not entity or not self.hass.services.has_service("ai_task", "generate_data"):
            return fixed, False
        legend = anon.legend() if kind == "drift" else {}
        data = json.dumps({"donnees": payload, "appareils": legend}, ensure_ascii=False)
        leaks = anon.leaks(data)
        if leaks:
            kinds = sorted({x if x in ("e-mail", "phone", "number", "gps") else "nom connu" for x in leaks})
            _LOGGER.warning("Message %s : donnée personnelle dans les données (%s), rien n'est envoyé à l'IA ; texte fixe", kind, ", ".join(kinds))
            return fixed, False
        instructions = M.ai_instructions(kind, self.lang, payload, legend, short)
        _LOGGER.debug("Envoyé à l'IA (%s) : %s", entity, instructions)
        try:
            async with asyncio.timeout(M.AI_TIMEOUT_S):
                resp = await self.hass.services.async_call(
                    "ai_task", "generate_data",
                    {"task_name": f"SEE {kind}", "entity_id": entity, "instructions": instructions},
                    blocking=True, return_response=True,
                )
        except TimeoutError:
            self.last_ai_error = "timeout"
            _LOGGER.warning("IA trop lente (plus de %s s) pour le message %s : texte fixe", M.AI_TIMEOUT_S, kind)
            return fixed, False
        except Exception as err:  # noqa: BLE001
            self.last_ai_error = "error"
            _LOGGER.warning("IA indisponible pour le message %s (%s) : texte fixe", kind, M.short_error(err))
            _LOGGER.debug("Erreur complète de l'IA : %s", err)
            return fixed, False
        text = str((resp or {}).get("data") or "").strip()
        if not text or len(text) > 2000:
            self.last_ai_error = "empty"
            _LOGGER.warning("Réponse de l'IA vide ou trop longue pour le message %s : texte fixe", kind)
            return fixed, False
        bad = M.invented_numbers(text, M.allowed_numbers(payload))
        if bad:
            self.last_ai_error = "numbers"
            _LOGGER.warning("L'IA a écrit des chiffres absents des données (%s) : texte fixe", ", ".join(f"{v:g}" for v in bad))
            return fixed, False
        self.last_ai_error = None
        _LOGGER.debug("Reçu de l'IA : %s", text)
        return anon.restore(text), True

    # ------------------------------------------------------------ conseil du matin (I1)
    def morning_facts(self, now: datetime) -> M.MorningFacts:
        o = self.orch
        plan = o.plan
        today = dt_util.as_local(now).date()
        f = M.MorningFacts()
        info = (getattr(o, "solar_days", None) or {}).get(today.isoformat())
        if info and info.get("used") is not None:
            f.solar_kwh = float(info["used"])
        if plan is not None:
            step_h = STEP_MINUTES / 60
            steps = [s for s in plan.steps if dt_util.as_local(s.start).date() == today and s.start >= now - timedelta(minutes=STEP_MINUTES)]
            if f.solar_kwh is None and steps:
                f.solar_kwh = sum(s.solar_kwh for s in steps)
            f.surplus = M.surplus_window(
                [(dt_util.as_local(s.start).hour, (s.solar_kwh - s.consumption_kwh) / step_h) for s in steps],
                max(1, round(1 / step_h)),
            )
            if plan.state == PLAN_CHARGE and plan.charge_start is not None:
                f.night = "charge"
                f.night_start = dt_util.as_local(plan.charge_start).hour
                f.night_soc = plan.target_soc
            elif plan.night_on_battery == "active":
                f.night = "battery"
        f.soc = src.state_float(self.hass, o.battery_entities.get("electric_level"))
        tempo = (src.state_str(self.hass, o.tariff_entities.get("tempo_aujourdhui")) or "").lower()
        f.tempo = TEMPO_COLORS.get(tempo)
        for c in getattr(o, "ev_charges", None) or []:
            start = dt_util.parse_datetime(str(c.get("start") or ""))
            if start and dt_util.as_local(start).date() == today:
                f.ev.append(dt_util.as_local(start).hour)
        return f

    async def async_morning(self, *, force: bool = False) -> str | None:
        now = dt_util.now()
        if not force and M.WEEKDAYS[now.weekday()] not in (self.cfg.get(CONF_MORNING_DAYS) or M.WEEKDAYS):
            return None
        facts = self.morning_facts(now)
        fixed = M.morning_text(facts, self.lang)
        useful = facts.actionable
        if not force and self.cfg.get(CONF_MORNING_USEFUL, True) and not useful:
            self.advice = {"date": now.date().isoformat(), "text": fixed, "ai": False, "sent": False, "useful": False}
            self.orch._save()
            self.orch._notify_listeners()
            return None
        text, by_ai = await self.compose("morning", facts.payload(), fixed, self.anonymizer([]))
        self.advice = {"date": now.date().isoformat(), "at": now.isoformat(timespec="minutes"), "text": text,
                       "ai": by_ai, "sent": True, "useful": useful}
        self.received = ([{"at": self.advice["at"], "text": text, "ai": by_ai}] + self.received)[: M.RECEIVED_MAX]
        await self.deliver("morning", await self._title("advice_title"), text)
        self.orch._save()
        self.orch._notify_listeners()
        return text

    # ------------------------------------------------------------ séries d'énergie
    async def _series(self, ids: list[str], start: datetime, end: datetime) -> dict[datetime, float] | None:
        """Énergie heure par heure (kWh) de plusieurs compteurs ; None si aucun relevé."""
        ids = [i for i in ids if i]
        if not ids:
            return None
        sums = await src.async_hourly_sums(self.hass, ids, start - timedelta(hours=1), end)
        out: dict[datetime, float] = {}
        found = False
        for pts in sums.values():
            for ts, v in hourly_changes(pts):
                if start <= ts < end:
                    found = True
                    out[ts] = out.get(ts, 0.0) + v
        return out if found else None

    async def _prices(self, start: datetime, end: datetime) -> dict[datetime, float]:
        return await src.async_hourly_means(self.hass, self.orch.tariff_entities.get("prix_actuel"), start, end)

    async def _flows(self) -> dict[str, list[str]]:
        cfg = self.cfg
        if cfg.get(CONF_GRID_IMPORT):
            flows = {"import": [cfg[CONF_GRID_IMPORT]], "export": [x for x in [cfg.get(CONF_GRID_EXPORT)] if x], "solar": []}
        else:
            flows = energy_dashboard_stats(await src.async_energy_prefs(self.hass))
        if cfg.get(CONF_SOLAR_ACTUAL):
            flows["solar"] = [cfg[CONF_SOLAR_ACTUAL]]
        return flows

    @staticmethod
    def _local(d: date) -> datetime:
        return dt_util.start_of_local_day(d)

    # ------------------------------------------------------------ bilan du mois (I2)
    def _offer_lines(self) -> list[dict[str, Any]]:
        entry = self.cfg.get(CONF_TARIFF_ENTRY)
        if not entry:
            return []
        found = src.find_entities(self.hass, TARIFF_DOMAIN, ("meilleure_offre",), config_entry_id=entry)
        st = self.hass.states.get(found.get("meilleure_offre", ""))
        lines = st.attributes.get("comparatif") if st else None
        return [l for l in lines or [] if isinstance(l, dict)]

    def offers(self) -> dict[str, Any] | None:
        """Comparatif de Tarifs, sans fournisseur ni nom commercial."""
        lines = [l for l in self._offer_lines() if l.get("total") is not None]
        if not lines:
            return None
        entry = self.cfg.get(CONF_TARIFF_ENTRY)
        found = src.find_entities(self.hass, TARIFF_DOMAIN, ("economie_possible",), config_entry_id=entry)
        saving = src.state_float(self.hass, found.get("economie_possible"))
        current = next((l for l in lines if l.get("actuel")), None)
        lang = self.lang
        return {
            "offre_actuelle": M.offer_label(current.get("type_offre"), lang) if current else None,
            "meilleure_offre": M.offer_label(lines[0].get("type_offre"), lang),
            "economie_possible_eur_an": M.round_eur(saving) if saving is not None else None,
            "offres": [
                {"type": M.offer_label(l.get("type_offre"), lang), "total_eur_an": M.round_eur(l["total"]),
                 "actuelle": bool(l.get("actuel"))}
                for l in lines[:6]
            ],
        }

    async def monthly_facts(self, first: date) -> M.MonthlyFacts:
        nxt = date(first.year + (first.month == 12), first.month % 12 + 1, 1)
        start, end = self._local(first), self._local(nxt)
        flows = await self._flows()
        f = M.MonthlyFacts(month=first.strftime("%Y-%m"))
        imp = await self._series(flows["import"], start, end)
        if imp is not None:
            f.grid_kwh, f.grid_cost = M.energy_cost(imp, await self._prices(start, end))
        solar = await self._series(flows["solar"], start, end)
        export = await self._series(flows["export"], start, end)
        if solar is not None and f.grid_kwh is not None:
            self_used = max(0.0, sum(solar.values()) - sum((export or {}).values()))
            total = f.grid_kwh + self_used
            f.solar_share = self_used / total * 100 if total > 0 else None
        last = getattr(self.orch, "last_month_savings", None) or {}
        if last.get("month") == f.month:
            f.battery_savings = last.get("eur")
        ly_first = date(first.year - 1, first.month, 1)
        ly_next = date(nxt.year - 1, nxt.month, 1)
        ly = await self._series(flows["import"], self._local(ly_first), self._local(ly_next))
        if ly:
            f.last_year_kwh = sum(ly.values())
        offers = self.offers()
        if offers and (offers.get("economie_possible_eur_an") or 0) > 0:
            f.offer_saving = offers["economie_possible_eur_an"]
            f.offer_type = offers["meilleure_offre"]
        return f

    async def async_monthly(self, *, force: bool = False) -> str | None:
        today = dt_util.now().date()
        first = date(today.year - (today.month == 1), (today.month - 2) % 12 + 1, 1)
        month = first.strftime("%Y-%m")
        if not force and self.report and self.report.get("month") == month and self.report.get("sent"):
            return None
        facts = await self.monthly_facts(first)
        fixed, fixed_short = M.monthly_text(facts, self.lang)
        anon = self.anonymizer([])
        payload = facts.payload()
        text, by_ai = await self.compose("monthly", payload, fixed, anon)
        short = fixed_short
        if "sms" in M.channels("monthly", self.cfg, bool(self.sms_target)):
            short, _ = await self.compose("monthly", payload, fixed_short, anon, short=True)
        self.report = {"month": month, "text": text, "short": short, "ai": by_ai, "data": payload, "sent": True}
        await self.deliver("monthly", await self._title("report_title"), text, short=short)
        self.orch._save()
        self.orch._notify_listeners()
        return text

    # ------------------------------------------------------------ appareil qui dérive (I3)
    async def _degree_days(self, start: datetime, end: datetime) -> float | None:
        temp = self.cfg.get(CONF_OUTDOOR_TEMP)
        if not temp:
            return None
        means = await src.async_hourly_means(self.hass, temp, start, end)
        days: dict[date, list[float]] = {}
        for ts, v in means.items():
            days.setdefault(ts.date(), []).append(v)
        if len(days) < 0.8 * (end - start).days:
            return None
        return M.degree_days([sum(v) / len(v) for v in days.values()])

    async def async_check_drift(self, *, force: bool = False) -> list[dict[str, Any]]:
        now = dt_util.now()
        month = now.strftime("%Y-%m")
        end = self._local(now.date())
        days = M.DRIFT_DAYS
        devices = [d for d in self.devices(await src.async_energy_prefs(self.hass)) if d.get("sensor")]
        anon = self.anonymizer(devices) if devices else None
        found: list[dict[str, Any]] = []
        for dev in devices:
            if not force and self.drift_sent.get(dev["key"]) == month:
                continue
            recent = await self._series([dev["sensor"]], end - timedelta(days=days), end)
            if not recent or len(recent) < 0.9 * days * 24:
                continue
            ly_start = end - timedelta(days=365 + days)
            ly = await self._series([dev["sensor"]], ly_start, ly_start + timedelta(days=days))
            prev = await self._series([dev["sensor"]], end - timedelta(days=days * 4), end - timedelta(days=days))
            ly_kwh = sum(ly.values()) if ly and len(ly) >= 0.9 * days * 24 else None
            prev_kwh = sum(prev.values()) / 3 if prev and len(prev) >= 0.9 * days * 3 * 24 else None
            factor = None
            if dev["category"] in M.WEATHER_CATEGORIES:
                dd_now = await self._degree_days(end - timedelta(days=days), end)
                ref_start = ly_start if ly_kwh is not None else end - timedelta(days=days * 4)
                ref_end = ref_start + timedelta(days=days if ly_kwh is not None else days * 3)
                dd_ref = await self._degree_days(ref_start, ref_end)
                if dd_now is not None and dd_ref:
                    factor = dd_now / (dd_ref if ly_kwh is not None else dd_ref / 3)
            d = M.drift(sum(recent.values()), ly_kwh, prev_kwh, weather_factor=factor)
            if not d:
                continue
            fixed = M.drift_text(dev["name"], dev["category"], d, self.lang)
            tag = anon.tag(dev["name"])
            text, by_ai = await self.compose("drift", M.drift_payload(tag, d), fixed, anon)
            await self.deliver("drift", await self._title("drift_title"), text)
            self.drift_sent[dev["key"]] = month
            found.append({"name": dev["name"], "category": dev["category"], "text": text, "ai": by_ai,
                          "pct": round(d["pct"] * 100), "month": month})
        if found:
            self.drift_found = found
            self.orch._save()
            self.orch._notify_listeners()
        return found


# ---------------------------------------------------------------- questions à l'assistant (I4)
PROMPT = (
    "Ces outils lisent l'énergie de la maison calculée par SEE : plan de la nuit de la batterie, "
    "coût de l'électricité par période ou par appareil, production solaire, conseil du jour, "
    "comparatif des offres. Ils ne commandent rien. Les appareils sont désignés par une catégorie "
    "générique. Réponds avec ces chiffres, sans en inventer."
)


class SeeApi(llm.API):
    """API en lecture seule, à ajouter à un agent de conversation."""

    def __init__(self, hass: HomeAssistant, messenger: Messenger) -> None:
        super().__init__(hass=hass, id=f"{DOMAIN}-{messenger.orch.entry.entry_id}", name=API_NAME)
        self.messenger = messenger

    async def async_get_api_instance(self, llm_context: llm.LLMContext) -> llm.APIInstance:
        m = self.messenger
        return llm.APIInstance(
            api=self,
            api_prompt=PROMPT,
            llm_context=llm_context,
            tools=[PlanTool(m), CostTool(m), ProductionTool(m), AdviceTool(m), OffersTool(m)],
        )


class _SeeTool(llm.Tool):
    def __init__(self, messenger: Messenger) -> None:
        self.messenger = messenger

    async def async_call(self, hass: HomeAssistant, tool_input: llm.ToolInput, llm_context: llm.LLMContext) -> dict:
        m = self.messenger
        out = await self.answer(dict(tool_input.tool_args or {}))
        if m.anonymizer().leaks(json.dumps(out, ensure_ascii=False)):
            _LOGGER.warning("Réponse de l'outil %s retenue : donnée personnelle", self.name)
            return {"erreur": "réponse retenue (donnée personnelle)"}
        return out

    async def answer(self, args: dict[str, Any]) -> dict[str, Any]:  # pragma: no cover - surchargé
        raise NotImplementedError


class PlanTool(_SeeTool):
    name = "plan_de_la_nuit"
    description = "Plan de la batterie pour la nuit : charge sur le réseau ou non, pourquoi, à quelle heure, jusqu'à quel niveau."
    parameters = vol.Schema({})

    async def answer(self, args: dict[str, Any]) -> dict[str, Any]:
        o = self.messenger.orch
        plan = o.plan
        if plan is None:
            return {"etat": "inconnu"}

        def hm(d: datetime | None) -> str | None:
            return dt_util.as_local(d).strftime("%H:%M") if d else None

        return {
            "etat": plan.state,
            "raison": plan.reason,
            "debut_charge": hm(plan.charge_start),
            "fin_heures_creuses": hm(plan.window_end),
            "niveau_vise_pourcent": plan.target_soc,
            "energie_a_charger_kwh": M.round_kwh(plan.grid_energy_kwh),
            "gain_prevu_eur": M.round_eur(plan.forecast_gain_eur),
            "nuit_sur_batterie": plan.night_on_battery,
            "batterie_pourcent": src.state_float(o.hass, o.battery_entities.get("electric_level")),
            "pilotage_automatique": o.auto_control,
        }


def _period_args(text: str | None) -> tuple[datetime, datetime, str, str] | dict[str, Any]:
    today = dt_util.now().date()
    p = M.parse_period(text, today)
    if p is None:
        return {"erreur": "période non comprise",
                "exemples": ["2026-07", "2026-07-14", "2026", "hier", "ce mois", "mois dernier", "été"]}
    return Messenger._local(p[0]), Messenger._local(p[1]), p[0].isoformat(), (p[1] - timedelta(days=1)).isoformat()


class CostTool(_SeeTool):
    name = "cout"
    description = (
        "Coût de l'électricité sur une période (AAAA, AAAA-MM, AAAA-MM-JJ, hier, ce mois, mois dernier, été…), "
        "pour toute la maison ou pour un appareil (nom ou catégorie : clim, ballon, voiture, réfrigérateur…)."
    )
    parameters = vol.Schema({vol.Required("periode"): str, vol.Optional("appareil"): str})

    async def answer(self, args: dict[str, Any]) -> dict[str, Any]:
        m = self.messenger
        p = _period_args(args.get("periode"))
        if isinstance(p, dict):
            return p
        start, end, first, last = p
        out: dict[str, Any] = {"du": first, "au": last}
        wanted = (args.get("appareil") or "").strip()
        if wanted:
            devices = [d for d in m.devices(await src.async_energy_prefs(m.hass)) if d.get("sensor")]
            match = M.match_device(wanted, devices)
            if not match:
                return {**out, "erreur": "appareil inconnu ou sans compteur d'énergie",
                        "categories_connues": sorted({M.category_label(d["category"], m.lang) for d in devices})}
            cats = sorted({M.category_label(d["category"], m.lang) for d in match})
            out["appareil"] = cats[0] if len(cats) == 1 else cats
            out["nombre_d_appareils"] = len(match)
            ids = [d["sensor"] for d in match]
        else:
            out["appareil"] = "maison (achats au réseau)" if m.lang == "fr" else "home (bought from the grid)"
            ids = (await m._flows())["import"]
        series = await m._series(ids, start, end)
        if series is None:
            return {**out, "erreur": "aucune mesure sur cette période"}
        kwh, cost = M.energy_cost(series, await m._prices(start, end))
        out["energie_kwh"] = M.round_kwh(kwh)
        out["cout_eur"] = M.round_eur(cost) if cost is not None else None
        if cost is None:
            out["note"] = "prix horaires incomplets sur cette période"
        return out


class ProductionTool(_SeeTool):
    name = "production"
    description = "Production solaire et énergie revendue sur une période (AAAA, AAAA-MM, AAAA-MM-JJ, hier, ce mois…)."
    parameters = vol.Schema({vol.Required("periode"): str})

    async def answer(self, args: dict[str, Any]) -> dict[str, Any]:
        m = self.messenger
        p = _period_args(args.get("periode"))
        if isinstance(p, dict):
            return p
        start, end, first, last = p
        flows = await m._flows()
        solar = await m._series(flows["solar"], start, end)
        export = await m._series(flows["export"], start, end)
        out: dict[str, Any] = {"du": first, "au": last}
        if solar is None:
            return {**out, "erreur": "aucune mesure de production sur cette période"}
        out["production_kwh"] = M.round_kwh(sum(solar.values()))
        if export is not None:
            out["revendu_kwh"] = M.round_kwh(sum(export.values()))
        return out


class AdviceTool(_SeeTool):
    name = "conseil_du_jour"
    description = "Conseil du jour : soleil prévu, créneau conseillé pour les appareils, prix du jour, nuit prévue."
    parameters = vol.Schema({})

    async def answer(self, args: dict[str, Any]) -> dict[str, Any]:
        m = self.messenger
        now = dt_util.now()
        facts = m.morning_facts(now)
        return {"conseil": M.morning_text(facts, m.lang), "donnees": facts.payload()}


class OffersTool(_SeeTool):
    name = "comparatif_offres"
    description = "Comparatif des offres d'électricité sur la consommation réelle (types d'offres, coût sur un an)."
    parameters = vol.Schema({})

    async def answer(self, args: dict[str, Any]) -> dict[str, Any]:
        return self.messenger.offers() or {"erreur": "comparatif indisponible (intégration Tarifs absente ou sans données)"}
