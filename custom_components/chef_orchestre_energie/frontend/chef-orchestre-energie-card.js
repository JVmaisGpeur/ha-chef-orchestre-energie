/*
 * Carte « Énergie » de SEE (E3) — livrée avec l'intégration chef_orchestre_energie.
 * Vue d'ensemble : tarif en cours, batteries, plan pour demain, puissance au tableau.
 * Elle ne modifie ni le tarif ni les réglages batterie : elle ouvre les cartes
 * Tarifs électricité et Zendure dans une pop-up.
 *
 *   type: custom:chef-orchestre-energie-card
 *   show_tariff: true      # blocs masqués par défaut, comme dans la carte Tarifs
 *   show_batteries: true
 *   show_router: true      # routeurs solaires F1ATB (v1.3.0)
 *   show_plan: true
 *   show_power: true
 *   gauge_warn: 80         # % de la puissance souscrite : jauge orange
 *   gauge_crit: 95         # jauge rouge
 */
const ENERGY_CARD_VERSION = "1.4.14";
const CHEF = "chef_orchestre_energie";
const TARIFF = "tarifs_electricite";
const ZENDURE = "zendure_local";
const ROUTER = "f1atb_routeur";
// Icône de chaque bloc → clé de son explication (info.sec_*)
const SECTION_INFO = {
  "mdi:cash-clock": "sec_tariff",
  "mdi:home-battery": "sec_bat",
  "mdi:water-boiler": "sec_router",
  "mdi:calendar-clock": "sec_plan",
  "mdi:flash": "sec_power",
};
const BLOCKS = ["show_tariff", "show_batteries", "show_router", "show_plan", "show_power"];

const ENERGY_I18N = {
  fr: {
    title: "Énergie",
    subtitle: "SEE",
    pilotOn: "Pilotage actif",
    pilotOff: "Pilotage coupé",
    noChef: "SEE introuvable : installez et configurez l'intégration SEE.",
    unavailable: "Indisponible",
    tariff: {
      title: "Tarif en cours",
      next: "Prochain changement",
      at: "à",
      other: "Autre période",
      open: "Ouvrir la carte Tarifs électricité",
      missing: "Tarifs électricité absente ou trop ancienne (1.1.0 minimum) : la rentabilité n'est pas calculée.",
      repairs: "Voir dans Réparations",
      tempo: { bleu: "Jour bleu", blanc: "Jour blanc", rouge: "Jour rouge" },
    },
    bat: {
      title: "Batteries",
      group: "Ensemble",
      charging: "Charge",
      discharging: "Décharge",
      resting: "Au repos",
      mode: "Mode",
      piloted: "Piloté par SEE",
      stock: (p, c) => `Stock : ${p} % solaire · énergie en stock à ${c} €/kWh`,
      estimated: "estimé",
      chargeCost: "Coût de recharge du mois",
      manual: "Réglé dans la carte Zendure",
      min: "min",
      max: "max",
      open: "Ouvrir la carte Zendure",
      missing: "Batteries Zendure introuvables ou intégration trop ancienne : pilotage impossible.",
    },
    plan: {
      title: "Plan pour demain",
      verdict: {
        charge: "Rentable",
        not_profitable: "Non rentable",
        suspended: "En pause",
        idle: "Pas de charge utile",
        nothing_to_cover: "Rien à couvrir",
        missing_data: "Données manquantes",
        no_solar: "Prévision solaire indisponible",
      },
      solar: "Solaire prévu",
      consumption: "Conso estimée",
      toCharge: "À charger en HC",
      gap: "Gain par kWh",
      fullRow: "Charge complète",
      full: { sun: "Aujourd'hui avec le soleil", tonight: "Cette nuit, à 100 %", now: "En cours", scheduled: "Programmée" },
      fullWhy: "Précaution : une charge à 100 % évite en général la calibration automatique des batteries.",
      fullFrom: (d) => `Départ ${d}`,
      fullEnd: (d) => `fin vers ${d}`,
      fullLate: "À cette puissance, elle ne finira pas avant la fin des heures creuses.",
      fullChange: "Reporter ou modifier",
      threshold: "seuil",
      slot: "Créneau de charge",
      minSoc: "SOC min appliqué",
      reserveSpan: (soc, a, b) => `réserve ${soc} % de ${a} à ${b}`,
      fullCharge: "SOC max à 100 % (soleil)",
      detail: "Voir le détail du plan",
    },
    power: {
      title: "Puissance au tableau",
      of: "sur",
      margin: "Marge avant disjonction",
      noKva: "Puissance souscrite inconnue : alerte de disjonction indisponible.",
      noSensor: "Aucun capteur de puissance au tableau : ajoutez-le dans les réglages (Puissance).",
      running: "En marche",
      stopped: "Arrêté",
      unknown: "État inconnu",
      noLoads: "Aucun gros consommateur déclaré.",
      grid: "Réseau",
      nominal: "max",
    },
    info: {
      sec_tariff: "Le prix de l'électricité en ce moment, lu dans l'intégration Tarifs électricité : période (heures pleines ou creuses), couleur Tempo du jour et de demain, et prochain changement de prix. SEE s'en sert pour savoir quand la recharge des batteries sur le réseau coûte le moins cher. Le bouton ouvre la carte Tarifs électricité.",
      sec_bat: "L'état de vos batteries Zendure : niveau de charge, puissance de charge ou de décharge, mode en cours et SOC min / max appliqués, batterie par batterie. Avec l'interrupteur, SEE pilote leur mode, la recharge de nuit et la réserve (qui ne joue que pendant les heures creuses d'une nuit non rentable) ; coupé, Zendure reprend la main avec vos propres réglages. La ligne « Charge complète » indique depuis quand chaque batterie n'a pas été chargée à 100 %. Le bouton ouvre la carte Zendure.",
      sec_router: "Le routeur solaire F1ATB envoie le surplus des panneaux dans le ballon d'eau chaude (ou un autre appareil). SEE arbitre entre le ballon et les batteries : en « Batteries d'abord », il bloque le routeur tant que les batteries peuvent prendre le surplus ; il l'arrête aussi si les batteries se mettent à chauffer le ballon. La ligne montre la température, la puissance routée et ce que fait SEE. Quand une plage ON (chauffe en heures creuses) arrive dans les 24 h, une note dit si SEE la laissera chauffer ou la bloquera (soleil du lendemain suffisant, ballon déjà chaud). Avec l'option « SEE peut déplacer la chauffe » (Configurer → Routeurs solaires), il déplace la chauffe dans les mêmes heures creuses si la plage tombe pendant la charge des batteries ou dépasserait la puissance souscrite. L'interrupteur laisse le routeur en autonome ; le bouton ouvre sa carte.",
      sec_plan: "Ce que SEE a décidé pour la prochaine nuit : recharger ou non les batteries sur le réseau en heures creuses, combien et à quelle heure, d'après les prix, la prévision solaire et votre consommation habituelle. Il ne charge que si c'est rentable et s'il manque de l'énergie pour couvrir les heures pleines de demain. Le bouton ouvre le détail heure par heure.",
      sec_power: "La puissance que la maison appelle en ce moment au tableau électrique, comparée à votre puissance souscrite, avec la marge restante avant que le disjoncteur ne saute. Les gros consommateurs déclarés sont listés avec leur état ; « Réseau » marque ceux que les batteries n'alimentent pas. Pendant la recharge de nuit, SEE limite la puissance de charge pour ne jamais faire disjoncter.",
      gain: "Économie nette sur chaque kWh acheté en heures creuses, stocké dans la batterie puis rendu à l'heure pleine la plus chère de demain, comparée à l'achat de ce kWh en heures pleines. Le prix payé la nuit et les pertes de la batterie sont déjà déduits. La batterie ne charge la nuit que si ce gain atteint le seuil de rentabilité, et seulement s'il manque de l'énergie pour couvrir les heures pleines.",
      minsoc: "SOC minimum en vigueur sur les batteries. En heures pleines, c'est toujours votre propre réglage : les batteries peuvent descendre jusque-là. Quand la recharge de la nuit n'est pas rentable, SEE pose la réserve (50 % par défaut) pendant ses heures creuses seulement, pour ne pas dépenser l'énergie des batteries quand le réseau est bon marché ; il la lève à la fin des heures creuses. Une batterie déjà sous la réserve garde son niveau, sans charger sur le réseau. Votre réglage revient aussi dès que le pilotage est coupé.",
      margin: "Puissance que la maison peut encore appeler avant d'atteindre la puissance souscrite de votre contrat. La jauge passe à l'orange puis au rouge quand on s'en approche (80 % et 95 % par défaut). La charge des batteries ralentit d'elle-même pour garder au moins 10 % de marge.",
      stock: "Ce qu'a coûté l'énergie qui est dans la batterie : le réseau au prix payé, le solaire au prix de revente. C'est une information : la décision de décharger regarde les prix à venir, pas ce qui est déjà payé.",
      chargecost: "L'énergie prise au réseau pour charger les batteries ce mois-ci, chaque minute à son prix.",
      full: "D'après le support Zendure, les batteries peuvent lancer une calibration automatique après environ 30 jours sans charge à 100 %. Une charge complète une à deux fois par mois suffit en général à l'éviter : SEE la programme un jour de soleil ou une nuit d'heures creuses bon marché. Aucune décharge complète n'est provoquée, elle userait la batterie. Touchez « Charge complète » pour la lancer tout de suite, la reporter à la date de votre choix ou changer sa puissance. Une calibration lancée par la batterie elle-même ne peut être ni lancée ni reportée par SEE.",
    },
    full: {
      days: (n, d) => `Charge complète le ${d} (${n < 1 ? "moins de 24 h" : `il y a ${n} j`})`,
      notSeen: (n) => (n < 1 ? "Charge complète : pas encore vue" : `Pas de charge complète vue depuis ${n} j`),
      unknown: "Charge complète : pas encore vue",
      calibrating: "Calibration en cours",
      title: "Charge complète",
      options: [
        ["auto", "Automatique", "SEE choisit un jour de soleil ou une nuit bon marché."],
        ["next_sun", "Au prochain jour de soleil", "100 % avec les panneaux, sans réseau."],
        ["tonight", "Cette nuit", "Charge à 100 % pendant les heures creuses."],
        ["now", "Maintenant", "Charge immédiate, même en heures pleines."],
        ["scheduled", "À la date choisie", "Pour la reporter ou choisir le jour, l'heure et la puissance. D'ici là, aucune charge complète automatique."],
        ["skip", "Ignorer pour ce cycle", "Plus de charge programmée ni d'alerte jusqu'à la prochaine charge complète."],
      ],
      formTitle: { now: "Charger à 100 % maintenant", tonight: "Charger à 100 % cette nuit", scheduled: "Charger à 100 % à la date choisie" },
      start: "Départ",
      power: "Puissance",
      powerMax: "pleine puissance",
      estimate: (kwh, cost) => `Environ ${kwh} à acheter${cost ? `, soit ${cost}` : ""}.`,
      ends: (d) => `Fin vers ${d}.`,
      lasts: (h) => `Durée : environ ${h}.`,
      noPrice: "Prix pas encore connus à cette date : le coût sera estimé à l'approche.",
      peak: (kwh) => `Dont ${kwh} en heures pleines, au prix fort.`,
      tooSlow: "À cette puissance, elle ne finira pas avant la fin des heures creuses : la charge s'arrêtera avant 100 %.",
      afterCal: (d) => `Cette date dépasse le ${d}, à partir duquel les batteries peuvent lancer seules leur calibration.`,
      past: "Choisissez une date et une heure à venir.",
      powerNote: "La puissance choisie sert aussi aux prochaines charges complètes automatiques, sauf si elle ne permet pas de finir en heures creuses.",
      estimated: "Estimation d'après les prix, la consommation prévue et la limite de soutirage.",
      confirm: "Confirmer",
      cancel: "Annuler",
    },
    router: {
      title: "Routeur solaire",
      open: "Ouvrir la carte du routeur",
      displayNote: "Réglé dans la carte du routeur",
      states: {
        locked: "Verrouillé : batteries d'abord",
        routing: "Routage solaire",
        shed: "Délesté : les batteries le chauffaient",
        on_blocked: "Plage ON bloquée",
        boost: "Chauffe en heures creuses",
        hot: "Ballon chaud",
        shifted: "Plage ON déplacée",
        shift_heat: "Chauffe déplacée en cours",
        hygiene: "Chauffe gardée pour l'hygiène",
        spare: "Soleil au-delà du plan des batteries",
        offline: "Hors ligne",
        display_only: "Affichage seulement",
        autonomous: "En autonome",
      },
      usage: { water_heater: "Chauffe-eau", pool: "Piscine", heating: "Chauffage", other: "Autre" },
      nextOn: {
        heat: (a, b, t) =>
          `Chauffe prévue en heures creuses de ${a} à ${b}${t ? ` si le ballon est sous ${t} °C` : ""}. SEE a prévu de laisser chauffer ; il adaptera la plage si le soleil du lendemain suffit ou si le ballon est chaud.`,
        sun: (a, b) => `Plage ON de ${a} à ${b} : SEE la bloquera, le soleil du lendemain devrait suffire à chauffer le ballon.`,
        hot: (a, b) => `Plage ON de ${a} à ${b} : pas de chauffe prévue, le ballon est déjà chaud.`,
        shifted: (a, b, c, d, t, why) =>
          `Chauffe déplacée par SEE de ${a} à ${b} (au lieu de ${c}–${d}) ${why}${t ? `, jusqu'à ${t} °C` : ""}. Il peut encore l'adapter jusqu'à son début.`,
        why: { power: "pour ne pas dépasser la puissance souscrite", battery: "pour laisser les batteries charger" },
      },
    },
    settings: "Réglages de SEE",
    close: "Fermer",
    notLoaded: "Cette carte n'est pas chargée : vérifiez que l'intégration correspondante est installée.",
    editor: {
      show_tariff: "Bloc Tarif en cours",
      show_batteries: "Bloc Batteries",
      show_router: "Bloc Routeur solaire",
      show_plan: "Bloc Plan pour demain",
      show_power: "Bloc Puissance au tableau",
      gauge_warn: "Jauge orange à partir de (%)",
      gauge_crit: "Jauge rouge à partir de (%)",
    },
  },
  en: {
    title: "Energy",
    subtitle: "SEE",
    pilotOn: "Control on",
    pilotOff: "Control off",
    noChef: "SEE not found: install and set up the SEE integration.",
    unavailable: "Unavailable",
    tariff: {
      title: "Current tariff",
      next: "Next change",
      at: "at",
      other: "Other period",
      open: "Open the Electricity Tariffs card",
      missing: "Electricity Tariffs missing or too old (1.1.0 minimum): profitability is not computed.",
      repairs: "See in Repairs",
      tempo: { bleu: "Blue day", blanc: "White day", rouge: "Red day" },
    },
    bat: {
      title: "Batteries",
      group: "Total",
      charging: "Charging",
      discharging: "Discharging",
      resting: "Idle",
      mode: "Mode",
      piloted: "Driven by SEE",
      stock: (p, c) => `Stock: ${p} % solar · stored energy at ${c} €/kWh`,
      estimated: "estimated",
      chargeCost: "Charge cost this month",
      manual: "Set in the Zendure card",
      min: "min",
      max: "max",
      open: "Open the Zendure card",
      missing: "Zendure batteries not found or integration too old: control is not possible.",
    },
    plan: {
      title: "Plan for tomorrow",
      verdict: {
        charge: "Profitable",
        not_profitable: "Not profitable",
        suspended: "Paused",
        idle: "No useful charge",
        nothing_to_cover: "Nothing to cover",
        missing_data: "Data missing",
        no_solar: "Solar forecast unavailable",
      },
      solar: "Expected solar",
      consumption: "Estimated use",
      toCharge: "To charge off-peak",
      gap: "Gain per kWh",
      fullRow: "Full charge",
      full: { sun: "Today with the sun", tonight: "Tonight, to 100 %", now: "In progress", scheduled: "Scheduled" },
      fullWhy: "Precaution: a 100 % charge usually avoids the batteries' automatic calibration.",
      fullFrom: (d) => `Starts ${d}`,
      fullEnd: (d) => `ends around ${d}`,
      fullLate: "At this power, it will not finish before the end of the off-peak hours.",
      fullChange: "Postpone or change",
      threshold: "threshold",
      slot: "Charging slot",
      minSoc: "Applied min SOC",
      reserveSpan: (soc, a, b) => `reserve ${soc} % from ${a} to ${b}`,
      fullCharge: "Max SOC at 100 % (sun)",
      detail: "See the plan in detail",
    },
    power: {
      title: "Panel power",
      of: "of",
      margin: "Margin before tripping",
      noKva: "Subscribed power unknown: tripping alert unavailable.",
      noSensor: "No panel power sensor: add it in the settings (Power).",
      running: "Running",
      stopped: "Stopped",
      unknown: "Unknown state",
      noLoads: "No large load declared.",
      grid: "Grid",
      nominal: "max",
    },
    info: {
      sec_tariff: "The current electricity price, read from the Tarifs électricité integration: period (peak or off-peak), today's and tomorrow's Tempo colour, and the next price change. SEE uses it to know when charging the batteries from the grid costs least. The button opens the Tarifs électricité card.",
      sec_bat: "The state of your Zendure batteries: charge level, charge or discharge power, current mode and applied min / max SOC, battery by battery. With the switch on, SEE drives their mode, night charging and reserve (which only applies during the off-peak hours of a non-profitable night); turned off, Zendure takes over again with your own settings. The \"Full charge\" line shows how long since each battery last reached 100 %. The button opens the Zendure card.",
      sec_router: "The F1ATB solar router sends the panels' surplus into the water heater (or another appliance). SEE arbitrates between the tank and the batteries: in \"Batteries first\" it blocks the router while the batteries can take the surplus; it also stops it if the batteries start heating the tank. The line shows the temperature, the routed power and what SEE is doing. When an ON slot (off-peak heating) comes up within 24 h, a note says whether SEE will let it heat or block it (enough sun tomorrow, tank already hot). With the option \"SEE may move the off-peak heating\" (Configure → Solar routers), it moves the heating within the same off-peak hours when the slot falls during the battery charge or would exceed the subscribed power. The switch leaves the router autonomous; the button opens its card.",
      sec_plan: "What SEE decided for the coming night: whether to charge the batteries from the grid during off-peak hours, how much and when, based on prices, the solar forecast and your usual consumption. It only charges when profitable and when energy is missing to cover tomorrow's peak hours. The button opens the hour-by-hour detail.",
      sec_power: "The power the home is drawing right now at the electrical panel, compared with your subscribed power, with the remaining margin before the breaker trips. Declared large loads are listed with their state; \"Grid\" marks those the batteries do not power. During night charging, SEE limits the charging power so the breaker never trips.",
      gain: "Net saving on each kWh bought off-peak, stored in the battery and given back at tomorrow's most expensive peak hour, compared with buying that kWh at peak price. The night price and battery losses are already deducted. The battery only charges at night if this gain reaches the profitability threshold, and only if energy is missing to cover the peak hours.",
      minsoc: "Minimum SOC currently in force on the batteries. At peak hours it is always your own setting: the batteries can go down to it. When the night charge is not profitable, SEE sets the reserve (50 % by default) during its off-peak hours only, so battery energy is not spent while the grid is cheap; it lifts it when the off-peak hours end. A battery already below the reserve keeps its level, without charging from the grid. Your setting also comes back as soon as control is turned off.",
      margin: "Power the home can still draw before reaching the subscribed power of your contract. The gauge turns orange then red as it gets close (80 % and 95 % by default). Battery charging slows down by itself to keep at least a 10 % margin.",
      stock: "What the energy in the battery cost: grid energy at the price paid, solar at the resale price. It is information only: the decision to discharge looks at future prices, not at what is already paid.",
      chargecost: "The energy taken from the grid to charge the batteries this month, each minute at its own price.",
      full: "According to Zendure support, the batteries may start an automatic calibration after about 30 days without a 100 % charge. A full charge once or twice a month usually avoids it: SEE schedules it on a sunny day or a cheap off-peak night. No full discharge is forced, as it would wear the battery. Tap “Full charge” to start it now, postpone it to the date of your choice or change its power. A calibration started by the battery itself can be neither started nor postponed by SEE.",
    },
    full: {
      days: (n, d) => `Full charge on ${d} (${n < 1 ? "less than 24 h ago" : `${n} d ago`})`,
      notSeen: (n) => (n < 1 ? "Full charge: not seen yet" : `No full charge seen for ${n} d`),
      unknown: "Full charge: not seen yet",
      calibrating: "Calibrating",
      title: "Full charge",
      options: [
        ["auto", "Automatic", "SEE picks a sunny day or a cheap night."],
        ["next_sun", "Next sunny day", "100 % with the panels, no grid."],
        ["tonight", "Tonight", "Charge to 100 % during off-peak hours."],
        ["now", "Now", "Immediate charge, even at peak hours."],
        ["scheduled", "On the chosen date", "To postpone it or choose the day, time and power. Until then, no automatic full charge."],
        ["skip", "Skip this cycle", "No scheduled charge or alert until the next full charge."],
      ],
      formTitle: { now: "Charge to 100 % now", tonight: "Charge to 100 % tonight", scheduled: "Charge to 100 % on the chosen date" },
      start: "Start",
      power: "Power",
      powerMax: "full power",
      estimate: (kwh, cost) => `About ${kwh} to buy${cost ? `, ${cost}` : ""}.`,
      ends: (d) => `Ends around ${d}.`,
      lasts: (h) => `Duration: about ${h}.`,
      noPrice: "Prices not known yet for this date: the cost will be estimated closer to it.",
      peak: (kwh) => `Including ${kwh} at peak hours, at the high price.`,
      tooSlow: "At this power, it will not finish before the end of the off-peak hours: the charge will stop below 100 %.",
      afterCal: (d) => `This date is after ${d}, from which the batteries may start their own calibration.`,
      past: "Choose a future date and time.",
      powerNote: "The chosen power is also used for the next automatic full charges, unless it cannot finish within the off-peak hours.",
      estimated: "Estimate based on prices, expected consumption and the import limit.",
      confirm: "Confirm",
      cancel: "Cancel",
    },
    router: {
      title: "Solar router",
      open: "Open the router card",
      displayNote: "Set in the router card",
      states: {
        locked: "Locked: batteries first",
        routing: "Solar routing",
        shed: "Shed: batteries were heating it",
        on_blocked: "ON slot blocked",
        boost: "Heating off-peak",
        hot: "Tank hot",
        shifted: "ON slot moved",
        shift_heat: "Moved heating running",
        hygiene: "Heating kept for hygiene",
        spare: "Sun beyond the batteries' plan",
        offline: "Offline",
        display_only: "Display only",
        autonomous: "Autonomous",
      },
      usage: { water_heater: "Water heater", pool: "Pool", heating: "Heating", other: "Other" },
      nextOn: {
        heat: (a, b, t) =>
          `Off-peak heating planned from ${a} to ${b}${t ? ` if the tank is below ${t} °C` : ""}. SEE plans to let it heat and will adapt the slot if tomorrow's sun is enough or the tank is hot.`,
        sun: (a, b) => `ON slot from ${a} to ${b} — SEE will block it, tomorrow's sun should be enough to heat the tank.`,
        hot: (a, b) => `ON slot from ${a} to ${b} — no heating planned, the tank is already hot.`,
        shifted: (a, b, c, d, t, why) =>
          `Heating moved by SEE to ${a}–${b} (instead of ${c}–${d}) ${why}${t ? `, up to ${t} °C` : ""}. It may still adapt it until it starts.`,
        why: { power: "to stay within the subscribed power", battery: "to let the batteries charge" },
      },
    },
    settings: "SEE settings",
    close: "Close",
    notLoaded: "This card is not loaded: check that the matching integration is installed.",
    editor: {
      show_tariff: "Current tariff block",
      show_batteries: "Batteries block",
      show_router: "Solar router block",
      show_plan: "Plan for tomorrow block",
      show_power: "Panel power block",
      gauge_warn: "Gauge orange from (%)",
      gauge_crit: "Gauge red from (%)",
    },
  },
};

const eEsc = (s) =>
  String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const eNum = (v) => {
  const n = parseFloat(v);
  return Number.isFinite(n) ? n : null;
};
const BAD = new Set(["unavailable", "unknown", "none", ""]);

/* Date au format attendu par un champ datetime-local (heure du navigateur) */
const eLocalInput = (d) => {
  if (!d || isNaN(d)) return "";
  const p = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}`;
};
/* Date proposée : le début des heures creuses le moins cher, à plus de 12 h d'ici (après la nuit qui vient) */
const eNextCheap = (steps) => {
  const from = Date.now() + 12 * 3600000;
  let best = null;
  (steps || []).forEach((s, i) => {
    const t = new Date(s.start);
    if (t < from || !s.off_peak || eNum(s.price) === null || steps[i - 1]?.off_peak) return;
    if (!best || s.price < best.price - 1e-6) best = { t, price: s.price };
  });
  if (best) return best.t;
  const d = new Date(Date.now() + 24 * 3600000);
  d.setMinutes(0, 0, 0);
  return d;
};
/* Même calcul que planner.full_charge_outlook : fin, coût et part en heures pleines */
const eFullEstimate = (steps, at, kwh, watts, limit) => {
  const len = steps.length > 1 ? new Date(steps[1].start) - new Date(steps[0].start) : 900000;
  let left = kwh;
  let cost = 0;
  let peak = 0;
  let known = true;
  let end = at.getTime();
  for (const s of steps) {
    const st = new Date(s.start).getTime();
    if (left <= 1e-6) break;
    if (st + len <= at.getTime()) continue;
    const begin = Math.max(st, at.getTime());
    const house = (eNum(s.consumption) || 0) / (len / 3600000) * 1000;
    const w = Math.max(0, Math.min(watts, limit === null ? watts : limit - house));
    const taken = Math.min(left, (w / 1000) * ((st + len - begin) / 3600000));
    if (taken > 0) {
      end = begin + (taken / (w / 1000)) * 3600000;
      if (eNum(s.price) === null) known = false;
      else cost += taken * s.price;
      if (!s.off_peak) peak += taken;
    }
    left -= taken;
  }
  if (left > 1e-6) {
    known = false;
    const horizon = steps.length ? new Date(steps[steps.length - 1].start).getTime() + len : 0;
    end = Math.max(end, horizon, at.getTime()) + (left / (watts / 1000)) * 3600000;
  }
  return { end: new Date(end), cost: known ? cost : null, peak };
};

class ChefOrchestreEnergieCard extends HTMLElement {
  static getConfigElement() {
    return document.createElement("chef-orchestre-energie-card-editor");
  }
  static getStubConfig() {
    return { show_tariff: true, show_batteries: true, show_router: true, show_plan: true, show_power: true };
  }
  setConfig(config) {
    this._config = { ...(config || {}) };
    this._sig = null;
    if (this._hass) this._render();
  }
  set hass(hass) {
    this._hass = hass;
    if (this._popCard) this._popCard.hass = hass;
    const sig = this._signature();
    if (sig !== this._sig) this._render();
  }
  getCardSize() {
    return 2 + BLOCKS.filter((b) => this._config?.[b]).length * 3;
  }
  getGridOptions() {
    return { columns: 12, min_columns: 6, rows: "auto" };
  }

  /* ---------------------------------------------------------------- langue et formats */
  get _lang() {
    return (this._hass?.locale?.language || this._hass?.language || "en").slice(0, 2);
  }
  get _t() {
    return ENERGY_I18N[this._lang] || ENERGY_I18N.en;
  }
  get _locale() {
    return this._hass?.locale?.language || this._lang;
  }
  _n(v, digits = 1) {
    const n = eNum(v);
    if (n === null) return null;
    return new Intl.NumberFormat(this._locale, { minimumFractionDigits: digits, maximumFractionDigits: digits }).format(n);
  }
  _price(v) {
    const s = this._n(v, 4);
    return s === null ? this._t.unavailable : `${s} €/kWh`;
  }
  _kwh(v) {
    const s = this._n(v, 1);
    return s === null ? "—" : `${s} kWh`;
  }
  _w(v) {
    const n = eNum(v);
    if (n === null) return this._t.unavailable;
    if (Math.abs(n) >= 1000) return `${this._n(n / 1000, 2)} kW`;
    return `${this._n(n, 0)} W`;
  }
  _time(v) {
    if (!v || BAD.has(String(v))) return null;
    const d = new Date(v);
    if (isNaN(d)) return null;
    return d.toLocaleTimeString(this._locale, { hour: "2-digit", minute: "2-digit" });
  }

  /* « lun. 14 déc. 22:30 », ou l'heure seule pour aujourd'hui */
  _day(v) {
    const d = v instanceof Date ? v : new Date(v);
    if (isNaN(d)) return "—";
    const hour = d.toLocaleTimeString(this._locale, { hour: "2-digit", minute: "2-digit" });
    if (d.toDateString() === new Date().toDateString()) return hour;
    return `${d.toLocaleDateString(this._locale, { weekday: "short", day: "numeric", month: "short" })} ${hour}`;
  }

  /* ---------------------------------------------------------------- entités */
  _entities() {
    const out = { chef: {}, tariff: {}, zendure: {} };
    const all = Object.values(this._hass.entities || {});
    for (const e of all) {
      if (e.platform === CHEF && e.translation_key && !(e.translation_key in out.chef)) out.chef[e.translation_key] = e.entity_id;
    }
    return { all, ...out };
  }
  _state(id) {
    return id ? this._hass.states[id] : undefined;
  }
  /* toutes les entités de SEE d'une clé (une par batterie ou par routeur) */
  _chefByKey(all, key) {
    return all.filter((e) => e.platform === CHEF && e.translation_key === key).map((e) => e.entity_id);
  }
  _chefForDevice(all, key, deviceId) {
    return this._chefByKey(all, key).find((id) => this._state(id)?.attributes?.device_id === deviceId);
  }
  _ok(st) {
    return st && !BAD.has(String(st.state));
  }
  _byDevice(all, deviceId, platform) {
    const map = {};
    for (const e of all) {
      if (e.device_id === deviceId && e.platform === platform && e.translation_key && !(e.translation_key in map)) {
        map[e.translation_key] = e.entity_id;
      }
    }
    return map;
  }
  _deviceName(id) {
    const d = this._hass.devices?.[id];
    return d?.name_by_user || d?.name || id;
  }
  _signature() {
    if (!this._hass) return null;
    const ids = this._watched || [];
    return [this._lang, ...ids.map((id) => this._hass.states[id]?.last_updated + "|" + this._hass.states[id]?.state)].join(";");
  }

  /* ---------------------------------------------------------------- rendu */
  _render() {
    if (!this._hass || !this._config) return;
    if (!this.shadowRoot) {
      this.attachShadow({ mode: "open" });
      this.shadowRoot.innerHTML = `<style>${ENERGY_STYLE}</style><ha-card><div id="main"></div></ha-card><div id="pop"></div>`;
      this.shadowRoot.addEventListener("click", (ev) => this._onClick(ev));
    }
    const t = this._t;
    const ents = this._entities();
    const watched = [];
    const main = this.shadowRoot.getElementById("main");
    if (!ents.chef.night_plan) {
      main.innerHTML = `<div class="msg warn"><ha-icon icon="mdi:alert-outline"></ha-icon><span>${eEsc(t.noChef)}</span></div>`;
      this._watched = [];
      this._sig = this._signature();
      return;
    }
    const sw = this._state(ents.chef.auto_control);
    const plan = this._state(ents.chef.night_plan);
    watched.push(ents.chef.auto_control, ents.chef.night_plan);
    const pa = plan?.attributes || {};
    const on = sw?.state === "on";
    const batteryOk = pa.battery_ok !== false;
    const ctx = { ents, sw, plan, pa, on, batteryOk, watched };
    const c = this._config;
    main.innerHTML = [
      this._header(ctx),
      c.show_tariff ? this._tariff(ctx) : "",
      c.show_batteries ? this._batteries(ctx) : "",
      c.show_router ? this._router(ctx) : "",
      c.show_plan ? this._plan(ctx) : "",
      c.show_power ? this._power(ctx) : "",
      this._footer(),
    ].join("");
    this._watched = watched.filter(Boolean);
    this._sig = this._signature();
  }

  _header({ sw, on, batteryOk }) {
    const t = this._t;
    const disabled = !sw || !batteryOk;
    return `<div class="head">
      <div class="titles"><div class="title">${eEsc(this._config.name || t.title)}</div><div class="sub">${eEsc(t.subtitle)}</div></div>
      <button class="pilot ${on ? "on" : "off"}" data-act="toggle" ${disabled ? "disabled" : ""} role="switch" aria-checked="${on}">
        <span class="knob"></span><span>${eEsc(on ? t.pilotOn : t.pilotOff)}</span>
      </button>
    </div>`;
  }

  _section(icon, title, body, action, toggle) {
    // Bouton « i » du titre : à quoi sert le bloc et ce qu'il fait
    const key = SECTION_INFO[icon];
    const text = key && this._t.info[key];
    return `<section><div class="sh"><ha-icon icon="${icon}"></ha-icon><span>${eEsc(title)}</span>${text ? this._info(key) : ""}<span class="grow"></span>${toggle || ""}</div>${text ? this._bubble(key, text) : ""}${body}${action || ""}</section>`;
  }
  _info(key) {
    return `<button class="ibtn ${this._openInfo === key ? "open" : ""}" data-act="info" data-key="${eEsc(key)}" aria-label="Information" aria-expanded="${this._openInfo === key}">i</button>`;
  }
  _bubble(key, text, cls = "") {
    return this._openInfo === key ? `<div class="bubble ${cls}">${eEsc(text)}</div>` : "";
  }
  _mini(act, on, disabled, key = "", label = "") {
    return `<button class="mini ${on ? "on" : ""}" data-act="${act}" data-key="${eEsc(key)}" role="switch" aria-checked="${on}" aria-label="${eEsc(label)}" ${disabled ? "disabled" : ""}><span class="knob"></span></button>`;
  }
  _action(act, icon, label) {
    return `<button class="act" data-act="${act}"><ha-icon icon="${icon}"></ha-icon><span>${eEsc(label)}</span><ha-icon class="chev" icon="mdi:chevron-right"></ha-icon></button>`;
  }
  _warn(text, act, label) {
    const link = act ? `<button class="link" data-act="${act}">${eEsc(label)}</button>` : "";
    return `<div class="msg warn"><ha-icon icon="mdi:alert-outline"></ha-icon><span>${eEsc(text)} ${link}</span></div>`;
  }

  /* ---- Tarif en cours (ha-tarifs-electricite, entité prix_actuel) */
  _tariff({ pa, watched }) {
    const t = this._t.tariff;
    const st = this._state(pa.tariff_entity);
    watched.push(pa.tariff_entity);
    if (pa.tariff_ok === false || !st) {
      return this._section("mdi:cash-clock", t.title, this._warn(t.missing, "repairs", t.repairs));
    }
    const a = st.attributes || {};
    const period = a.periode_libelle || (a.periode ? String(a.periode).toUpperCase() : this._t.unavailable);
    const tempo = a.couleur_tempo ? t.tempo[String(a.couleur_tempo).toLowerCase()] || a.couleur_tempo : null;
    const cls = a.heures_creuses ? "hc" : "hp";
    const next = this._time(a.prochain_changement);
    const nextTxt = next ? `${a.prochaine_periode_libelle || ""} ${t.at} ${next}`.trim() : "—";
    const body = `<div class="tariff">
        <span class="chip ${cls}${a.couleur_tempo ? " tempo-" + eEsc(String(a.couleur_tempo).toLowerCase()) : ""}">${eEsc(period)}</span>
        ${tempo ? `<span class="chip ghost">${eEsc(tempo)}</span>` : ""}
        <span class="big">${eEsc(this._ok(st) ? this._price(st.state) : this._t.unavailable)}</span>
      </div>
      <div class="rows">
        <div class="row"><span>${eEsc(t.next)}</span><b>${eEsc(nextTxt)}</b></div>
        <div class="row"><span>${eEsc(t.other)}</span><b>${eEsc(a.prochain_prix != null ? this._price(a.prochain_prix) : "—")}</b></div>
      </div>`;
    return this._section("mdi:cash-clock", t.title, body, this._action("tariff", "mdi:open-in-new", t.open));
  }

  /* ---- Batteries (ha-zendure-solarflow-local) */
  _devices({ sw, ents }) {
    const a = sw?.attributes || {};
    // Batteries seules : controlled_device_ids contient aussi les routeurs pilotés (v1.3.0)
    const isBattery = (id) => ents.all.some((e) => e.device_id === id && e.platform === ZENDURE);
    let ids = Array.isArray(a.battery_device_ids)
      ? [...a.battery_device_ids]
      : (Array.isArray(a.controlled_device_ids) ? a.controlled_device_ids : []).filter(isBattery);
    if (!ids.length) {
      // Ancien Chef d'orchestre ou interrupteur absent : toutes les batteries Zendure
      ids = [...new Set(ents.all.filter((e) => e.platform === ZENDURE && e.translation_key === "operating_mode").map((e) => e.device_id))];
    }
    return { main: a.controlled_device_id || ids[0], ids };
  }
  _ring(soc) {
    const r = 30;
    const c = 2 * Math.PI * r;
    const v = soc === null ? 0 : Math.max(0, Math.min(100, soc));
    const color = v < 20 ? "var(--error-color, #db4437)" : v < 50 ? "var(--warning-color, #ffa000)" : "var(--success-color, #43a047)";
    return `<svg class="ring" viewBox="0 0 72 72" aria-hidden="true">
      <circle cx="36" cy="36" r="${r}" class="track"/>
      <circle cx="36" cy="36" r="${r}" stroke="${color}" stroke-dasharray="${(c * v) / 100} ${c}" transform="rotate(-90 36 36)" class="val"/>
      <text x="36" y="41" text-anchor="middle">${soc === null ? "—" : Math.round(v) + " %"}</text></svg>`;
  }
  _flow(p) {
    const t = this._t.bat;
    const n = eNum(p);
    if (n === null) return this._t.unavailable;
    if (Math.abs(n) < 5) return t.resting;
    return `${n > 0 ? t.charging : t.discharging} ${this._w(Math.abs(n))}`;
  }
  /* Dernière charge complète d'une batterie : date, et accès au choix (une ou plusieurs batteries, v1.4.13) */
  _fullLine(ents, id, watched) {
    const fullId = this._chefForDevice(ents.all, "full_charge_days", id);
    watched.push(fullId);
    const full = this._state(fullId);
    if (!full) return "";
    const ft = this._t.full;
    const a = full.attributes;
    const days = this._ok(full) ? Math.floor(eNum(full.state)) : null;
    const thr = eNum(a.threshold_days) ?? 20;
    const last = a.last_full_charge ? new Date(a.last_full_charge) : null;
    const date = last && !isNaN(last) ? last.toLocaleDateString(this._locale, { day: "2-digit", month: "2-digit" }) : null;
    // « estimated » : jour de l'installation, pas une charge réellement vue
    const label = a.calibrating ? ft.calibrating : days === null ? ft.unknown : a.estimated || !date ? ft.notSeen(days) : ft.days(days, date);
    const late = a.calibrating || (days !== null && days >= thr);
    return `<div class="ufull"><button class="fulllink ${late ? "late" : ""}" data-act="fullmenu">${eEsc(label)}<ha-icon icon="mdi:chevron-down"></ha-icon></button>${this._info("full_" + id)}</div>${this._bubble("full_" + id, this._t.info.full, "span2")}`;
  }
  _batteries(ctx) {
    const t = this._t.bat;
    const { on, batteryOk, watched, ents, pa } = ctx;
    const batSw = this._state(ents.chef.battery_control);
    watched.push(ents.chef.battery_control);
    const batOn = batSw ? batSw.state === "on" : true;
    const piloted = on && batOn;
    const toggle = batSw ? this._mini("bat_toggle", piloted, !on, "", t.title) : "";
    if (!batteryOk) return this._section("mdi:home-battery", t.title, this._warn(t.missing));
    const { main, ids } = this._devices(ctx);
    if (!main) return this._section("mdi:home-battery", t.title, this._warn(t.missing));
    const m = this._byDevice(ents.all, main, ZENDURE);
    const soc = this._state(m.electric_level);
    const pw = this._state(m.battery_power);
    const mode = this._state(m.operating_mode);
    watched.push(m.electric_level, m.battery_power, m.operating_mode);
    const modeTxt = !this._ok(mode)
      ? this._t.unavailable
      : this._hass.formatEntityState
        ? this._hass.formatEntityState(mode)
        : mode.state;
    const units = ids.filter((id) => id !== main);
    const rows = (units.length ? units : []).map((id) => {
      const u = this._byDevice(ents.all, id, ZENDURE);
      watched.push(u.electric_level, u.battery_power, u.min_soc, u.soc_set);
      const s = this._state(u.electric_level);
      const p = this._state(u.battery_power);
      const lo = this._state(u.min_soc);
      const hi = this._state(u.soc_set);
      const pct = (st) => (this._ok(st) ? `${this._n(st.state, 0)} %` : "—");
      return `<div class="unit">
        <span class="uname">${eEsc(this._deviceName(id))}</span>
        <span class="usoc">${this._ok(s) ? this._n(s.state, 0) + " %" : eEsc(this._t.unavailable)}</span>
        <span class="upow">${eEsc(this._ok(p) ? this._flow(p.state) : this._t.unavailable)}</span>
        <span class="ulim">${eEsc(t.min)} ${pct(lo)} · ${eEsc(t.max)} ${pct(hi)}</span>
        ${this._fullLine(ents, id, watched)}
      </div>`;
    });
    const body = `<div class="bat">
        ${this._ring(this._ok(soc) ? eNum(soc.state) : null)}
        <div class="rows">
          <div class="row"><span>${eEsc(units.length ? t.group : this._deviceName(main))}</span><b>${eEsc(this._ok(pw) ? this._flow(pw.state) : this._t.unavailable)}</b></div>
          <div class="row"><span>${eEsc(t.mode)}</span><b>${eEsc(modeTxt)}</b></div>
          <div class="note ${piloted ? "piloted" : ""}"><ha-icon icon="${piloted ? "mdi:robot-outline" : "mdi:hand-back-right-outline"}"></ha-icon>${eEsc(piloted ? t.piloted : t.manual)}</div>
        </div>
      </div>
      ${this._costLines(ents, watched)}
      ${rows.length ? `<div class="units">${rows.join("")}</div>` : this._fullLine(ents, main, watched)}`;
    return this._section("mdi:home-battery", t.title, body, this._action("zendure", "mdi:open-in-new", t.open), toggle);
  }

  /* ---- Coût de l'énergie en stock et coût de recharge du mois (v1.4.0, C1/C2) */
  _costLines(ents, watched) {
    const t = this._t.bat;
    const stock = this._state(ents.chef.stock_energy_cost);
    const cost = this._state(ents.chef.charge_cost_month);
    watched.push(ents.chef.stock_energy_cost, ents.chef.charge_cost_month);
    const out = [];
    if (this._ok(stock) && stock.attributes.solar_share != null) {
      const txt = t.stock(this._n(stock.attributes.solar_share, 0), this._n(stock.state, 2)) + (stock.attributes.estimated ? ` (${t.estimated})` : "");
      out.push(`<div class="row"><span>${eEsc(txt)}${this._info("stock")}</span></div>${this._bubble("stock", this._t.info.stock)}`);
    }
    if (this._ok(cost)) {
      const money = new Intl.NumberFormat(this._hass.locale?.language || "fr", { style: "currency", currency: "EUR" }).format(eNum(cost.state));
      out.push(`<div class="row"><span>${eEsc(t.chargeCost)}${this._info("chargecost")}</span><b>${eEsc(money)}</b></div>${this._bubble("chargecost", this._t.info.chargecost)}`);
    }
    return out.length ? `<div class="rows costs">${out.join("")}</div>` : "";
  }

  /* ---- Routeurs solaires F1ATB (N5, N6) */
  _router({ pa, on, ents, watched }) {
    const r = this._t.router;
    const list = Array.isArray(pa.routers) ? pa.routers : [];
    if (!list.length) return "";
    const lines = list.map((x) => {
      const swId = this._chefForDevice(ents.all, "router_control", x.device_id);
      watched.push(swId);
      const sw = this._state(swId);
      const switchOn = sw ? sw.state === "on" : x.switch_on;
      const display = x.state === "display_only";
      const tone = { routing: "good", hot: "good", locked: "blue", boost: "warn", shed: "warn", on_blocked: "blue", shifted: "blue", shift_heat: "warn", hygiene: "warn", spare: "good" }[x.state] || "muted";
      const state = r.states[x.state] || x.state;
      const disabled = !on || !x.online || display || !swId;
      return `<div class="rline ${x.online ? "" : "offline"}">
        <div class="rhead"><span class="rname">${eEsc(x.name)}</span><span class="muted small">${eEsc(r.usage[x.usage] || x.usage || "")}</span><span class="grow"></span>${this._mini("router_toggle", on && switchOn && !display, disabled, swId || "", x.name)}</div>
        <div class="rbody">
          ${x.temperature != null ? `<span class="rtemp">${this._n(x.temperature, 0)} °C</span>` : ""}
          <span class="rpow">${x.online && x.routed_power != null ? eEsc(this._w(x.routed_power)) : "—"}</span>
          <span class="chip small ${tone}">${eEsc(state)}</span>
        </div>
        ${display ? `<div class="note">${eEsc(r.displayNote)}</div>` : ""}
        ${this._routerNextOn(x)}
        <button class="act" data-act="routercard" data-key="${eEsc(x.device_id)}" data-name="${eEsc(x.name || "")}"><ha-icon icon="mdi:open-in-new"></ha-icon><span>${eEsc(r.open)}</span><ha-icon class="chev" icon="mdi:chevron-right"></ha-icon></button>
      </div>`;
    });
    return this._section("mdi:water-boiler", r.title, `<div class="routers">${lines.join("")}</div>`);
  }

  /* Prochaine plage ON d'ici 24 h et ce que SEE en fera (v1.3.4) */
  _routerNextOn(x) {
    const n = x.next_on;
    const txt = this._t.router.nextOn;
    const kind = n && n.shifted ? "shifted" : n && n.outlook;
    const say = kind && kind !== "why" && txt[kind];
    if (!say || !x.piloted || !x.online) return "";
    const a = this._time(n.start);
    const b = this._time(n.end);
    const t = n.t_below != null ? this._n(n.t_below, 0) : "";
    const text =
      kind === "shifted"
        ? say(a, b, this._time(n.slot_start), this._time(n.slot_end), t, txt.why[n.why] || "")
        : say(a, b, t);
    const icon = { heat: "mdi:water-boiler-alert", sun: "mdi:weather-sunny", hot: "mdi:thermometer-check", shifted: "mdi:calendar-arrow-right" }[kind];
    const tone = kind === "shifted" ? "heat" : kind;
    return `<div class="note ronext ${eEsc(tone)}"><ha-icon icon="${icon}"></ha-icon><span>${eEsc(text)}</span></div>`;
  }

  /* ---- Plan pour demain (Chef d'orchestre) */
  _plan({ plan, pa, on, ents, watched }) {
    const t = this._t.plan;
    const keys = ["energy_to_charge", "forecast_solar", "forecast_consumption", "charge_start"];
    keys.forEach((k) => watched.push(ents.chef[k]));
    const val = (k) => this._state(ents.chef[k]);
    const tomorrow = Array.isArray(pa.days) && pa.days[1] && !pa.days[1].empty ? pa.days[1] : null;
    let verdict = plan?.state;
    if (!on) verdict = "suspended";
    else if (verdict === "missing_data" && (pa.missing || []).includes("solar_forecast")) verdict = "no_solar";
    const label = t.verdict[verdict] || plan?.state || this._t.unavailable;
    const tone = { charge: "good", not_profitable: "bad", suspended: "muted", missing_data: "bad", no_solar: "bad" }[verdict] || "info";
    const paused = !on;
    const start = this._time(val("charge_start")?.state);
    const end = this._time(pa.charge_end);
    const slot = paused || plan?.state !== "charge" || !start ? "—" : end ? `${start} – ${end}` : start;
    const gap = eNum(pa.price_gap);
    const thr = eNum(pa.gain_threshold);
    const gapTxt = gap === null || pa.tariff_ok === false ? "—" : `${this._n(gap, 3)} €/kWh${thr !== null ? ` (${t.threshold} ${this._n(thr, 3)})` : ""}`;
    const minSoc = eNum(pa.applied_min_soc);
    const minTxt = minSoc === null ? "—" : `${this._n(minSoc, 0)} %`;
    // R1 (v1.3.5) : réserve des heures creuses d'une nuit non rentable, sous la valeur en cours
    const rFrom = this._time(pa.reserve_from);
    const rUntil = this._time(pa.reserve_until);
    const reserveTxt = pa.reserve_soc != null && rFrom && rUntil ? t.reserveSpan(this._n(pa.reserve_soc, 0), rFrom, rUntil) : "";
    const rows = [
      // v1.4.0 (ex-1.3.7) : même découpage de journée que la carte Chef d'orchestre (day_start)
      [t.solar, tomorrow ? this._kwh(tomorrow.solar_kwh) : this._kwh(val("forecast_solar")?.state)],
      [t.consumption, tomorrow ? this._kwh(tomorrow.consumption_kwh) : this._kwh(val("forecast_consumption")?.state)],
      [t.toCharge, paused ? "—" : this._kwh(val("energy_to_charge")?.state)],
      [t.gap, gapTxt, gap !== null && thr !== null && pa.tariff_ok !== false ? (gap >= thr ? "good" : "bad") : "", "gain"],
      [t.slot, slot],
      [t.minSoc, minTxt, "", "minsoc"],
      ...(reserveTxt ? [["", reserveTxt, "sub"]] : []),
    ];
    // v1.4.12 : charge complète prévue, avec son départ, son coût et un accès direct au report
    const fullAct = on && t.full[pa.full_charge_planned] ? pa.full_charge_planned : null;
    const fullBits = [];
    if (fullAct) {
      if (fullAct === "scheduled") fullBits.push(t.fullFrom(this._day(pa.full_charge_at)));
      if (fullAct === "now" || fullAct === "scheduled") {
        if (eNum(pa.full_charge_kwh) !== null) fullBits.push(`≈ ${this._kwh(pa.full_charge_kwh)}${eNum(pa.full_charge_cost) !== null ? ` (≈ ${this._n(pa.full_charge_cost, 2)} €)` : ""}`);
        if (pa.full_charge_end) fullBits.push(t.fullEnd(this._day(pa.full_charge_end)));
      }
      if (fullAct !== "sun" && eNum(pa.full_charge_power_used) !== null) fullBits.push(this._w(pa.full_charge_power_used));
    }
    const fullHtml = fullAct
      ? `<div class="row"><span class="lab">${eEsc(t.fullRow)}${this._info("fullplan")}</span><b class="warn">${eEsc(t.full[fullAct])}</b></div>
        ${this._bubble("fullplan", this._t.info.full)}
        ${fullBits.length ? `<div class="row sub"><span></span><span class="muted small">${eEsc(fullBits.join(" · "))}</span></div>` : ""}
        ${pa.full_charge_request === "auto" ? `<div class="muted small">${eEsc(t.fullWhy)}</div>` : ""}
        ${fullAct === "tonight" && pa.may_not_finish ? `<div class="small"><b class="warn">${eEsc(t.fullLate)}</b></div>` : ""}
        <div class="row sub"><span></span><button class="fulllink" data-act="fullmenu">${eEsc(t.fullChange)}<ha-icon icon="mdi:chevron-down"></ha-icon></button></div>`
      : "";
    const body = `<div class="verdict ${tone}">${eEsc(label)}</div>
      <div class="rows">${rows
        .map(([k, v, cls, info]) => cls === "sub" ? `<div class="row sub"><span></span><span class="muted small">${eEsc(v)}</span></div>` : `<div class="row"><span class="lab">${eEsc(k)}${info ? this._info(info) : ""}</span><b class="${cls || ""}">${eEsc(v)}</b></div>${info ? this._bubble(info, this._t.info[info]) : ""}`)
        .join("")}
      ${fullHtml}
      ${pa.full_charge && on ? `<div class="note piloted"><ha-icon icon="mdi:white-balance-sunny"></ha-icon>${eEsc(t.fullCharge)}</div>` : ""}
      </div>`;
    return this._section("mdi:calendar-clock", t.title, body, this._action("detail", "mdi:chart-timeline-variant", t.detail));
  }

  /* ---- Puissance au tableau */
  _power({ ents, watched }) {
    const t = this._t.power;
    const st = this._state(ents.chef.board_power);
    watched.push(ents.chef.board_power);
    const a = st?.attributes || {};
    const kva = eNum(a.subscribed_kva);
    const warn = eNum(this._config.gauge_warn) ?? eNum(a.gauge_warn) ?? 80;
    const crit = eNum(this._config.gauge_crit) ?? eNum(a.gauge_crit) ?? 95;
    const p = this._ok(st) ? eNum(st.state) : null;
    const parts = [];
    if (!a.power_entity) {
      parts.push(this._warn(t.noSensor));
    } else {
      const pct = p !== null && kva ? (p / (kva * 1000)) * 100 : null;
      const level = pct === null ? "" : pct >= crit ? "crit" : pct >= warn ? "warn" : "ok";
      const kvaTxt = kva ? `${this._n(kva, 0)} kVA` : "? kVA";
      parts.push(`<div class="gauge-head"><span class="big">${eEsc(p === null ? this._t.unavailable : this._w(p))}</span>
          <span class="muted">${eEsc(t.of)} ${eEsc(kvaTxt)}</span></div>
        <div class="gauge ${level}" role="meter" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${pct === null ? 0 : Math.round(pct)}">
          <div class="fill" style="width:${pct === null ? 0 : Math.min(100, pct).toFixed(1)}%"></div>
          <div class="tick" style="left:${warn}%"></div><div class="tick" style="left:${crit}%"></div>
        </div>`);
      if (!kva) parts.push(this._warn(t.noKva));
      else if (a.margin_w != null) parts.push(`<div class="rows"><div class="row"><span class="lab">${eEsc(t.margin)}${this._info("margin")}</span><b class="${level === "ok" ? "" : level}">${eEsc(this._w(a.margin_w))}</b></div>${this._bubble("margin", this._t.info.margin)}</div>`);
    }
    const loads = Array.isArray(a.loads) ? a.loads : [];
    if (loads.length) {
      parts.push(
        `<div class="loads">${loads
          .map((l) => {
            const state = l.running === true ? t.running : l.running === false ? t.stopped : t.unknown;
            const measured = l.current_w != null;
            const pw = this._w(measured ? l.current_w : l.power_w);
            return `<div class="load ${l.running ? "run" : ""}"><span class="dot"></span><span class="lname">${eEsc(l.name)}${l.battery === false ? `<span class="chip small ghost">${eEsc(t.grid)}</span>` : ""}</span><span class="muted">${eEsc(state)}</span><b class="${measured ? "" : "nominal"}">${eEsc(measured ? pw : `${t.nominal} ${pw}`)}</b></div>`;
          })
          .join("")}</div>`
      );
    } else {
      parts.push(`<div class="muted small">${eEsc(t.noLoads)}</div>`);
    }
    return this._section("mdi:flash", t.title, parts.join(""));
  }

  _footer() {
    return `<div class="foot">${this._action("settings", "mdi:cog-outline", this._t.settings)}</div>`;
  }

  /* ---------------------------------------------------------------- actions */
  _navigate(path) {
    history.pushState(null, "", path);
    window.dispatchEvent(new CustomEvent("location-changed", { detail: { replace: false } }));
  }
  _onClick(ev) {
    const btn = ev.composedPath().find((n) => n.dataset?.act);
    if (!btn || btn.disabled) return;
    const act = btn.dataset.act;
    const ents = this._entities();
    const plan = this._state(ents.chef.night_plan);
    const sw = this._state(ents.chef.auto_control);
    if (act === "toggle" && sw) {
      this._hass.callService("switch", sw.state === "on" ? "turn_off" : "turn_on", { entity_id: sw.entity_id });
    } else if (act === "repairs") {
      this._navigate("/config/repairs");
    } else if (act === "settings") {
      this._navigate(`/config/integrations/integration/${CHEF}`);
    } else if (act === "tariff") {
      this._open("tarifs-electricite-card", { type: "custom:tarifs-electricite-card", entity: plan?.attributes?.tariff_entity, afficher_frise: true, afficher_tempo: true, afficher_grille: true }, this._t.tariff.title);
    } else if (act === "zendure") {
      const { main } = this._devices({ sw, ents });
      this._open("zendure-solarflow-card", { type: "custom:zendure-solarflow-card", device_id: main, show_history: true, show_flow: true }, this._t.bat.title);
    } else if (act === "detail") {
      this._open("chef-orchestre-card", { type: "custom:chef-orchestre-card", show_chart: true, show_modes: true, show_settings: true }, this._t.plan.title);
    } else if (act === "close") {
      this._close();
    } else if (act === "info") {
      this._openInfo = this._openInfo === btn.dataset.key ? null : btn.dataset.key;
      this._render();
    } else if (act === "bat_toggle" && ents.chef.battery_control) {
      const st = this._state(ents.chef.battery_control);
      this._hass.callService("switch", st?.state === "on" ? "turn_off" : "turn_on", { entity_id: ents.chef.battery_control });
    } else if (act === "router_toggle" && btn.dataset.key) {
      const st = this._state(btn.dataset.key);
      this._hass.callService("switch", st?.state === "on" ? "turn_off" : "turn_on", { entity_id: btn.dataset.key });
    } else if (act === "routercard") {
      // La carte du routeur se configure par son sélecteur de mode (entity), pas par l'appareil
      const sel = ents.all.find(
        (e) => e.platform === ROUTER && e.device_id === btn.dataset.key && e.translation_key === "operating_mode"
      );
      this._open(
        "f1atb-routeur-card",
        { type: "custom:f1atb-routeur-card", entity: sel?.entity_id, show_tiles: true, show_controls: true, show_planning: true },
        btn.dataset.name || this._t.router.title
      );
    } else if (act === "fullmenu") {
      this._menu(ents);
    } else if (act === "pick") {
      if (["now", "tonight", "scheduled"].includes(btn.dataset.key)) this._fullForm(plan, btn.dataset.key);
      else this._pick(ents, btn.dataset.key);
    } else if (act === "confirm_full") {
      this._sendFull(plan, btn.dataset.key);
    }
  }
  _open(tag, config, title) {
    const pop = this.shadowRoot.getElementById("pop");
    pop.innerHTML = `<div class="overlay" data-act="close"></div>
      <div class="dialog" role="dialog" aria-modal="true" aria-label="${eEsc(title)}">
        <div class="dh"><span>${eEsc(title)}</span><button class="icon" data-act="close" aria-label="${eEsc(this._t.close)}"><ha-icon icon="mdi:close"></ha-icon></button></div>
        <div class="dbody"></div></div>`;
    const body = pop.querySelector(".dbody");
    this._popCard = null;
    if (customElements.get(tag)) {
      try {
        const el = document.createElement(tag);
        el.setConfig(config);
        el.hass = this._hass;
        body.appendChild(el);
        this._popCard = el;
      } catch (e) {
        body.innerHTML = `<div class="msg warn"><ha-icon icon="mdi:alert-outline"></ha-icon><span>${eEsc(e?.message || this._t.notLoaded)}</span></div>`;
      }
    } else {
      body.innerHTML = `<div class="msg warn"><ha-icon icon="mdi:alert-outline"></ha-icon><span>${eEsc(this._t.notLoaded)}</span></div>`;
    }
    this._onKey = (e) => e.key === "Escape" && this._close();
    window.addEventListener("keydown", this._onKey);
    pop.querySelector(".dialog button")?.focus();
  }
  _pick(ents, option) {
    if (ents.chef.full_charge) this._hass.callService("select", "select_option", { entity_id: ents.chef.full_charge, option });
    this._close();
  }
  _menu(ents) {
    const pop = this.shadowRoot.getElementById("pop");
    const f = this._t.full;
    const current = this._state(ents.chef.full_charge)?.state || "auto";
    pop.innerHTML = `<div class="overlay" data-act="close"></div>
      <div class="dialog sheet" role="dialog" aria-modal="true" aria-label="${eEsc(f.title)}">
        <div class="dh"><span>${eEsc(f.title)}</span><button class="icon" data-act="close" aria-label="${eEsc(this._t.close)}"><ha-icon icon="mdi:close"></ha-icon></button></div>
        <div class="dbody opts" role="radiogroup">${f.options
          .map(([k, label, desc]) => `<button class="opt ${k === current ? "sel" : ""}" role="radio" aria-checked="${k === current}" data-act="pick" data-key="${k}"><span class="radio"></span><span><b>${eEsc(label)}</b><span class="muted small">${eEsc(desc)}</span></span></button>`)
          .join("")}</div>
      </div>`;
    this._onKey = (e) => e.key === "Escape" && this._close();
    window.addEventListener("keydown", this._onKey);
  }
  /* v1.4.12 : date, puissance et estimation avant de valider une charge complète */
  _fullForm(plan, option) {
    const f = this._t.full;
    const a = plan?.attributes || {};
    const top = eNum(a.full_charge_power_max);
    const power = eNum(a.full_charge_power) ?? top;
    const at = option === "scheduled" ? eLocalInput(a.full_charge_at ? new Date(a.full_charge_at) : eNextCheap(a.hourly_plan)) : "";
    const body = this.shadowRoot.getElementById("pop").querySelector(".dbody");
    body.innerHTML = `<div class="confirm"><b>${eEsc(f.formTitle[option])}</b>
      ${option === "scheduled" ? `<label class="fld"><span>${eEsc(f.start)}</span><input type="datetime-local" id="fullat" value="${at}" min="${eLocalInput(new Date())}"></label>` : ""}
      ${top ? `<label class="fld"><span>${eEsc(f.power)} : <b id="fullw"></b></span><input type="range" id="fullpower" min="300" max="${top}" step="50" value="${power}"></label>` : ""}
      <div id="fullest" aria-live="polite"></div>
      ${top ? `<p class="muted small">${eEsc(f.powerNote)}</p>` : ""}
      <div class="btns"><button class="act ghostbtn" data-act="close">${eEsc(f.cancel)}</button><button class="act" id="fullok" data-act="confirm_full" data-key="${option}">${eEsc(f.confirm)}</button></div></div>`;
    const refresh = () => this._fullEstimate(a, option);
    body.querySelectorAll("input").forEach((el) => el.addEventListener("input", refresh));
    refresh();
  }
  /* La position la plus haute du curseur vaut toujours le maximum, même s'il n'est pas un multiple de 50 */
  _fullPower(top) {
    const el = this.shadowRoot.getElementById("fullpower");
    if (!el || !top) return null;
    const v = Number(el.value);
    return v + 50 > top ? top : v;
  }
  _fullEstimate(a, option) {
    const f = this._t.full;
    const root = this.shadowRoot;
    const top = eNum(a.full_charge_power_max);
    const power = this._fullPower(top);
    if (power) root.getElementById("fullw").textContent = power >= top ? `${this._w(top)} (${f.powerMax})` : this._w(power);
    const now = new Date();
    const at = option === "scheduled" ? new Date(root.getElementById("fullat").value) : now;
    const ok = !isNaN(at) && at >= new Date(now.getTime() - 60000);
    root.getElementById("fullok").disabled = !ok;
    const lines = [];
    const warn = [];
    if (!ok) warn.push(f.past);
    else {
      const steps = a.hourly_plan || [];
      // Niveau au départ : celui du plan, sauf si une autre charge complète l'a déjà rempli
      let kwh = eNum(a.full_charge_now_kwh);
      const perPoint = eNum(a.full_charge_kwh_per_point);
      if (option === "scheduled" && perPoint && !["tonight", "now", "scheduled"].includes(a.full_charge_planned)) {
        const before = steps.filter((s) => new Date(s.start) < at).pop();
        if (eNum(before?.soc) !== null) kwh = Math.max(0, 100 - before.soc) * perPoint;
      }
      const watts = power || 2400;
      if (kwh !== null && option === "tonight") {
        const hours = kwh / (watts / 1000);
        lines.push(f.estimate(this._kwh(kwh), null), f.lasts(`${this._n(hours, 1)} h`));
        const span = (new Date(a.window_end) - Math.max(new Date(a.window_start), now)) / 3600000;
        if (span > 0 && hours > span) warn.push(f.tooSlow);
      } else if (kwh !== null) {
        const e = eFullEstimate(steps, at, kwh, watts, eNum(a.import_limit));
        lines.push(f.estimate(this._kwh(kwh), e.cost === null ? null : `${this._n(e.cost, 2)} €`), f.ends(this._day(e.end)));
        if (e.cost === null) lines.push(f.noPrice);
        if (e.peak > 0.05) warn.push(f.peak(this._kwh(e.peak)));
      }
      if (lines.length) lines.push(f.estimated);
      const cal = a.full_charge_calibration ? new Date(a.full_charge_calibration) : null;
      if (option === "scheduled" && cal && at > cal)
        warn.push(f.afterCal(cal.toLocaleDateString(this._locale, { day: "numeric", month: "long" })));
    }
    root.getElementById("fullest").innerHTML = `${lines.length ? `<p class="muted">${eEsc(lines.join(" "))}</p>` : ""}${warn
      .map((w) => `<p><b class="warn">${eEsc(w)}</b></p>`)
      .join("")}`;
  }
  _sendFull(plan, option) {
    const data = { when: option };
    const power = this._fullPower(eNum(plan?.attributes?.full_charge_power_max));
    if (power) data.power_w = power;
    if (option === "scheduled") data.at = new Date(this.shadowRoot.getElementById("fullat").value).toISOString();
    this._hass.callService(CHEF, "full_charge", data);
    this._close();
  }
  _close() {
    const pop = this.shadowRoot?.getElementById("pop");
    if (pop) pop.innerHTML = "";
    this._popCard = null;
    if (this._onKey) window.removeEventListener("keydown", this._onKey);
  }
  disconnectedCallback() {
    this._close();
  }
}

const ENERGY_STYLE = `
:host{display:block}
ha-card{display:block;padding:16px;overflow:hidden}
.head{display:flex;align-items:center;justify-content:space-between;gap:12px}
.title{font-size:1.35rem;font-weight:500;color:var(--primary-text-color)}
.sub,.muted{color:var(--secondary-text-color)}
.small{font-size:.85rem}
button{font:inherit;color:inherit;background:none;border:0;cursor:pointer;-webkit-tap-highlight-color:transparent}
button:disabled{cursor:not-allowed;opacity:.5}
button:focus-visible{outline:2px solid var(--primary-color);outline-offset:2px}
.pilot{display:flex;align-items:center;gap:10px;min-height:44px;padding:0 14px 0 8px;border-radius:22px;
  background:color-mix(in srgb,var(--secondary-text-color) 14%,transparent);font-weight:500}
.pilot .knob{width:36px;height:20px;border-radius:10px;background:var(--disabled-color,#9e9e9e);position:relative;flex:none;transition:background .2s}
.pilot .knob::after{content:"";position:absolute;top:2px;left:2px;width:16px;height:16px;border-radius:50%;background:#fff;transition:left .2s}
.pilot.on{background:color-mix(in srgb,var(--primary-color) 16%,transparent);color:var(--primary-color)}
.pilot.on .knob{background:var(--primary-color)}
.pilot.on .knob::after{left:18px}
.pilot.off{color:var(--secondary-text-color)}
section{margin-top:16px;padding-top:14px;border-top:1px solid var(--divider-color,rgba(127,127,127,.2))}
.sh{display:flex;align-items:center;gap:8px;font-weight:500;margin-bottom:10px;color:var(--primary-text-color)}
.sh ha-icon{--mdc-icon-size:20px;color:var(--state-icon-color,var(--primary-color))}
.rows{display:flex;flex-direction:column;gap:6px;flex:1;min-width:0}
.row{display:flex;justify-content:space-between;gap:12px;align-items:baseline}
.row span{color:var(--secondary-text-color)}
.row b{font-weight:500;text-align:right}
.row.sub{margin-top:-4px}
.row.sub .small{font-size:.82rem;text-align:right}
b.good{color:var(--success-color,#43a047)} b.bad,b.crit{color:var(--error-color,#db4437)} b.warn{color:var(--warning-color,#ffa000)}
.big{font-size:1.5rem;font-weight:500}
.tariff{display:flex;align-items:center;flex-wrap:wrap;gap:8px;margin-bottom:10px}
.tariff .big{margin-left:auto}
.chip{display:inline-flex;align-items:center;min-height:28px;padding:0 10px;border-radius:14px;font-weight:500;font-size:.9rem}
.chip.hp{background:color-mix(in srgb,var(--warning-color,#ffa000) 22%,transparent)}
.chip.hc{background:color-mix(in srgb,var(--success-color,#43a047) 22%,transparent)}
.chip.ghost{border:1px solid var(--divider-color,rgba(127,127,127,.35))}
.chip.tempo-bleu{background:color-mix(in srgb,#1e88e5 26%,transparent)}
.chip.tempo-blanc{background:color-mix(in srgb,var(--secondary-text-color) 18%,transparent)}
.chip.tempo-rouge{background:color-mix(in srgb,#e53935 28%,transparent)}
.bat{display:flex;gap:14px;align-items:center}
.rows.costs{margin-top:10px;font-size:.92em}
.ring{width:84px;height:84px;flex:none}
.ring circle{fill:none;stroke-width:8;stroke-linecap:round}
.ring .track{stroke:color-mix(in srgb,var(--secondary-text-color) 20%,transparent)}
.ring text{fill:var(--primary-text-color);font-size:15px;font-weight:500}
.note{display:flex;align-items:center;gap:6px;font-size:.88rem;color:var(--secondary-text-color)}
.note ha-icon{--mdc-icon-size:18px}
.note.piloted{color:var(--primary-color)}
.units{margin-top:10px;display:flex;flex-direction:column;gap:6px}
.unit{display:grid;grid-template-columns:1fr auto;gap:2px 12px;padding:8px 10px;border-radius:10px;
  background:color-mix(in srgb,var(--secondary-text-color) 8%,transparent)}
.uname{font-weight:500;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.usoc{font-weight:500;text-align:right}
.upow,.ulim{font-size:.85rem;color:var(--secondary-text-color)}
.ulim{text-align:right}
.verdict{display:inline-flex;align-items:center;min-height:30px;padding:0 12px;border-radius:15px;font-weight:500;margin-bottom:10px}
.verdict.good{background:color-mix(in srgb,var(--success-color,#43a047) 20%,transparent);color:var(--success-color,#43a047)}
.verdict.bad{background:color-mix(in srgb,var(--error-color,#db4437) 18%,transparent);color:var(--error-color,#db4437)}
.verdict.muted{background:color-mix(in srgb,var(--secondary-text-color) 16%,transparent);color:var(--secondary-text-color)}
.verdict.info{background:color-mix(in srgb,var(--primary-color) 16%,transparent);color:var(--primary-color)}
.gauge-head{display:flex;align-items:baseline;gap:8px;margin-bottom:8px}
.gauge{position:relative;height:14px;border-radius:7px;background:color-mix(in srgb,var(--secondary-text-color) 18%,transparent);overflow:hidden;margin-bottom:10px}
.gauge .fill{height:100%;border-radius:7px;background:var(--success-color,#43a047);transition:width .4s}
.gauge.warn .fill{background:var(--warning-color,#ffa000)}
.gauge.crit .fill{background:var(--error-color,#db4437)}
.gauge .tick{position:absolute;top:0;bottom:0;width:2px;background:var(--card-background-color,#fff);opacity:.8}
.loads{display:flex;flex-direction:column;gap:4px;margin-top:8px}
.load{display:grid;grid-template-columns:auto 1fr auto auto;align-items:center;gap:10px;min-height:32px}
.load .dot{width:10px;height:10px;border-radius:50%;background:var(--disabled-color,#9e9e9e)}
.load.run .dot{background:var(--warning-color,#ffa000)}
b.nominal{font-weight:400;color:var(--secondary-text-color)}
.lname{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.msg{display:flex;gap:10px;align-items:flex-start;padding:10px 12px;border-radius:10px;font-size:.92rem;line-height:1.4}
.msg ha-icon{flex:none;--mdc-icon-size:20px}
.msg.warn{background:color-mix(in srgb,var(--warning-color,#ffa000) 14%,transparent)}
.msg.warn ha-icon{color:var(--warning-color,#ffa000)}
.link{color:var(--primary-color);text-decoration:underline;padding:0;min-height:0;font-weight:500}
.act{display:flex;align-items:center;gap:10px;width:100%;min-height:44px;margin-top:10px;padding:0 12px;border-radius:10px;
  background:color-mix(in srgb,var(--primary-color) 10%,transparent);color:var(--primary-color);font-weight:500;text-align:left}
.act span{flex:1}
.act ha-icon{--mdc-icon-size:20px}
.foot{margin-top:16px}
.grow{flex:1}
.lab{display:inline-flex;align-items:center;gap:6px}
.ibtn{position:relative;width:20px;height:20px;border-radius:50%;border:1.5px solid currentColor;font:600 12px/1 Georgia,serif;font-style:italic;
  color:var(--secondary-text-color);display:inline-flex;align-items:center;justify-content:center;padding:0;flex:none}
.ibtn::after{content:"";position:absolute;inset:-12px}
.ibtn.open{color:var(--primary-color);background:color-mix(in srgb,var(--primary-color) 14%,transparent)}
.bubble{margin:2px 0 6px;padding:10px 12px;border-radius:10px;font-size:.86rem;line-height:1.45;
  background:color-mix(in srgb,var(--primary-color) 10%,transparent);color:var(--primary-text-color)}
.bubble.span2{grid-column:1/-1}
.mini{position:relative;width:44px;height:26px;border-radius:13px;background:var(--disabled-color,#9e9e9e);padding:0;flex:none;transition:background .2s}
.mini .knob{position:absolute;top:3px;left:3px;width:20px;height:20px;border-radius:50%;background:#fff;transition:left .2s}
.mini.on{background:var(--primary-color)}
.mini.on .knob{left:21px}
.mini::after{content:"";position:absolute;inset:-9px 0}
.ufull{grid-column:1/-1;display:flex;align-items:center;gap:8px;margin-top:2px}
.fulllink{display:inline-flex;align-items:center;gap:2px;font-size:.85rem;color:var(--secondary-text-color);padding:6px 0;min-height:32px}
.fulllink ha-icon{--mdc-icon-size:16px}
.fulllink.late{color:var(--warning-color,#ffa000);font-weight:500}
b.warn{color:var(--warning-color,#ffa000)}
.chip.small{min-height:22px;padding:0 8px;font-size:.78rem;border-radius:11px}
.lname .chip.small{margin-left:6px}
.chip.good{background:color-mix(in srgb,var(--success-color,#43a047) 20%,transparent);color:var(--success-color,#43a047)}
.chip.blue{background:color-mix(in srgb,var(--primary-color) 16%,transparent);color:var(--primary-color)}
.chip.warn{background:color-mix(in srgb,var(--warning-color,#ffa000) 18%,transparent);color:var(--warning-color,#ffa000)}
.chip.muted{background:color-mix(in srgb,var(--secondary-text-color) 16%,transparent);color:var(--secondary-text-color)}
.routers{display:flex;flex-direction:column;gap:8px}
.ronext{align-items:flex-start;margin:6px 0 2px}
.ronext ha-icon{flex:none;margin-top:1px}
.ronext.heat{color:var(--primary-color)}
.rline{padding:8px 10px;border-radius:10px;background:color-mix(in srgb,var(--secondary-text-color) 8%,transparent)}
.rline.offline{opacity:.6}
.rhead{display:flex;align-items:center;gap:8px}
.rname{font-weight:500}
.rbody{display:flex;align-items:center;gap:12px;margin-top:4px;flex-wrap:wrap}
.rtemp{font-size:1.15rem;font-weight:500}
.rpow{color:var(--secondary-text-color)}
.rbody .open{margin-left:auto;color:var(--primary-color)}
.opts{display:flex;flex-direction:column;padding:6px 8px 14px}
.opt{display:flex;gap:12px;align-items:flex-start;text-align:left;padding:12px 10px;border-radius:10px;min-height:44px}
.opt b{display:block;font-weight:500;margin-bottom:2px}
.opt .radio{flex:none;width:18px;height:18px;margin-top:2px;border-radius:50%;border:2px solid var(--secondary-text-color)}
.opt.sel{background:color-mix(in srgb,var(--primary-color) 10%,transparent)}
.opt.sel .radio{border-color:var(--primary-color);box-shadow:inset 0 0 0 3px var(--card-background-color,#fff),inset 0 0 0 10px var(--primary-color)}
.confirm{padding:8px 10px 14px}
.confirm p{margin:6px 0 12px}
.btns{display:flex;gap:10px}
.btns .act[disabled]{opacity:.45;pointer-events:none}
.fld{display:block;margin:12px 0}
.fld span{display:block;margin-bottom:6px}
.fld input{width:100%;box-sizing:border-box;min-height:44px;font:inherit;color:var(--primary-text-color);accent-color:var(--primary-color)}
.fld input[type=datetime-local]{padding:8px 10px;border-radius:10px;border:1px solid var(--divider-color,rgba(127,127,127,.4));background:var(--card-background-color,#fff)}
.btns .act{margin-top:0;justify-content:center;text-align:center}
.ghostbtn{background:color-mix(in srgb,var(--secondary-text-color) 12%,transparent);color:var(--primary-text-color)}
.overlay{position:fixed;inset:0;background:rgba(0,0,0,.45);z-index:8}
.dialog{position:fixed;z-index:9;left:50%;top:50%;transform:translate(-50%,-50%);width:min(560px,calc(100vw - 16px));
  max-height:calc(100vh - 32px);overflow:auto;border-radius:16px;background:var(--card-background-color,#fff);
  box-shadow:0 10px 40px rgba(0,0,0,.35)}
.dh{position:sticky;top:0;z-index:1;display:flex;align-items:center;justify-content:space-between;padding:6px 6px 6px 18px;
  font-weight:500;background:var(--card-background-color,#fff);border-bottom:1px solid var(--divider-color,rgba(127,127,127,.2))}
.icon{width:44px;height:44px;display:flex;align-items:center;justify-content:center;border-radius:50%}
.dbody{padding:8px}
@media (max-width:420px){ha-card{padding:12px}.big{font-size:1.25rem}.ring{width:72px;height:72px}}
`;

/* ------------------------------------------------------------------ éditeur visuel */
class ChefOrchestreEnergieCardEditor extends HTMLElement {
  setConfig(config) {
    this._config = { ...config };
    this._draw();
  }
  set hass(hass) {
    this._hass = hass;
    this._draw();
  }
  _draw() {
    if (!this._hass || !this._config) return;
    const lang = (this._hass.locale?.language || "en").slice(0, 2);
    const t = (ENERGY_I18N[lang] || ENERGY_I18N.en).editor;
    if (!this._form) {
      this._form = document.createElement("ha-form");
      this._form.computeLabel = (s) => t[s.name] || s.name;
      this._form.addEventListener("value-changed", (ev) => {
        this._config = { ...this._config, ...ev.detail.value };
        this.dispatchEvent(new CustomEvent("config-changed", { detail: { config: this._config }, bubbles: true, composed: true }));
      });
      this.appendChild(this._form);
    }
    this._form.hass = this._hass;
    this._form.schema = [
      ...BLOCKS.map((name) => ({ name, selector: { boolean: {} } })),
      { name: "gauge_warn", selector: { number: { min: 50, max: 100, step: 1, mode: "box", unit_of_measurement: "%" } } },
      { name: "gauge_crit", selector: { number: { min: 50, max: 100, step: 1, mode: "box", unit_of_measurement: "%" } } },
    ];
    this._form.data = this._config;
  }
}

if (!customElements.get("chef-orchestre-energie-card")) {
  customElements.define("chef-orchestre-energie-card", ChefOrchestreEnergieCard);
  customElements.define("chef-orchestre-energie-card-editor", ChefOrchestreEnergieCardEditor);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: "chef-orchestre-energie-card",
    name: "SEE — Énergie",
    description: "Tarif, batteries, plan et puissance au tableau / Tariff, batteries, plan and panel power",
    preview: true,
    documentationURL: "https://github.com/JVmaisGpeur/ha-chef-orchestre-energie",
  });
  console.info(`%c CHEF-ORCHESTRE-ENERGIE-CARD %c ${ENERGY_CARD_VERSION} `, "background:#0b7a75;color:#fff", "");
}
