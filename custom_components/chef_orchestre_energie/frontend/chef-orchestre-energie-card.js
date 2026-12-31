/**
 * SEE – carte « Énergie SEE » (v1.9.1).
 * Vue d'ensemble : prix, commandes, flux, énergie de la journée, stockage et routeur.
 *
 *   type: custom:chef-orchestre-energie-card
 *   devices:                    # facultatif : 4 appareils au plus à côté de la maison
 *     - sensor.exemple_puissance   (sinon, choisis dans la carte et gardés par SEE)
 *
 * Les anciennes options (show_tariff, gauge_warn…) sont acceptées et sans effet.
 */
const ENERGY_CARD_VERSION = "1.9.1";
const SEE = "chef_orchestre_energie";
const ZEN = "zendure_local";
const ROU = "f1atb_routeur";
const BAD = new Set(["unavailable", "unknown", "", "null", "undefined", "None"]);
const COL = { solar: "#EF9F27", battery: "#1D9E75", grid: "#378ADD" };
/* Graphique de la journée : couleurs du tableau Énergie de Home Assistant, celles du thème s'il les change */
const DAY = {
  solar: "var(--energy-solar-color,#ff9800)",
  battery: "var(--energy-battery-out-color,#4db6ac)",
  grid: "var(--energy-grid-consumption-color,#488fc2)",
  cha: "var(--energy-battery-in-color,#f06292)",
  gout: "var(--energy-grid-return-color,#8353d1)",
};
const dayMark = (c) => `<span class="sq" style="--c:${DAY[c]}"></span>`;
const TEMPO = { bleu: "#378ADD", blanc: "#ffffff", rouge: "#d42024" };
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const num = (v) => (v === null || v === undefined || BAD.has(String(v)) || isNaN(Number(v)) ? null : Number(v));
let LOC = "fr"; // langue de Home Assistant, posée à chaque mise à jour
const nf = (v, d = 0) => new Intl.NumberFormat(LOC, { minimumFractionDigits: d, maximumFractionDigits: d }).format(v);
const W = (v) => (v === null || v === undefined ? "—" : `${nf(Math.round(v))} W`);
const Wh = (k) => (k === null ? "—" : k < 1 ? `${nf(k * 1000)} Wh` : `${nf(k, 1)} kWh`);

const ENERGY_I18N = {
  fr: {
    title: "Énergie SEE",
    noSee: "SEE n'est pas trouvé dans Home Assistant.",
    auto: "Gestion automatique",
    autoOn: "Gestion automatique active",
    autoOff: "Gestion automatique coupée",
    batCtl: "Gestion des batteries",
    rouCtl: "Gestion du routeur",
    rouCtlOf: (n) => `Gestion de ${n}`,
    turnOff: (l) => `Couper la ${l.charAt(0).toLowerCase()}${l.slice(1)} ?`,
    turnOn: (l) => `Rallumer la ${l.charAt(0).toLowerCase()}${l.slice(1)} ?`,
    confirm: "Confirmer",
    cancel: "Annuler",
    back: "← Carte SEE",
    notLoaded: "Cette carte n'est pas chargée. Vérifiez que son intégration est installée, puis rechargez la page.",
    price: "Prix actuel du kWh",
    none: "Indisponible",
    period: { peak: "", cheap: "", base: "", dyn: "" },
    colors: { bleu: "bleu", blanc: "blanc", rouge: "rouge" },
    tempo: { today: "Aujourd'hui", tomorrow: "Demain", until6: "Jusqu'à 6 h", after6: "Ensuite", expected: "prévu", unknown: "pas encore connu" },
    plan: "Détail du plan",
    advice: "Conseil du jour",
    batCard: "Carte batterie",
    rouCard: "Carte routeur",
    instant: "Puissance instantanée",
    addDev: "+ Appareils",
    devs: "Appareils",
    solar: "Solaire",
    battery: "Batterie",
    grid: "Réseau",
    toGrid: "Vers le réseau",
    house: "Maison",
    charging: "en charge",
    discharging: "en décharge",
    idle: "au repos",
    day: "Énergie de la journée",
    dayAria: "Énergie reçue par demi-heure : solaire, batterie et réseau",
    dayAria2: "Par demi-heure. Au-dessus de zéro : tout ce que donnent le solaire, la batterie et le réseau. Au-dessous : énergie mise en batterie et injectée au réseau. Ligne : consommation de la maison.",
    legUp: "Entrées :",
    legDown: "Sorties :",
    stored: "mis en batterie",
    injected: "injecté au réseau",
    loading: "Chargement…",
    noEnergy: "Pas de mesure : choisissez les compteurs dans le tableau de bord Énergie de Home Assistant.",
    dayErr: (m) => `Énergie de la journée indisponible. ${m}`,
    dayNone: "Pas encore de mesure aujourd'hui.",
    legHome: "Consommation de la maison",
    dayHome: (n) => `Maison ${n} kWh`,
    daySum: (n) => `Depuis minuit : maison ${n} kWh.`,
    dayIn: (s, b, g) => `Entrées : solaire ${s}, batterie ${b}, réseau ${g} kWh.`,
    dayOut: (x) => `Sorties : ${x} kWh.`,
    dayTap: "Touchez une barre.",
    slot: (a, b, n) => `${a} à ${b} : maison ${n} kWh.`,
    storage: "Stockage",
    reserve: "Réserve",
    yes: "Oui",
    no: "Non",
    min: "min",
    max: "max",
    minimum: "minimum",
    maximum: "maximum",
    level: "Niveau de charge voulu",
    cPower: "Puissance de charge",
    dPower: "Puissance de décharge",
    order: (n, lo, hi, u) => `${n} : le minimum doit être plus petit que le maximum, entre ${lo} et ${hi} ${u}.`,
    batUnknown: "Batteries : puissance indisponible.",
    batCharge: (w) => `Batteries en charge à ${w}.`,
    batDischarge: (w) => `Batteries en décharge à ${w}.`,
    batIdle: "Batteries au repos.",
    resOn: (p) => `Réserve de ${p} %, gardée d'un jour à l'autre et complétée par le réseau seulement en heures creuses.`,
    resOnBase: (p) => `Réserve de ${p} %, gardée d'un jour à l'autre et rechargée par le soleil seulement : ce contrat n'a pas d'heures creuses.`,
    resOff: (p) => `Sans réserve : le minimum est celui des batteries, ${p} %.`,
    capOn: (p, h) => `Charge arrêtée à ${p} %, retour à 100 % à ${h}.`,
    capReached: (p, h) => `Niveau maximum de ${p} % atteint : le surplus va au routeur ou au réseau. Retour à 100 % à ${h}.`,
    capOff: "Pas de limite de charge.",
    guardOn: (w, c) => `Contrat protégé : au-dessus de ${w} au compteur, les batteries aident${c ? ", même en heures creuses" : ""}.`,
    guardUser: "La puissance maximale au compteur que vous avez réglée dans Zendure est gardée.",
    guardNone: "Les batteries ne peuvent pas protéger la limite du contrat : puissance souscrite inconnue, ou mise à jour de Zendure local nécessaire.",
    needZen: "Les puissances minimales demandent Zendure local 1.9.0 ou plus récent.",
    needCeil: "Les niveaux et les puissances demandent une version plus récente de Zendure local.",
    router: "Routeur",
    temp: "Température",
    tankAria: (x) => `Eau chaude : ${x}`,
    tempUnknown: "température inconnue",
    routed: "Puissance routée",
    routedDay: "Énergie routée aujourd'hui",
    now: "En ce moment",
    states: {
      locked: "Batteries d'abord",
      routing: "Routage solaire",
      shed: "Coupé : les batteries le chauffaient",
      on_blocked: "Plage de chauffe bloquée",
      boost: "Chauffe en heures creuses",
      hot: "Ballon chaud",
      shifted: "Plage de chauffe déplacée",
      shift_heat: "Chauffe déplacée en cours",
      hygiene: "Chauffe gardée pour l'hygiène",
      spare: "Soleil en trop pour les batteries",
      forced_heat: "Chauffe demandée",
      forced_pause: "Chauffe en pause : limite du contrat",
      forced_sun: "Chauffe demandée, au surplus solaire",
      forced_sun_wait: "Attend le surplus solaire",
      offline: "Hors ligne",
      display_only: "Affichage seulement",
      autonomous: "Fonctionne seul",
    },
    nextOn: {
      heat: (a, b, c) => `Chauffe prévue de ${a} à ${b}${c ? ` si l'eau est sous ${c} °C` : ""}.`,
      sun: (a, b) => `Pas de chauffe de ${a} à ${b} : le soleil devrait suffire.`,
      hot: (a, b) => `Pas de chauffe de ${a} à ${b} : l'eau est déjà chaude.`,
      shifted: (a, b, c) => `Chauffe déplacée par SEE de ${a} à ${b}${c ? `, jusqu'à ${c} °C` : ""}.`,
    },
    al: {
      power: (k) => `La maison approche de la limite de ${k} kVA du contrat.`,
      batteries: "Les batteries ne répondent pas.",
      unit: (n) => `${n} ne répond pas.`,
      low: (n, a, b) => `${n} est à ${a} %, sous son minimum de ${b} %.`,
      lowPlan: " Le soleil la recharge en premier, puis le réseau dès les heures creuses.",
      lowSun: " Le soleil la recharge en premier.",
      tariff: "Le prix de l'électricité n'est pas disponible.",
      router: (n) => `Le routeur ${n} ne répond pas.`,
    },
    f: {
      bat: {
        title: "Charger la batterie", noun: "Charge", what: "Niveau de charge voulu", power: "Puissance de charge", current: "Niveau actuel",
        already: (v) => `La batterie est déjà à ${v} % : choisissez plus haut.`,
        off: "Rallumez la gestion automatique et celle des batteries pour l'utiliser.", mute: "Les batteries ne répondent pas.",
      },
      eau: {
        title: "Chauffer l'eau", noun: "Chauffe", what: "Température voulue", power: "Puissance de chauffe", current: "Température actuelle",
        already: (v) => `L'eau est déjà à ${v} °C : choisissez plus haut.`,
        off: "Rallumez la gestion automatique et celle du routeur pour l'utiliser.", mute: "La température de l'eau n'est pas connue.",
      },
      voi: {
        title: "Charger la voiture", noun: "Charge de la voiture", what: "Niveau de charge voulu", power: "Puissance à la prise", current: "Niveau actuel",
        already: (v) => `La voiture est déjà à ${v} % : choisissez plus haut.`,
        off: "", mute: "Le suivi de recharge de la voiture ne répond pas.", stop: "Arrêter la charge",
      },
      whichCar: "Voiture",
      unplugged: "La voiture n'est pas notée comme branchée : vérifiez le câble.",
      noLevel: "Niveau de la batterie inconnu : seule une charge complète est possible.",
      carSun: (s, v, k) => `${s}, jusqu'à ${v} % avec le surplus solaire${k ? ` (environ ${k} kWh)` : ""}. La voiture passe avant la batterie et l'eau.`,
      carHelp: (s, v, k) => `${s}, jusqu'à ${v} % avec le solaire et les batteries${k ? ` (environ ${k} kWh)` : ""}. Les batteries aident jusqu'à leur niveau minimum, ou jusqu'à la réserve si elle est active.`,
      carHelpWait: "Ensuite, la voiture prend seulement le surplus solaire, et s'arrête s'il n'y a plus de soleil.",
      withHelp: ", avec le solaire et les batteries",
      waitHelp: (n, v) => `${n} en attente du soleil ou des batteries. Elle partira seule, jusqu'à ${v}`,
      helped: "Les batteries aident en ce moment.",
      carWait: "SEE règle la puissance selon le soleil et met en pause s'il n'y en a pas assez. Un nuage peut faire acheter un peu de courant pendant quelques minutes.",
      waitSun: (v) => `Attend le soleil : ${v}`,
      waiting: (n, v) => `${n} en attente du surplus solaire. Elle partira seule, jusqu'à ${v}`,
      offline: "Le routeur ne répond pas.",
      which: "Chauffe-eau",
      surplus: "Surplus solaire en ce moment",
      start: "Départ",
      startTime: "Heure de départ",
      now: "Maintenant",
      cheap: "Heures creuses",
      inH: (n) => `+${n} h`,
      go: "Départ tout de suite",
      goAt: (h) => `Départ à ${h}`,
      batSum: (s, e, k, c) => `${s}, fin vers ${e}. Environ ${k} kWh${c ? `, au plus ${c} € si tout vient du réseau` : ""}.`,
      batSum0: (s, v) => `${s}, arrêt à ${v} %.`,
      eauSum: (s, v, c) => `${s}, arrêt dès que l'eau atteint ${v} °C.${c ? ` Au plus ${c} € par heure si tout vient du réseau.` : ""}`,
      dear: "Au moins une partie se fait en dehors des heures creuses, au prix fort.",
      limit: "La limite du contrat peut être atteinte : la puissance sera baissée si besoin.",
      about: "La puissance de chauffe est approximative.",
      fixed: (w) => `Puissance de chauffe : celle du chauffe-eau${w ? ` (${w})` : ""}.`,
      at: (n, h) => `${n} à ${h}`,
      running: (v) => `En cours : ${v}`,
      paused: (v) => `En pause : ${v}`,
      planned: (n, h, v) => `${n} prévue à ${h}, jusqu'à ${v}`,
      active: (n, v) => `${n} en cours, jusqu'à ${v}`,
      held: (n, v) => `${n} en pause : la maison est près de la limite du contrat. Elle reprendra seule, jusqu'à ${v}`,
      withW: (w) => `, à ${w}.`,
      end: (e, c) => `Fin prévue vers ${e}${c ? `, environ ${c} €` : ""}.`,
      stop: "Arrêter et revenir en automatique",
      last: (w, r) => `La dernière fois, ${w} : ${r}.`,
      reasons: { done: "terminé normalement", cancelled: "annulé", missed: "le départ a été manqué", mute: "arrêté, mesure absente", thermostat: "arrêté par le thermostat du ballon", too_long: "arrêté, trop long", no_sun: "arrêté au coucher du soleil", not_taken: "arrêté, le chauffe-eau ne prenait plus le surplus", no_charge: "arrêté, la voiture ne prenait pas la charge", cut: "arrêté depuis la prise ou le suivi de recharge" },
      source: "Énergie",
      srcAll: "Solaire et réseau",
      srcSun: "Surplus solaire seulement",
      srcHelp: "Solaire et batteries",
      powerMax: "Puissance de charge maximum",
      follows: (w) => `Puissance de chauffe : elle suit le surplus${w ? `, jusqu'à ${w}` : ""}.`,
      sunrise: "Départ au lever du soleil",
      batSun: (s, v, k) => `${s}, jusqu'à ${v} % avec le surplus solaire${k ? ` (environ ${k} kWh)` : ""}. La batterie passe avant l'eau, rien n'est acheté au réseau pour elle.`,
      eauSun: (s, v) => `${s}, jusqu'à ${v} °C avec le surplus solaire. L'eau passe avant la batterie, rien n'est acheté au réseau pour elle.`,
      sunEnd: "Arrêt au plus tard au coucher du soleil.",
      sunCap: "Le routeur peut s'arrêter avant, à sa propre limite de température au soleil.",
      sunAt: (n) => `${n} au lever du soleil`,
      sunPlanned: (n, v) => `${n} prévue au lever du soleil, jusqu'à ${v}`,
      withSun: ", avec le surplus solaire",
      full: "Dernière charge complète",
      fullOn: (d, n) => `le ${d} (${n} j)`,
      fullNo: (n) => `pas vue depuis ${n} j`,
      fullUnknown: "inconnue",
      calibrating: "calibration en cours",
      care: "Charge complète d'entretien",
    },
    dev: {
      title: "Gros consommateurs",
      pick: (n) => `Choisissez jusqu'à ${n} appareils à afficher à côté de la maison.`,
      fixed: "Ces appareils sont choisis dans la configuration de la carte.",
      other: "Un autre appareil",
      choose: "Choisir une mesure de puissance",
      full: (n) => `Déjà ${n} appareils choisis`,
    },
    adv: { today: "Aujourd'hui", none: "Pas de conseil aujourd'hui.", sent: (d) => `Envoyé : ${d}`, unsent: "Pas envoyé en notification", received: "Conseils reçus", empty: "Aucun pour le moment.", report: "Bilan du mois dernier", noReport: "Pas encore de bilan." },
    editor: { devices: "Appareils à côté de la maison (4 au plus ; vide : choisis dans la carte)" },
  },
  en: {
    title: "SEE Energy",
    noSee: "SEE was not found in Home Assistant.",
    auto: "Automatic control",
    autoOn: "Automatic control on",
    autoOff: "Automatic control off",
    batCtl: "Battery control",
    rouCtl: "Router control",
    rouCtlOf: (n) => `Control of ${n}`,
    turnOff: (l) => `Turn off: ${l}?`,
    turnOn: (l) => `Turn back on: ${l}?`,
    confirm: "Confirm",
    cancel: "Cancel",
    back: "← SEE card",
    notLoaded: "This card is not loaded. Check that its integration is installed, then reload the page.",
    price: "Current price per kWh",
    none: "Unavailable",
    period: { peak: "peak", cheap: "off-peak", base: "single rate", dyn: "dynamic price" },
    colors: { bleu: "blue", blanc: "white", rouge: "red" },
    tempo: { today: "Today", tomorrow: "Tomorrow", until6: "Until 6:00", after6: "Then", expected: "expected", unknown: "not known yet" },
    plan: "Plan details",
    advice: "Advice of the day",
    batCard: "Battery card",
    rouCard: "Router card",
    instant: "Power now",
    addDev: "+ Devices",
    devs: "Devices",
    solar: "Solar",
    battery: "Battery",
    grid: "Grid",
    toGrid: "To the grid",
    house: "Home",
    charging: "charging",
    discharging: "discharging",
    idle: "idle",
    day: "Energy today",
    dayAria: "Energy received per half hour: solar, battery and grid",
    dayAria2: "Per half hour. Above zero: everything supplied by solar, battery and grid. Below zero: energy stored in the battery and exported to the grid. Line: home consumption.",
    legUp: "In:",
    legDown: "Out:",
    stored: "stored in the battery",
    injected: "exported to the grid",
    loading: "Loading…",
    noEnergy: "No measurement: choose the meters in Home Assistant's Energy dashboard.",
    dayErr: (m) => `Today's energy is unavailable. ${m}`,
    dayNone: "No measurement yet today.",
    legHome: "Home consumption",
    dayHome: (n) => `Home ${n} kWh`,
    daySum: (n) => `Since midnight: home ${n} kWh.`,
    dayIn: (s, b, g) => `In: solar ${s}, battery ${b}, grid ${g} kWh.`,
    dayOut: (x) => `Out: ${x} kWh.`,
    dayTap: "Tap a bar for details.",
    slot: (a, b, n) => `${a} to ${b}: home ${n} kWh.`,
    storage: "Storage",
    reserve: "Reserve",
    yes: "Yes",
    no: "No",
    min: "min",
    max: "max",
    minimum: "minimum",
    maximum: "maximum",
    level: "Wanted charge level",
    cPower: "Charge power",
    dPower: "Discharge power",
    order: (n, lo, hi, u) => `${n}: the minimum must be lower than the maximum, between ${lo} and ${hi} ${u}.`,
    batUnknown: "Batteries: power unavailable.",
    batCharge: (w) => `Batteries charging at ${w}.`,
    batDischarge: (w) => `Batteries discharging at ${w}.`,
    batIdle: "Batteries idle.",
    resOn: (p) => `Reserve of ${p} %, kept from day to day and topped up by the grid only off-peak.`,
    resOnBase: (p) => `Reserve of ${p} %, kept from day to day and recharged by the sun only: this contract has no off-peak hours.`,
    resOff: (p) => `No reserve: the minimum is the batteries' own, ${p} %.`,
    capOn: (p, h) => `Charging stops at ${p} %, back to 100 % at ${h}.`,
    capReached: (p, h) => `Maximum level of ${p} % reached: the surplus goes to the router or the grid. Back to 100 % at ${h}.`,
    capOff: "No charge limit.",
    guardOn: (w, c) => `Contract protected: above ${w} at the meter, the batteries help${c ? ", even off-peak" : ""}.`,
    guardUser: "The maximum meter power you set in Zendure is kept.",
    guardNone: "The batteries cannot protect the contract limit: subscribed power unknown, or Zendure local needs an update.",
    needZen: "Minimum powers need Zendure local 1.9.0 or later.",
    needCeil: "Levels and powers need a more recent version of Zendure local.",
    router: "Router",
    temp: "Temperature",
    tankAria: (x) => `Hot water: ${x}`,
    tempUnknown: "temperature unknown",
    routed: "Routed power",
    routedDay: "Energy routed today",
    now: "Right now",
    states: {
      locked: "Batteries first",
      routing: "Solar routing",
      shed: "Cut: the batteries were heating it",
      on_blocked: "Heating slot blocked",
      boost: "Off-peak heating",
      hot: "Tank hot",
      shifted: "Heating slot moved",
      shift_heat: "Moved heating running",
      hygiene: "Heating kept for hygiene",
      spare: "More sun than the batteries need",
      forced_heat: "Requested heating",
      forced_pause: "Heating paused: contract limit",
      forced_sun: "Requested heating, on solar surplus",
      forced_sun_wait: "Waiting for solar surplus",
      offline: "Offline",
      display_only: "Display only",
      autonomous: "Runs on its own",
    },
    nextOn: {
      heat: (a, b, c) => `Heating expected from ${a} to ${b}${c ? ` if the water is below ${c} °C` : ""}.`,
      sun: (a, b) => `No heating from ${a} to ${b}: the sun should be enough.`,
      hot: (a, b) => `No heating from ${a} to ${b}: the water is already hot.`,
      shifted: (a, b, c) => `Heating moved by SEE to ${a} – ${b}${c ? `, up to ${c} °C` : ""}.`,
    },
    al: {
      power: (k) => `The home is getting close to the ${k} kVA contract limit.`,
      batteries: "The batteries are not responding.",
      unit: (n) => `${n} is not responding.`,
      low: (n, a, b) => `${n} is at ${a} %, below its minimum of ${b} %.`,
      lowPlan: " The sun recharges it first, then the grid as soon as off-peak starts.",
      lowSun: " The sun recharges it first.",
      tariff: "The electricity price is not available.",
      router: (n) => `The router ${n} is not responding.`,
    },
    f: {
      bat: {
        title: "Charge the battery", noun: "Charge", what: "Wanted charge level", power: "Charge power", current: "Current level",
        already: (v) => `The battery is already at ${v} %: choose higher.`,
        off: "Turn automatic control and battery control back on to use it.", mute: "The batteries are not responding.",
      },
      eau: {
        title: "Heat the water", noun: "Heating", what: "Wanted temperature", power: "Heating power", current: "Current temperature",
        already: (v) => `The water is already at ${v} °C: choose higher.`,
        off: "Turn automatic control and router control back on to use it.", mute: "The water temperature is not known.",
      },
      voi: {
        title: "Charge the car", noun: "Car charge", what: "Wanted charge level", power: "Power at the plug", current: "Current level",
        already: (v) => `The car is already at ${v} %: choose higher.`,
        off: "", mute: "The car's charge tracker is not responding.", stop: "Stop the charge",
      },
      whichCar: "Car",
      unplugged: "The car is not marked as plugged in: check the cable.",
      noLevel: "Battery level unknown: only a full charge is possible.",
      carSun: (s, v, k) => `${s}, up to ${v} % with the solar surplus${k ? ` (about ${k} kWh)` : ""}. The car goes before the battery and the water.`,
      carHelp: (s, v, k) => `${s}, up to ${v} % with solar and the batteries${k ? ` (about ${k} kWh)` : ""}. The batteries help down to their minimum level, or to the reserve if it is on.`,
      carHelpWait: "After that, the car only takes the solar surplus, and stops when there is no more sun.",
      withHelp: ", with solar and the batteries",
      waitHelp: (n, v) => `${n} waiting for the sun or the batteries. It will start on its own, up to ${v}`,
      helped: "The batteries are helping right now.",
      carWait: "SEE sets the power to follow the sun and pauses when there is not enough. A cloud may cause a little power to be bought for a few minutes.",
      waitSun: (v) => `Waiting for sun: ${v}`,
      waiting: (n, v) => `${n} waiting for the solar surplus. It will start on its own, up to ${v}`,
      offline: "The router is not responding.",
      which: "Water heater",
      surplus: "Solar surplus right now",
      start: "Start",
      startTime: "Start time",
      now: "Now",
      cheap: "Off-peak",
      inH: (n) => `+${n} h`,
      go: "Starts right away",
      goAt: (h) => `Starts at ${h}`,
      batSum: (s, e, k, c) => `${s}, ends around ${e}. About ${k} kWh${c ? `, at most ${c} € if it all comes from the grid` : ""}.`,
      batSum0: (s, v) => `${s}, stops at ${v} %.`,
      eauSum: (s, v, c) => `${s}, stops as soon as the water reaches ${v} °C.${c ? ` At most ${c} € per hour if it all comes from the grid.` : ""}`,
      dear: "At least part of it runs outside off-peak hours, at the high price.",
      limit: "The contract limit may be reached: the power will be lowered if needed.",
      about: "The heating power is approximate.",
      fixed: (w) => `Heating power: that of the water heater${w ? ` (${w})` : ""}.`,
      at: (n, h) => `${n} at ${h}`,
      running: (v) => `Running: ${v}`,
      paused: (v) => `Paused: ${v}`,
      planned: (n, h, v) => `${n} planned at ${h}, up to ${v}`,
      active: (n, v) => `${n} running, up to ${v}`,
      held: (n, v) => `${n} paused: the home is close to the contract limit. It will resume on its own, up to ${v}`,
      withW: (w) => `, at ${w}.`,
      end: (e, c) => `Expected to end around ${e}${c ? `, about ${c} €` : ""}.`,
      stop: "Stop and return to automatic",
      last: (w, r) => `Last time, ${w}: ${r}.`,
      reasons: { done: "finished normally", cancelled: "cancelled", missed: "the start was missed", mute: "stopped, no measurement", thermostat: "stopped by the tank's thermostat", too_long: "stopped, took too long", no_sun: "stopped at sunset", not_taken: "stopped, the water heater no longer took the surplus", no_charge: "stopped, the car did not take the charge", cut: "stopped from the plug or the charge tracker" },
      source: "Energy",
      srcAll: "Solar and grid",
      srcSun: "Solar surplus only",
      srcHelp: "Solar and batteries",
      powerMax: "Maximum charging power",
      follows: (w) => `Heating power: it follows the surplus${w ? `, up to ${w}` : ""}.`,
      sunrise: "Starts at sunrise",
      batSun: (s, v, k) => `${s}, up to ${v} % with the solar surplus${k ? ` (about ${k} kWh)` : ""}. The battery goes before the water, nothing is bought from the grid for it.`,
      eauSun: (s, v) => `${s}, up to ${v} °C with the solar surplus. The water goes before the battery, nothing is bought from the grid for it.`,
      sunEnd: "Stops at sunset at the latest.",
      sunCap: "The router may stop earlier, at its own solar temperature limit.",
      sunAt: (n) => `${n} at sunrise`,
      sunPlanned: (n, v) => `${n} planned at sunrise, up to ${v}`,
      withSun: ", with the solar surplus",
      full: "Last full charge",
      fullOn: (d, n) => `on ${d} (${n} d)`,
      fullNo: (n) => `not seen for ${n} d`,
      fullUnknown: "unknown",
      calibrating: "calibrating",
      care: "Maintenance full charge",
    },
    dev: {
      title: "Large consumers",
      pick: (n) => `Choose up to ${n} devices to show next to the home.`,
      fixed: "These devices are set in the card configuration.",
      other: "Another device",
      choose: "Choose a power measurement",
      full: (n) => `${n} devices already chosen`,
    },
    adv: { today: "Today", none: "No advice today.", sent: (d) => `Sent: ${d}`, unsent: "Not sent as a notification", received: "Advice received", empty: "None so far.", report: "Last month's report", noReport: "No report yet." },
    editor: { devices: "Devices next to the home (4 at most; empty: chosen in the card)" },
  },
};

/* Entrées complètes (solaire, batterie, réseau) ; la maison a utilisé ce qui n'est ni mis en batterie ni injecté */
function eDay({ solar = 0, gin = 0, gout = 0, dis = 0, cha = 0 }) {
  return { solar, battery: dis, grid: gin, cha, gout, home: Math.max(0, solar + gin + dis - gout - cha) };
}

/* Graduations communes au-dessus et au-dessous de zéro : un kWh a la même hauteur des deux côtés */
function dayScale(up, down) {
  const total = Math.max(0.1, up) + down;
  const step = [0.05, 0.1, 0.25, 0.5, 1, 2, 5].find((x) => total / x <= (down ? 5 : 4)) || 10;
  const steps = (v) => Math.ceil(v / step - 1e-9);
  return { step, up: Math.max(1, steps(up)), down: steps(down) };
}

const I = {
  plan: "mdi:calendar-clock",
  conseil: "mdi:lightbulb-on-outline",
  batterie: "mdi:home-battery-outline",
  routeur: "mdi:water-boiler",
  fbat: "mdi:battery-charging-high",
  feau: "mdi:thermometer-chevron-up",
  fvoi: "mdi:car-electric",
};

const MAX_DEV = 4;
/* Chauffe-eau : bleu à 20 °C ou moins, jaune à 38, orange à 47, presque rouge à 55, rouge à 60 °C ou plus, en dégradé (bleu clair puis jaune pâle entre les deux, pour éviter le gris) */
const HEAT = [[20, [47, 125, 225]], [28, [125, 195, 238]], [33, [248, 232, 150]], [38, [250, 208, 50]], [47, [245, 140, 35]], [55, [226, 60, 40]], [60, [212, 32, 36]]];
const heat = (t) => {
  if (t === null) return "transparent";
  const x = Math.min(60, Math.max(20, t));
  const n = Math.max(1, HEAT.findIndex((h) => x <= h[0]));
  const [[ta, a], [tb, b]] = [HEAT[n - 1], HEAT[n]];
  return `rgb(${a.map((v, i) => Math.round(v + ((b[i] - v) * (x - ta)) / (tb - ta))).join(",")})`;
};
const tank = (v, aria) => `<svg width="76" height="126" viewBox="0 0 76 126" role="img" aria-label="${esc(aria)}"><g fill="none" stroke="var(--secondary-text-color)" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="2" y="2" width="72" height="100" rx="13"/><path d="M14 102 V109 H62 V102 M26 109 V114 M50 109 V114 M22 114 H30 V118 H22 Z M46 114 H54 V118 H46 Z M26 118 V124 M50 118 V124"/></g><rect x="6" y="6" width="64" height="92" rx="9" fill="${heat(v)}"/><circle cx="38" cy="52" r="26" fill="var(--card-background-color,#fff)" stroke="var(--secondary-text-color)" stroke-width="2"/><text x="38" y="58" text-anchor="middle" style="font-size:17px;font-weight:500">${v === null ? "—" : `${nf(v)} °C`}</text></svg>`;

/* Forçages demandés par la personne : départ, niveau ou température, puissance */
const FORCE = {
  bat: { kind: "battery", u: "%", picks: [60, 70, 80, 90, 100], lo: 10, hi: 100 },
  eau: { kind: "water", u: "°C", picks: [45, 50, 55, 60, 65], lo: 30, hi: 65 },
  voi: { kind: "car", u: "%", picks: [60, 70, 80, 90, 100], lo: 10, hi: 100 },
};
const FORCE_MIN_W = 300;
/* Case → entité de SEE */
const FIELDS = { ln: "reserve_soc", lx: "level_max", cn: "charge_power_min", cx: "charge_power_max", dn: "discharge_power_min", dx: "discharge_power_max" };

const CSS = `
:host{display:block}*{box-sizing:border-box}[hidden]{display:none!important}
ha-card{overflow:hidden;font-size:14px;line-height:1.5;color:var(--primary-text-color)}
button{font:inherit;color:inherit;background:none;cursor:pointer}
button:focus-visible,input:focus-visible{outline:2px solid var(--primary-color);outline-offset:2px}
.sec{padding:14px 16px;border-bottom:1px solid var(--divider-color)}.sec:last-child{border-bottom:0}
.two{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.15fr);gap:16px}.mid{align-items:center}
.row{display:flex;align-items:center;justify-content:space-between;gap:10px;min-height:36px}.wrap{flex-wrap:wrap}
.t{font-size:18px;font-weight:500}.st{font-size:16px;font-weight:500}.mut{color:var(--secondary-text-color)}.sm{font-size:13px}
.val{font-weight:500;white-space:nowrap}
.sw{width:44px;height:24px;border-radius:12px;border:0;padding:0;background:var(--disabled-text-color,#9aa0a6);position:relative;flex:none}
.sw::before{content:"";position:absolute;inset:-10px -4px}
.sw i{position:absolute;top:2px;left:2px;width:20px;height:20px;border-radius:50%;background:#fff;transition:left .15s}
.sw[aria-checked=true]{background:${COL.battery}}.sw[aria-checked=true] i{left:22px}.sw:disabled{opacity:.45;cursor:default}
.accs{display:grid;grid-template-columns:1fr 1fr;gap:10px}.acc.sun{border-color:${COL.solar};background:color-mix(in srgb,${COL.solar} 14%,transparent)}
.pick{display:flex;flex-wrap:wrap;gap:8px;margin:8px 0 12px}.pick button,.go{border:1px solid var(--divider-color);border-radius:8px;padding:8px 14px;min-height:44px}.pick button[aria-checked=true]{border-color:${COL.battery};background:color-mix(in srgb,${COL.battery} 18%,transparent);font-weight:500}.pick input{font:inherit;font-size:16px;color:inherit;background:transparent;border:1px solid var(--divider-color);border-radius:8px;padding:6px 10px;min-height:44px}.pick button:disabled,.go:disabled{opacity:.45;cursor:default}.sl{display:flex;align-items:center;gap:12px;min-height:44px}.sl input{flex:1;min-width:0;height:32px;accent-color:${COL.battery}}.sl b{min-width:68px;text-align:right}.go{width:100%;margin-top:12px;background:${COL.battery};color:#fff;border:0;font-weight:500}
.acc{display:flex;flex-direction:column;align-items:center;justify-content:center;gap:4px;min-width:98px;min-height:72px;font-size:13px;padding:8px;border:1px solid var(--divider-color);border-radius:10px}
.acc:hover{background:color-mix(in srgb,var(--primary-text-color) 5%,transparent)}
.al{display:flex;gap:10px;align-items:center;padding:12px 16px;border-bottom:1px solid var(--divider-color);background:color-mix(in srgb,var(--error-color,#db4437) 16%,transparent)}
.al ha-icon{color:var(--error-color,#db4437);flex:none}
.pan{background:color-mix(in srgb,var(--primary-text-color) 6%,transparent);border-radius:8px;padding:10px 12px;margin-top:10px;font-size:13px}
.pan .b{display:flex;gap:8px;margin-top:8px}.pan .b button{border:1px solid var(--divider-color);border-radius:8px;padding:8px 14px;min-height:40px}
.line{display:flex;gap:20px;flex-wrap:wrap}.side{display:flex;flex-direction:column;align-items:center;gap:12px;flex:0 0 148px}.side .acc,.btns{width:148px}.side.rt{align-items:flex-start}.main{flex:1 1 240px;min-width:0}
.lvl{display:flex;align-items:center;gap:10px}.big{font-size:22px;font-weight:500;white-space:nowrap}
.btns{display:flex;flex-direction:column;gap:8px;align-items:stretch}.res{display:flex;align-items:center;justify-content:space-between;gap:8px;min-height:40px}
.g{display:grid;grid-template-columns:minmax(0,1fr) 72px 72px 18px;gap:8px;align-items:center;margin-top:8px}.c{text-align:center}
.num{width:100%;height:40px;text-align:right;font:inherit;font-size:16px;color:inherit;background:transparent;border:1px solid var(--divider-color);border-radius:8px;padding:6px 8px}
.num:disabled{color:var(--secondary-text-color);background:color-mix(in srgb,var(--primary-text-color) 6%,transparent)}.num.bad{border-color:var(--error-color,#d93025)}
.err{color:var(--error-color,#d93025)}
.add{border:1px solid var(--divider-color);border-radius:8px;padding:6px 10px;min-height:40px;font-size:13px}.ck{display:flex;align-items:center;gap:10px;width:100%;min-height:44px;border:0;border-bottom:1px solid var(--divider-color);padding:4px 0;text-align:left}.ck span{flex:1}.ck:disabled{opacity:.45;cursor:default}.ck[aria-checked=true] ha-icon{color:${COL.battery}}select{font:inherit;font-size:16px;width:100%;min-height:44px;color:inherit;background:var(--card-background-color,#fff);border:1px solid var(--divider-color);border-radius:8px;padding:6px 8px;margin-top:6px}
.tpl{display:flex;flex-wrap:wrap;gap:4px 16px;align-items:center;margin-top:4px}.tp i{display:inline-block;width:11px;height:11px;border-radius:50%;border:1px solid var(--secondary-text-color);vertical-align:-1px;margin-right:4px}.tp b{font-weight:500}.nw{white-space:normal;text-align:right}
.leg{display:flex;gap:12px;flex-wrap:wrap;font-size:12px}.sq{display:inline-block;width:9px;height:9px;margin-right:5px;border:1px solid var(--c);border-radius:2px;background:color-mix(in srgb,var(--c) 55%,transparent)}.hl{display:inline-block;width:16px;height:2px;margin-right:5px;vertical-align:middle;background:var(--primary-text-color)}.ro{font-size:12px;min-height:36px;margin-top:4px;white-space:pre-line}.ro.x{min-height:54px}
svg{display:block}svg text{fill:var(--primary-text-color)}svg .s{fill:var(--secondary-text-color)}
.fl{stroke-width:1.5;opacity:.6}.fl.off{opacity:.25}.arr{display:none}@media(prefers-reduced-motion:reduce){.arr{display:inline}.sw i{transition:none}}
.slim .two{grid-template-columns:minmax(0,1fr)}.slim .side{flex:1 1 100%;flex-direction:row;justify-content:space-between;align-items:center}.slim .side.rt{align-items:center}.slim #flx{max-width:380px;margin:0 auto}.slim .accs .acc{flex:1}
.ov{position:fixed;inset:0;background:rgba(0,0,0,.5);z-index:8}
.dg{--ht:calc(var(--header-height,56px) + var(--safe-area-inset-top,env(safe-area-inset-top,0px)) + 8px);--hb:calc(var(--safe-area-inset-bottom,env(safe-area-inset-bottom,0px)) + 12px);position:fixed;z-index:9;left:0;right:0;top:var(--ht);bottom:var(--hb);margin:auto;height:fit-content;width:min(600px,calc(100vw - 16px));max-height:calc(100dvh - var(--ht) - var(--hb));display:flex;flex-direction:column;overflow:hidden;border-radius:14px;background:var(--card-background-color,#fff);color:var(--primary-text-color);font-size:14px;line-height:1.5;box-shadow:0 10px 40px rgba(0,0,0,.35)}
.dh{flex:none;display:flex;align-items:center;gap:12px;padding:8px 12px;background:var(--card-background-color,#fff);border-bottom:1px solid var(--divider-color);font-size:16px;font-weight:500}
.dh button{border:1px solid var(--divider-color);border-radius:8px;padding:8px 12px;min-height:40px;font-size:14px;white-space:nowrap}
.df{display:none;flex:none;padding:8px 12px;border-top:1px solid var(--divider-color)}.df button{width:100%;min-height:48px;border:1px solid var(--divider-color);border-radius:10px;font-size:16px;font-weight:500}
/* Touche Retour : flèche à gauche et bleu quand elle est utilisable, dans toutes les fenêtres (charte) */
.dh .bk,.df .bk{background:#1a73e8;border-color:#1a73e8;color:#fff;font-weight:500}.dh .bk:active,.df .bk:active{background:#1257b0;border-color:#1257b0}@media(hover:hover){.dh .bk:hover,.df .bk:hover{background:#1257b0;border-color:#1257b0}}
@media (max-width:600px){.dh button{display:none}.dh{min-height:48px}.df{display:block}}
.db{padding:8px;overflow:auto;overscroll-behavior:contain;-webkit-overflow-scrolling:touch}.txt{padding:8px 10px 14px}.li{padding:8px 0;border-bottom:1px solid var(--divider-color)}.h{font-weight:500;margin-top:14px}
`;

class ChefOrchestreEnergieCard extends HTMLElement {
  static getConfigElement() {
    return document.createElement("chef-orchestre-energie-card-editor");
  }
  static getStubConfig() {
    return {};
  }
  setConfig(config) {
    this._config = { ...(config || {}) };
    if (this._built) {
      this._sig = null;
      this._watch();
      this._update();
    }
  }
  getCardSize() {
    return 14;
  }
  getGridOptions() {
    return { columns: 12, min_columns: 6, rows: "auto" };
  }
  /* Largeur suivie ici, pas en CSS (« container-type ») : dans Safari, ce réglage remet le défilement à zéro
     quand un dessin change (bugs.webkit.org 308027) */
  _fit() {
    const box = this.shadowRoot?.querySelector(".box");
    if (!box) return;
    const set = (w) => w > 0 && box.classList.toggle("slim", w < 540);
    set(box.clientWidth);
    this._ro?.disconnect();
    this._ro = new ResizeObserver(([x]) => set(x.contentRect.width));
    this._ro.observe(box);
  }
  connectedCallback() {
    this._fit();
    this._timer = setInterval(() => this._loadEnergy(), 300000);
    if (this._hass && this._built) this._loadEnergy();
    this._animate();
  }
  disconnectedCallback() {
    this._ro?.disconnect();
    clearInterval(this._timer);
    cancelAnimationFrame(this._raf);
    this._close();
  }
  get _t() {
    return ENERGY_I18N[this._lang] || ENERGY_I18N.en;
  }
  set hass(h) {
    this._hass = h;
    if (this._pop) this._pop.hass = h;
    LOC = h.locale?.language || h.language || "en";
    const lang = LOC.slice(0, 2);
    if (!this._built || lang !== this._lang) {
      this._lang = lang;
      this._build();
      this._sig = this._reg = null;
    }
    if (h.entities !== this._reg) {
      this._reg = h.entities;
      this._find();
      this._sig = null;
    }
    const sig = this._ids.map((id) => h.states[id]?.last_updated).join();
    if (sig === this._sig) return;
    this._sig = sig;
    this._update();
  }

  /* ------------------------------------------------------------ entités */
  _s(id) {
    return id ? this._hass.states[id] : undefined;
  }
  _ok(id) {
    const s = this._s(id);
    return !!s && !BAD.has(s.state);
  }
  _n(id) {
    return num(this._s(id)?.state);
  }
  _p(id) {
    const v = this._n(id);
    return v === null ? null : this._s(id).attributes.unit_of_measurement === "kW" ? v * 1000 : v;
  }
  get _a() {
    return this._s(this._see.night_plan)?.attributes || {};
  }
  _dev(platform, device) {
    const m = {};
    for (const e of this._all) if (e.platform === platform && e.device_id === device && e.translation_key) m[e.translation_key] ??= e.entity_id;
    return m;
  }
  _find() {
    this._all = Object.values(this._hass.entities || {});
    this._see = {};
    this._routSw = [];
    this._fullIds = [];
    for (const e of this._all) {
      if (e.platform !== SEE || !e.translation_key) continue;
      if (e.translation_key === "router_control") this._routSw.push(e.entity_id);
      if (e.translation_key === "full_charge_days") this._fullIds.push(e.entity_id);
      this._see[e.translation_key] ??= e.entity_id;
    }
    const a = this._s(this._see.auto_control)?.attributes || {};
    let ids = a.battery_device_ids;
    if (!Array.isArray(ids) || !ids.length) ids = [...new Set(this._all.filter((e) => e.platform === ZEN && e.translation_key === "electric_level").map((e) => e.device_id))];
    this._main = ids.includes(a.controlled_device_id) ? a.controlled_device_id : ids[0];
    this._zen = this._dev(ZEN, this._main);
    const units = ids.filter((d) => d !== this._main);
    this._units = (units.length ? units : [this._main]).filter(Boolean).map((d) => ({ name: this._name(d), ...this._dev(ZEN, d) }));
    this._routers = (this._a.routers || []).map((r) => ({ id: r.device_id, name: r.name, ...this._dev(ROU, r.device_id) }));
    this._watch();
  }
  _name(d) {
    const x = this._hass.devices?.[d];
    return x?.name_by_user || x?.name || this._t.battery;
  }
  _watch() {
    const s = this._see;
    if (!s) return;
    this._ids = [
      s.auto_control, s.battery_control, s.night_plan, s.power_alert, s.reserve, s.full_charge, s.board_power, ...Object.values(FIELDS).map((k) => s[k]),
      ...this._fullIds, ...this._routSw, this._a.tariff_entity,
      this._zen.electric_level, this._zen.battery_power, this._zen.charge_power_limit,
      ...this._units.flatMap((u) => [u.electric_level, u.min_soc]),
      ...this._routers.flatMap((r) => [r.routed_power, r.routed_energy_today]),
      ...(this._src ? [...this._src.gridW, ...this._src.solarW] : []),
      ...this._devList().map((d) => d.id),
    ].filter(Boolean);
  }

  /* ------------------------------------------------------------ énergie du jour */
  async _loadEnergy() {
    if (!this._hass || this._busy) return;
    this._busy = true;
    try {
      if (!this._src) {
        const prefs = await this._hass.callWS({ type: "energy/get_prefs" }).catch(() => ({}));
        const list = prefs.energy_sources || [];
        const pick = (type, key) => list.filter((x) => x.type === type).map((x) => x[key]).filter(Boolean);
        this._src = {
          solar: pick("solar", "stat_energy_from"), gin: pick("grid", "stat_energy_from"), gout: pick("grid", "stat_energy_to"),
          dis: pick("battery", "stat_energy_from"), cha: pick("battery", "stat_energy_to"),
          gridW: pick("grid", "stat_rate"), solarW: pick("solar", "stat_rate"),
          devs: (prefs.device_consumption || []).filter((x) => x.stat_rate).map((x) => ({ id: x.stat_rate, name: (x.name || "").trim() || this._label(x.stat_rate) })),
        };
        this._watch();
        this._sig = null;
        this._update();
      }
      const src = this._src;
      const day = new Date();
      day.setHours(0, 0, 0, 0);
      const kinds = ["solar", "gin", "gout", "dis", "cha"];
      if (!kinds.some((k) => src[k].length)) {
        this._src = null; // relu au prochain passage, si le tableau Énergie est rempli entre-temps
        this.$("ro").textContent = this._t.noEnergy;
        return;
      }
      const stats = await this._hass.callWS({
        type: "recorder/statistics_during_period", start_time: day.toISOString(), period: "5minute",
        statistic_ids: kinds.flatMap((k) => src[k]), types: ["change"], units: { energy: "kWh" },
      });
      const five = {};
      for (const k of kinds)
        for (const id of src[k])
          for (const r of stats[id] || []) {
            const at = typeof r.start === "number" ? r.start : Date.parse(r.start);
            (five[at] ??= {})[k] = (five[at][k] || 0) + Math.max(0, r.change || 0);
          }
      const slots = Array.from({ length: 48 }, () => null);
      for (const [at, v] of Object.entries(five)) {
        const d = new Date(Number(at));
        const o = (slots[d.getHours() * 2 + (d.getMinutes() >= 30 ? 1 : 0)] ??= eDay({}));
        for (const [k, x] of Object.entries(eDay(v))) o[k] += x;
      }
      this._slots = slots;
      this._chart();
    } catch (e) {
      this._slots = null;
      this.$("ch").innerHTML = "";
      this.$("ro").textContent = this._t.dayErr(e?.message || "");
    } finally {
      this._busy = false;
    }
  }

  /* ------------------------------------------------------------ structure */
  $(id) {
    return this.shadowRoot.getElementById(id);
  }
  _build() {
    const t = this._t;
    const again = this._built;
    this._built = true;
    if (again) {
      this._close();
      Object.keys(this).filter((k) => k.startsWith("_h_")).forEach((k) => delete this[k]);
    } else this.attachShadow({ mode: "open" });
    const acc = (k, l) => `<button class="acc" aria-haspopup="dialog" data-pop="${k}"><ha-icon icon="${I[k]}"></ha-icon>${l}</button>`;
    const sw = (id, l) => `<button class="sw" role="switch" id="${id}" aria-checked="false" aria-label="${l}"><i></i></button>`;
    const f = (l, k, u, step) => `<div class="g"><span>${l}</span>${["n", "x"].map((m) => `<input class="num" type="number" inputmode="numeric" id="${k}${m}" min="0" step="${step}" aria-label="${l}, ${m === "n" ? t.minimum : t.maximum}">`).join("")}<span>${u}</span></div>`;
    this.shadowRoot.innerHTML = `<style>${CSS}</style><ha-card><div class="box">
<div id="al" role="alert"></div>
<div class="sec"><div class="row wrap"><span class="t">${t.title}</span><span class="row"><span id="autol"></span>${sw("auto", t.auto)}</span></div>
<div class="row"><span class="mut">${t.price}<span id="per"></span></span><span class="val t" id="prix"></span></div><div id="tempo"></div></div>
<div class="sec"><div class="two mid"><div class="accs">${acc("plan", t.plan)}${acc("conseil", t.advice)}${Object.keys(FORCE).map((k) => `<button class="acc" id="b-${k}" aria-haspopup="dialog" data-pop="f${k}"><ha-icon icon="${I[`f${k}`]}"></ha-icon><span id="t-${k}"></span></button>`).join("")}</div>
<div><div class="row"><span>${t.batCtl}</span>${sw("bat", t.batCtl)}</div><div id="rsw"></div></div></div>
<div class="pan" id="conf" hidden><span id="conft" aria-live="polite"></span><div class="b"><button id="cy">${t.confirm}</button><button id="cn0">${t.cancel}</button></div></div></div>
<div class="sec"><div class="two"><div><div class="row"><span class="st">${t.instant}</span><button class="add" aria-haspopup="dialog" data-pop="conso">${t.addDev}</button></div>
<svg id="flx" viewBox="0 0 345 306" width="100%" role="img">
<g fill="none"><path id="f-s" class="fl" d="M150 66 V118" stroke="${COL.solar}"/><path id="f-r" class="fl" d="M66 152 H116" stroke="${COL.grid}"/><path id="f-b" class="fl" d="M150 238 V186" stroke="${COL.battery}"/></g>
<g class="arr"><path id="a-s" d="M-6 -6 L7 0 L-6 6 Z" fill="${COL.solar}"/><path id="a-r" d="M-6 -6 L7 0 L-6 6 Z" fill="${COL.grid}"/><path id="a-b" d="M-6 -6 L7 0 L-6 6 Z" fill="${COL.battery}"/></g>
<g fill="var(--card-background-color,#fff)" stroke-width="2.5"><circle cx="150" cy="38" r="28" stroke="${COL.solar}"/><circle cx="38" cy="152" r="28" stroke="${COL.grid}"/><circle cx="150" cy="266" r="28" stroke="${COL.battery}"/><circle cx="150" cy="152" r="34" stroke="var(--secondary-text-color)"/></g>
<g text-anchor="middle" style="font-size:13px;font-weight:500"><text id="w-s" x="150" y="43"></text><text id="w-r" x="38" y="157"></text><text id="w-b" x="150" y="271"></text><text id="w-m" x="150" y="164"></text></g>
<g style="font-size:12px"><text class="s" x="184" y="34">${t.solar}</text><text class="s" id="l-r" x="38" y="196" text-anchor="middle">${t.grid}</text><text class="s" x="184" y="264">${t.battery}</text><text class="s" id="l-b" x="184" y="279"></text><text class="s" x="150" y="146" text-anchor="middle">${t.house}</text></g><g id="dev"></g><g id="dots"></g></svg></div>
<div><div class="row" style="min-height:0"><span class="st">${t.day}</span><span class="val" id="tot"></span></div><svg id="ch" viewBox="0 0 320 190" width="100%" role="img" aria-label="${t.dayAria}"></svg>
<div class="leg mut"><span id="lu" hidden>${t.legUp}</span><span>${dayMark("solar")}${t.solar}</span><span>${dayMark("battery")}${t.battery}</span><span>${dayMark("grid")}${t.grid}</span></div><div class="leg mut" id="ld" hidden></div><div class="leg mut" id="lh" hidden><span><i class="hl"></i>${t.legHome}</span></div>
<div class="ro" id="ro" aria-live="polite">${t.loading}</div></div></div></div>
<div class="sec"><div class="st" style="margin-bottom:8px">${t.storage}</div><div class="line"><div class="side"><div class="lvl">
<svg width="74" height="84" viewBox="0 0 74 84" aria-hidden="true"><rect x="15" y="1" width="16" height="7" rx="2" fill="var(--secondary-text-color)"/><rect x="2" y="8" width="42" height="74" rx="6" fill="none" stroke="var(--secondary-text-color)" stroke-width="2"/><rect id="lv" x="6" width="34" rx="3" fill="${COL.battery}"/><g stroke="var(--primary-text-color)" stroke-width="2"><line id="mx" x1="4" x2="48"/><line id="mn" x1="4" x2="48"/></g><g style="font-size:11px"><text class="s" id="tx" x="50">${t.max}</text><text class="s" id="tn" x="50">${t.min}</text></g></svg><span class="big" id="lvt"></span></div>
<div class="btns">${acc("batterie", t.batCard)}<div class="res"><span>${t.reserve}</span>${sw("rsv", t.reserve)}<span id="rm"></span></div></div></div>
<div class="main"><div class="g mut sm" style="margin:0"><span></span><span class="c">${t.min}</span><span class="c">${t.max}</span><span></span></div>
${f(t.level, "l", "%", 1)}${f(t.cPower, "c", "W", 50)}${f(t.dPower, "d", "W", 50)}
<div class="sm err" id="ser" role="alert" style="margin-top:8px"></div><div class="sm" id="rt" style="margin-top:12px"></div><div class="sm mut" id="sum" aria-live="polite" style="margin-top:6px"></div></div></div></div>
<div id="rou"></div></div></ha-card><div id="pop"></div>`;
    this._fit();
    this._fl = {};
    this._f ??= { bat: { begin: "now", v: 80, p: null }, eau: { begin: "now", v: 55, p: null }, voi: { begin: "now", v: 80, p: null } };
    this._draft = {};
    this.shadowRoot.querySelectorAll(".num").forEach((el) => {
      el.addEventListener("input", () => {
        this._draft[el.id] = el.value === "" ? null : Number(el.value);
        this._srvErr = "";
        this._settings();
      });
      el.addEventListener("change", () => this._save(el.id));
    });
    if (!again) {
      const r = this.shadowRoot;
      r.addEventListener("click", (e) => this._click(e));
      r.addEventListener("input", (e) => this._slide(e));
      r.addEventListener("change", (e) => {
        const d = e.target.dataset;
        if (d?.other !== undefined && e.target.value) this._pickDev(e.target.value);
        if (d?.care !== undefined) this._call("select", "select_option", { entity_id: this._see.full_charge, option: e.target.value }).catch(() => {});
      });
      this._loadEnergy();
    } else if (this._slots) this._chart();
  }
  _call(domain, service, data) {
    return Promise.resolve(this._hass.callService(domain, service, data));
  }

  /* ------------------------------------------------------------ mise à jour */
  _update() {
    if (!this._see) return;
    const t = this._t;
    const a = this._a;
    if ((a.routers || []).length !== this._routers.length) this._find();
    const auto = this._s(this._see.auto_control);
    const on = auto?.state === "on";
    const set = (el, v, dis) => {
      el.setAttribute("aria-checked", String(v));
      el.disabled = !!dis;
    };
    set(this.$("auto"), on, !this._ok(this._see.auto_control));
    this.$("autol").textContent = on ? t.autoOn : t.autoOff;
    const bat = this._s(this._see.battery_control);
    set(this.$("bat"), on && bat?.state === "on", !on || !bat);
    const many = this._routSw.length > 1;
    this._html("rsw", this._routSw.map((id) => {
      const s = this._s(id);
      const label = many ? t.rouCtlOf(this._routers.find((x) => x.id === s?.attributes?.device_id)?.name || t.router) : t.rouCtl;
      return `<div class="row"><span>${esc(label)}</span><button class="sw" role="switch" data-sw="${esc(id)}" data-l="${esc(label)}" aria-label="${esc(label)}" aria-checked="${on && s?.state === "on"}" ${on && this._ok(id) ? "" : "disabled"}><i></i></button></div>`;
    }).join(""));

    this._priceLine();
    this._flows();
    const soc = this._n(this._zen.electric_level);
    this.$("lvt").textContent = soc === null ? "—" : `${nf(soc)} %`;
    this.$("lv").setAttribute("y", 78 - (soc || 0) * 0.66);
    this.$("lv").setAttribute("height", (soc || 0) * 0.66);
    this._minSoc = num(a.user_min_soc) ?? Math.max(0, ...this._units.map((u) => this._n(u.min_soc) || 0));
    this._settings();

    this._html("rou", this._routers.map((r) => {
      const x = (a.routers || []).find((y) => y.device_id === r.id) || {};
      const deg = num(x.temperature);
      const name = this._routers.length > 1 ? esc(r.name) : t.router;
      const open = `<button class="acc" aria-haspopup="dialog" data-pop="routeur" data-id="${esc(r.id)}"><ha-icon icon="${I.routeur}"></ha-icon>${t.rouCard}</button>`;
      const water = (x.usage || "water_heater") === "water_heater";
      const row = (l, v) => `<div class="row"><span>${l}</span><span class="val">${v}</span></div>`;
      const next = this._nextOn(x);
      return `<div class="sec">${water ? `<div class="st" style="margin-bottom:8px">${name}</div>` : ""}<div class="line">${water ? `<div class="side">${tank(deg, t.tankAria(deg === null ? t.tempUnknown : `${nf(deg)} °C`))}${open}</div>` : `<div class="side rt"><div class="st">${name}</div>${open}</div>`}
<div class="main">${water || deg === null ? "" : row(t.temp, `${nf(deg)} °C`)}${row(t.routed, W(this._p(r.routed_power)))}${row(t.routedDay, Wh(this._n(r.routed_energy_today)))}${t.states[x.state] ? `<div class="row"><span>${t.now}</span><span class="val nw">${t.states[x.state]}</span></div>` : ""}${next ? `<div class="sm mut">${esc(next)}</div>` : ""}</div></div></div>`;
    }).join(""));
    this._force(a, on);
    this._alerts(a);
  }
  _html(id, h) {
    if (this[`_h_${id}`] === h) return;
    this[`_h_${id}`] = h;
    this.$(id).innerHTML = h;
  }
  /* Prochaine plage de chauffe du routeur et ce que SEE en fera */
  _nextOn(x) {
    const n = x.next_on;
    const say = this._t.nextOn[n && (n.shifted ? "shifted" : n.outlook)];
    return say && x.piloted && x.online ? say(this._hm(n.start), this._hm(n.end), n.t_below != null ? nf(n.t_below) : "") : "";
  }

  /* ------------------------------------------------------------ prix : heures creuses, Tempo, Base, prix dynamique */
  _tariff() {
    return this._s(this._a.tariff_entity);
  }
  _priceLine() {
    const t = this._t;
    const st = this._tariff();
    const a = st?.attributes || {};
    const price = num(st?.state);
    const color = t.colors[a.couleur_tempo];
    const kind = a.type_offre === "base" ? "base" : a.type_offre === "dynamique" ? "dyn" : a.heures_creuses ? "cheap" : "peak";
    const label = (this._lang === "fr" ? a.periode_libelle : t.period[kind]) || "";
    this.$("prix").textContent = price === null ? t.none : `${nf(price, 4)} €`;
    this.$("per").textContent = label ? ` · ${label.toLowerCase()}${color ? ` (${color})` : ""}` : "";
    this._html("tempo", a.type_offre === "tempo" || "tempo_aujourdhui" in a ? this._tempo(a) : "");
  }
  /* Le jour Tempo va de 6 h à 6 h : avant 6 h, la couleur en cours est encore celle de la veille */
  _tempo(a) {
    const t = this._t.tempo;
    const early = new Date().getHours() < 6;
    const d = new Date(Date.now() - (early ? 86400000 : 0));
    d.setDate(d.getDate() + 1);
    const next = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
    const guess = (a.tempo_previsions || []).find((x) => x.date === next)?.couleur;
    const chip = (l, c, sure) => {
      const n = this._t.colors[c];
      return `<span class="tp">${l} ${n ? `<i style="background:${TEMPO[c]}"></i><b>${n}</b>${sure ? "" : ` (${t.expected})`}` : t.unknown}</span>`;
    };
    return `<div class="tpl sm"><span class="mut">Tempo</span>${chip(early ? t.until6 : t.today, a.tempo_aujourdhui || a.couleur_tempo, true)}${chip(early ? t.after6 : t.tomorrow, a.tempo_demain || guess, !!a.tempo_demain)}</div>`;
  }
  /* Prix à une heure donnée ; null au-delà des prix connus */
  _price(at) {
    const st = this._tariff();
    const list = st?.attributes?.previsions || [];
    if (!list.length) return num(st?.state);
    return num(list.find((x) => Date.parse(x.debut) <= at && at < Date.parse(x.fin))?.prix);
  }
  /* Vrai s'il existe des heures creuses dans ce contrat */
  _hasCheap() {
    const a = this._tariff()?.attributes || {};
    return !!a.heures_creuses || (a.previsions || []).some((x) => x.heures_creuses);
  }
  /* Prochaines heures creuses, ou null si on y est déjà ou s'il n'y en a pas */
  _cheap() {
    const a = this._tariff()?.attributes || {};
    const n = (a.previsions || []).find((x) => x.heures_creuses && Date.parse(x.debut) > Date.now());
    return a.heures_creuses || !n ? null : Date.parse(n.debut);
  }

  /* ------------------------------------------------------------ forçages : SEE tient l'heure et l'arrêt, la carte montre */
  _force(a, on) {
    const t = this._t.f;
    const F = this._f;
    const heaters = a.heaters || [];
    const h = heaters.find((x) => x.device_id === F.eau.dev) || heaters[0];
    const x = h && (a.routers || []).find((y) => y.device_id === h.device_id);
    const r = h && this._routers.find((y) => y.id === h.device_id);
    const soc = this._n(this._zen.electric_level);
    const st = a.storage || {};
    const floor = Math.max(this._minSoc ?? 5, st.reserve_on ? st.reserve_soc ?? 0 : 0);
    /* Surplus : solaire moins la maison, sans compter ce qui va déjà dans l'eau */
    const sun = this._sw == null || this._hw == null ? 0 : Math.max(0, this._sw - Math.max(0, this._hw - (r ? this._p(r.routed_power) || 0 : 0)));
    this._sun = sun;
    const cap = num(this._s(this._zen.charge_power_limit)?.attributes?.max);
    Object.assign(F.bat, {
      now: soc, top: cap ?? 2400, adj: a.ceilings_available !== false && cap !== null, hi: num(st.force_level_max) ?? 100,
      why: !on || this._s(this._see.battery_control)?.state !== "on" ? t.bat.off : soc === null ? t.bat.mute : "",
    });
    Object.assign(F.eau, {
      dev: h?.device_id, now: num(h?.temperature), top: num(h?.power_w), adj: !!h?.power_adjustable && num(h?.power_w) > FORCE_MIN_W, hi: FORCE.eau.hi,
      why: !h?.controlled ? t.eau.off : x?.online === false ? t.offline : num(h.temperature) === null ? t.eau.mute : "",
    });
    F.bat.v = Math.min(F.bat.v, F.bat.hi);
    /* Batteries d'abord : elles prennent déjà le surplus, le choix ne sert qu'avec « routeur d'abord » */
    F.bat.src = a.router_priority === "router_first" && !!a.routers?.length;
    F.eau.src = true;
    if (!F.bat.src) F.bat.sol = false;
    this._carForce(a, F.voi, sun);
    for (const k of Object.keys(FORCE)) {
      const run = (F[k].run = a.forcing?.[FORCE[k].kind] || null);
      const goal = run && `${nf(run.target)} ${FORCE[k].u}`;
      this.$(`t-${k}`).textContent = !run ? t[k].title : this._dawn(run) ? t.sunAt(t[k].noun) : !run.running ? t.at(t[k].noun, this._hm(run.at)) : run.paused ? (k === "voi" && run.solar && !run.help ? t.waitSun : t.paused)(goal) : t.running(goal);
    }
    this.$("b-eau").hidden = !heaters.length;
    this.$("b-bat").classList.toggle("sun", !!F.bat.run);
    this.$("b-eau").classList.toggle("sun", !!F.eau.run || (!F.eau.why && !x?.target_reached && sun >= 500 && soc > floor));
    this.$("b-voi").hidden = !(a.cars || []).length;
    this.$("b-voi").style.gridColumn = heaters.length ? "1/-1" : "";
    this.$("b-voi").classList.toggle("sun", !!F.voi.run);
    /* Fenêtre ouverte : refaite seulement quand le forçage commence, change ou finit */
    if (FORCE[this._kind?.slice(1)] && this._kind[0] === "f") {
      const k = this._kind.slice(1);
      if (this._runKey(k) !== this._shown) this._drawForce(k);
      else this._sum(k);
    }
  }
  /* Voiture du suivi de recharge VE ; puissances à la prise */
  _carForce(a, f, sun) {
    const t = this._t.f;
    const cars = a.cars || [];
    const run = a.forcing?.car;
    const c = cars.find((x) => x.entity_id === (f.dev || run?.device_id)) || cars[0];
    const powers = (c?.powers || []).map(Number).filter((x) => x > 0).sort((x, y) => x - y);
    /* La consommation de la maison compte déjà la voiture */
    const plug = c?.charging ? this._p(this._s(c.entity_id)?.attributes?.plug_power_entity) || 0 : 0;
    Object.assign(f, {
      dev: c?.entity_id, now: num(c?.soc), powers, top: powers.length ? powers[powers.length - 1] : num(c?.power_w), adj: powers.length > 0, src: powers.length > 0,
      hi: FORCE.voi.hi, per: num(c?.kwh_per_point), blind: !!c && !c.has_soc, sun: this._sw == null || this._hw == null ? 0 : Math.min(this._sw, sun + plug),
      warn: c && c.plugged === false ? t.unplugged : "", why: c && !c.online ? t.voi.mute : "",
    });
    if (!f.src) f.sol = f.help = false;
    if (f.blind) f.v = 100;
  }
  /* Surplus solaire demandé, soleil couché : SEE attend le lever */
  _dawn(run) {
    return !!run.solar && !run.help && !run.running && this._a.storage?.sun_up === false && Date.parse(run.at) <= Date.now();
  }
  _runKey(k) {
    const r = this._f[k].run;
    return r ? JSON.stringify(r) : "";
  }
  _drawForce(k) {
    this._shown = this._runKey(k);
    this.$("pop").querySelector(".db").innerHTML = this._forceBody(k);
    this._sum(k);
  }
  _hm(v) {
    const d = new Date(v);
    if (isNaN(d)) return "—";
    const h = d.toLocaleTimeString(LOC, { hour: "2-digit", minute: "2-digit" });
    return d.toDateString() === new Date().toDateString() ? h : `${h} (${d.toLocaleDateString(LOC, { weekday: "long" })})`;
  }
  _at(f) {
    if (f.begin === "now") return Date.now();
    if (f.begin === "cheap") return this._cheap() ?? Date.now();
    if (typeof f.begin === "number") return Math.max(f.begin, Date.now());
    const [h, m] = f.begin.split(":").map(Number);
    const d = new Date();
    d.setHours(h, m, 0, 0);
    if (d < new Date()) d.setDate(d.getDate() + 1);
    return d.getTime();
  }
  _power(f) {
    if (f.powers) return f.p === null || !f.adj ? f.top : f.powers.reduce((x, y) => (Math.abs(y - f.p) < Math.abs(x - f.p) ? y : x));
    return f.top === null ? null : f.adj ? Math.min(f.top, Math.max(this._pmin(f), f.p ?? f.top)) : f.top;
  }
  _pmin(f) {
    return Math.max(FORCE_MIN_W, Math.ceil((f.top * 0.05) / 50) * 50);
  }
  _forceBody(k) {
    const t = this._t.f;
    const T = t[k];
    const f = this._f[k];
    const F = FORCE[k];
    const u = F.u;
    const last = this._a.forcing_last?.[F.kind];
    const foot = `${last && t.reasons[last.reason] ? `<div class="sm mut" style="margin-top:12px">${esc(t.last(this._when(last.at), t.reasons[last.reason]))}</div>` : ""}${k === "bat" ? this._fullLines() : ""}`;
    if (f.run) {
      const goal = `${nf(f.run.target)} ${u}`;
      const text = this._dawn(f.run) ? t.sunPlanned(T.noun, goal) : !f.run.running ? t.planned(T.noun, this._hm(f.run.at), goal) : f.run.paused ? (k === "voi" && f.run.solar ? (f.run.help ? t.waitHelp : t.waiting) : t.held)(T.noun, goal) : t.active(T.noun, goal);
      return `<div class="txt"><div>${esc(text)}${f.run.solar && !(k === "voi" && f.run.paused) ? esc(f.run.help ? t.withHelp : t.withSun) : ""}${(f.run.power_now ?? f.run.power_w) && !(k === "voi" && f.run.solar && f.run.paused) ? esc(t.withW(W(f.run.power_now ?? f.run.power_w))) : "."}</div>${f.run.end ? `<div>${esc(t.end(this._hm(f.run.end), num(f.run.cost) === null ? "" : nf(f.run.cost, 2)))}</div>` : ""}${f.run.helped ? `<div>${esc(t.helped)}</div>` : ""}<div class="sm err" id="o-e" role="alert"></div><button class="go" data-force="stop" data-k="${k}">${f.run.running ? T.stop || t.stop : this._t.cancel}</button>${foot}</div>`;
    }
    const cheap = f.sol ? null : this._cheap();
    if (f.begin === "cheap" && !cheap) f.begin = "now";
    const d = new Date(this._at(f));
    const hh = `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
    const b = (v, l, on) => `<button role="radio" aria-checked="${on}" data-begin="${v}" data-k="${k}">${l}</button>`;
    const list = k === "eau" ? (this._a.heaters || []).map((h) => [h.device_id, h.name]) : k === "voi" ? (this._a.cars || []).map((c) => [c.entity_id, c.name]) : [];
    const which = k === "voi" ? t.whichCar : t.which;
    const steps = k === "voi" && f.adj ? `<div class="h">${f.sol ? t.powerMax : T.power}</div><div class="pick" role="radiogroup" aria-label="${T.power}">${f.powers.map((n) => `<button role="radio" aria-checked="${n === this._power(f)}" data-pw="${n}" data-k="voi">${W(n)}</button>`).join("")}</div>` : "";
    return `<div class="txt">${list.length > 1 ? `<div class="h" style="margin-top:0">${which}</div><div class="pick" role="radiogroup" aria-label="${which}">${list.map(([id, name]) => `<button role="radio" aria-checked="${id === f.dev}" data-heater="${esc(id)}" data-k="${k}">${esc(name)}</button>`).join("")}</div>` : ""}<div class="row"><span>${T.current}</span><span class="val">${f.now === null ? "—" : `${nf(f.now)} ${u}`}</span></div><div class="row"><span>${t.surplus}</span><span class="val">${W((k === "voi" ? f.sun : this._sun) ?? null)}</span></div>
${f.src ? `<div class="h">${t.source}</div><div class="pick" role="radiogroup" aria-label="${t.source}"><button role="radio" aria-checked="${!f.sol}" data-src="all" data-k="${k}">${t.srcAll}</button><button role="radio" aria-checked="${!!f.sol && !f.help}" data-src="sun" data-k="${k}">${t.srcSun}</button>${k === "voi" ? `<button role="radio" aria-checked="${!!f.help}" data-src="help" data-k="voi">${t.srcHelp}</button>` : ""}</div>` : ""}
<div class="h">${t.start}</div><div class="pick" role="radiogroup" aria-label="${t.start}">${b("now", t.now, f.begin === "now")}${cheap ? b("cheap", t.cheap, f.begin === "cheap") : ""}${b("60", t.inH(1), false)}${b("120", t.inH(2), false)}<input type="time" data-time data-k="${k}" aria-label="${t.startTime}" value="${f.begin === "now" ? "" : hh}"></div>
<div class="h">${T.what}</div><div class="pick" role="radiogroup" aria-label="${T.what}">${F.picks.filter((n) => n <= f.hi).map((n) => `<button role="radio" aria-checked="${n === f.v}" data-lev="${n}" data-k="${k}" ${(f.now !== null && f.now >= n) || (f.blind && n < 100) ? "disabled" : ""}>${n} ${u}</button>`).join("")}</div>
<div class="sl"><input type="range" data-rl data-k="${k}" ${f.blind ? "disabled" : ""} min="${F.lo}" max="${f.hi}" step="1" value="${f.v}" aria-label="${T.what}"><b id="o-v"></b></div>
${k === "voi" ? steps : k === "eau" && f.sol ? `<div class="sm" style="margin-top:8px">${t.follows(f.top ? W(f.top) : "")}</div>` : f.adj ? `<div class="h">${f.sol ? t.powerMax : T.power}</div><div class="sl"><input type="range" data-rp data-k="${k}" min="${this._pmin(f)}" max="${Math.ceil(f.top / 50) * 50}" step="50" value="${this._power(f)}" aria-label="${T.power}"><b id="o-p"></b></div>` : k === "eau" ? `<div class="sm" style="margin-top:8px">${t.fixed(f.top ? W(f.top) : "")}</div>` : ""}
<div class="sm" id="o-s" aria-live="polite" style="margin-top:8px"></div><div class="sm err" id="o-e" role="alert"></div>
<button class="go" id="o-g" data-force="go" data-k="${k}">${T.title}</button>${foot}</div>`;
  }
  _when(v) {
    const d = new Date(v);
    return !v || isNaN(d) ? "" : d.toLocaleString(LOC, { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
  }
  /* Dernière charge complète de chaque batterie, et charge d'entretien (automatique, reportée…) */
  _fullLines() {
    const t = this._t.f;
    const rows = this._fullIds.map((id) => {
      const a = this._s(id)?.attributes || {};
      const n = this._n(id);
      const last = a.last_full_charge ? new Date(a.last_full_charge) : null;
      const say = a.calibrating ? t.calibrating : n === null ? t.fullUnknown : a.estimated || !last || isNaN(last) ? t.fullNo(nf(Math.floor(n))) : t.fullOn(last.toLocaleDateString(LOC, { day: "2-digit", month: "2-digit" }), nf(Math.floor(n)));
      return `<div class="row sm"><span>${this._fullIds.length > 1 ? esc(this._name(a.device_id)) : t.full}</span><span class="val">${esc(say)}</span></div>`;
    }).join("");
    const care = this._s(this._see.full_charge);
    const opts = (care?.attributes?.options || []).filter((o) => o === care.state || !["now", "scheduled"].includes(o));
    const label = (o) => this._hass.formatEntityState?.(care, o) || o;
    if (!rows && !opts.length) return "";
    return `<div class="h">${t.full}</div>${rows}${opts.length ? `<label class="sm">${t.care}<select data-care>${opts.map((o) => `<option value="${esc(o)}" ${o === care.state ? "selected" : ""}>${esc(label(o))}</option>`).join("")}</select></label>` : ""}`;
  }
  _sum(k) {
    if (!this.$("o-s")) return;
    const t = this._t.f;
    const f = this._f[k];
    const a = this._a;
    const p = this._power(f);
    const at = this._at(f);
    this.$("o-v").textContent = `${f.v} ${FORCE[k].u}`;
    if (this.$("o-p")) this.$("o-p").textContent = W(p);
    const out = [];
    const done = f.now !== null && f.now >= f.v;
    const start = f.begin === "now" ? t.go : t.goAt(this._hm(at));
    let end = at;
    if (f.why) out.push(f.why);
    else if (done) out.push(t[k].already(nf(f.now)));
    else if (f.sol) {
      const go = f.begin === "now" && a.storage?.sun_up === false && !f.help ? t.sunrise : start;
      const per = k === "voi" ? f.per : num(a.full_charge_kwh_per_point);
      const need = k === "voi" && per && f.now !== null ? nf((f.v - f.now) * per, 1) : "";
      if (k === "voi") out.push(...(f.help ? [t.carHelp(go, f.v, need), t.carHelpWait] : [t.carSun(go, f.v, need), t.carWait]));
      else out.push(k === "bat" ? t.batSun(go, f.v, per ? nf((f.v - f.now) * per, 1) : "") : t.eauSun(go, f.v));
      if (!f.help || k !== "voi") out.push(t.sunEnd);
      if (k === "eau") out.push(t.sunCap);
    } else if (k !== "eau") {
      const per = k === "voi" ? f.per : num(a.full_charge_kwh_per_point);
      if (per && p && f.now !== null) {
        const kwh = (f.v - f.now) * per;
        end = at + (kwh / (p / 1000)) * 3600000;
        let cost = 0;
        for (let x = at; x < end; x += 900000) cost += ((this._price(x) ?? NaN) * p * Math.min(900000, end - x)) / 3.6e9;
        out.push(t.batSum(start, this._hm(end), nf(kwh, 1), isNaN(cost) ? "" : nf(cost, 2)));
      } else out.push(t.batSum0(start, f.v));
    } else {
      const c = this._price(at);
      out.push(t.eauSum(start, f.v, c === null || p === null ? "" : nf((c * p) / 1000, 2)));
      if (f.adj && p < f.top) out.push(t.about);
    }
    if (k === "voi" && !f.why) {
      if (f.blind) out.push(t.noLevel);
      if (f.warn && f.begin === "now") out.push(f.warn);
    }
    if (!f.why && !done && !f.sol) {
      const list = this._tariff()?.attributes?.previsions || [];
      const sunny = k !== "bat" && f.begin === "now" && p !== null && (k === "voi" ? f.sun : this._sun) >= p;
      if (this._hasCheap() && !sunny && list.some((x) => !x.heures_creuses && Date.parse(x.debut) < Math.max(end, at + 1) && at < Date.parse(x.fin))) out.push(t.dear);
      const others = Object.keys(FORCE).filter((x) => x !== k).reduce((w, x) => w + (this._f[x].run ? this._f[x].run.power_w || 2000 : 0), 0);
      const lim = num(a.import_limit);
      if (lim && p + others + (f.begin === "now" ? this._hw || 0 : 0) > lim) out.push(t.limit);
    }
    this.$("o-s").innerHTML = out.map((x) => `<div>${esc(x)}</div>`).join("");
    this.$("o-g").disabled = !!f.why || done || this._sending;
  }
  _slide(e) {
    const el = e.target;
    const f = this._f[el.dataset?.k];
    if (!f) return;
    if (el.dataset.rl !== undefined) {
      f.v = Number(el.value);
      this.$("pop").querySelectorAll("[data-lev]").forEach((b) => b.setAttribute("aria-checked", String(Number(b.dataset.lev) === f.v)));
    } else if (el.dataset.rp !== undefined) f.p = Number(el.value);
    else if (el.dataset.time !== undefined && el.value) {
      f.begin = el.value;
      this.$("pop").querySelectorAll("[data-begin]").forEach((b) => b.setAttribute("aria-checked", "false"));
    }
    this._sum(el.dataset.k);
  }
  _forceClick(b) {
    const k = b.dataset.k;
    const f = this._f[k];
    if (b.dataset.force) return void this._sendForce(k, b);
    if (b.dataset.heater) {
      f.dev = b.dataset.heater;
      f.p = null;
      this._force(this._a, this._s(this._see.auto_control)?.state === "on");
    } else if (b.dataset.src) {
      f.sol = b.dataset.src !== "all";
      f.help = b.dataset.src === "help";
    }
    else if (b.dataset.pw) f.p = Number(b.dataset.pw);
    else if (b.dataset.lev) f.v = Number(b.dataset.lev);
    else f.begin = /^\d+$/.test(b.dataset.begin) ? Date.now() + Number(b.dataset.begin) * 60000 : b.dataset.begin;
    const [name, val] = ["heater", "src", "pw", "lev", "begin"].map((n) => [n, b.dataset[n]]).find((x) => x[1] !== undefined);
    this._drawForce(k);
    [...this.$("pop").querySelectorAll(`[data-${name}]`)].find((x) => x.dataset[name] === val)?.focus();
  }
  async _sendForce(k, b) {
    const f = this._f[k];
    if (this._sending) return;
    this._sending = b.disabled = true;
    try {
      if (b.dataset.force === "stop") await this._call(SEE, "cancel_forcing", { what: [FORCE[k].kind] });
      else {
        const data = { bat: { target_soc: f.v }, eau: { temperature: f.v, device_id: f.dev }, voi: { target_soc: f.v, entity_id: f.dev } }[k];
        if (f.begin !== "now") data.at = new Date(this._at(f)).toISOString();
        const p = this._power(f);
        if (f.adj && p < f.top && !(k === "eau" && f.sol)) data.power_w = p;
        if (f.help) data.battery_help = true;
        else if (f.sol) data.solar_only = true;
        await this._call(SEE, { bat: "force_charge", eau: "force_heating", voi: "force_car_charge" }[k], data);
        f.begin = "now";
      }
      this._close();
    } catch (e) {
      const box = this.$("o-e");
      if (box) box.textContent = e?.message || String(e);
      b.disabled = false;
    } finally {
      this._sending = false;
    }
  }

  /* ------------------------------------------------------------ alertes */
  _alerts(a) {
    const t = this._t.al;
    const out = [];
    const pw = this._s(this._see.power_alert);
    if (!this._see.night_plan) out.push(this._t.noSee);
    if (pw?.state === "on") out.push(t.power(nf(num(pw.attributes.subscribed_kva) ?? 0)));
    if (a.battery_ok === false) out.push(t.batteries);
    else for (const u of this._units) {
      const l = this._n(u.electric_level);
      const m = this._n(u.min_soc);
      if (l === null) out.push(t.unit(u.name));
      else if (m !== null && l < m) out.push(t.low(u.name, nf(l), nf(m)) + (a.battery_control === false ? "" : this._hasCheap() ? t.lowPlan : t.lowSun));
    }
    if (a.tariff_ok === false) out.push(t.tariff);
    for (const r of a.routers || []) if (r.online === false) out.push(t.router(r.name));
    this._html("al", out.map((x) => `<div class="al"><ha-icon icon="mdi:alert-outline"></ha-icon><span>${esc(x)}</span></div>`).join(""));
  }

  /* ------------------------------------------------------------ flux : tout passe par la maison */
  _flows() {
    const t = this._t;
    const sum = (ids) => {
      const v = (ids || []).map((id) => this._p(id)).filter((x) => x !== null);
      return v.length ? v.reduce((x, y) => x + y, 0) : null;
    };
    const s = sum(this._src?.solarW);
    /* Sans puissance dans le tableau Énergie : celle du tableau électrique lue par SEE */
    const g = sum(this._src?.gridW) ?? this._p(this._see.board_power);
    const b = this._p(this._zen.battery_power);
    this._bw = b;
    const house = g === null ? null : Math.max(0, (s || 0) + g - (b || 0));
    /* Chaque ligne relie la maison ; les points repartent dans l'autre sens en charge et en revente */
    for (const [k, v, x, y, deg] of [["s", s, 150, 92, 90], ["r", g, 91, 152, 0], ["b", b === null ? null : -b, 150, 212, -90]]) {
      const show = Math.abs(v || 0) >= 10 && !(k === "s" && v < 0);
      this._flow(k, show ? v : 0, k === "s" ? COL.solar : k === "r" ? COL.grid : COL.battery);
      this.$(`a-${k}`).style.display = show ? "" : "none";
      this.$(`a-${k}`).setAttribute("transform", `translate(${x} ${y}) rotate(${v < 0 ? deg + 180 : deg})`);
    }
    this._sw = s;
    this._hw = house;
    this._devices();
    this.$("w-s").textContent = W(s === null ? null : Math.max(0, s));
    this.$("w-r").textContent = W(g === null ? null : Math.abs(g));
    this.$("w-b").textContent = W(b === null ? null : Math.abs(b));
    this.$("w-m").textContent = W(house);
    this.$("l-r").textContent = g !== null && g <= -10 ? t.toGrid : t.grid;
    const way = b === null ? "" : b >= 5 ? t.charging : b <= -5 ? t.discharging : t.idle;
    this.$("l-b").textContent = way;
    this.$("flx").setAttribute("aria-label", `${t.solar} ${W(s)}, ${t.grid} ${W(g)}, ${t.battery} ${W(b === null ? null : Math.abs(b))} ${way}, ${t.house} ${W(house)}`);
  }
  /* ------------------------------------------------------------ points qui avancent sur les traits
     Plus la puissance est forte, plus ils sont nombreux, rapides et (un peu) gros ; maximum à 3000 W */
  _flow(k, v, color) {
    const path = this.$(`f-${k}`);
    path.classList.toggle("off", !v);
    const f = (this._fl[k] ??= { d: 0, k: 0, els: [] });
    if (f.path !== path) Object.assign(f, { path, len: 0 });
    f.color = color;
    f.dir = v < 0 ? -1 : 1;
    f.to = v ? Math.sqrt(Math.min(1, Math.abs(v) / 3000)) : 0;
    if (!f.k) f.k = f.to;
  }
  _animate() {
    cancelAnimationFrame(this._raf);
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    let last = 0;
    const step = (t) => {
      this._raf = requestAnimationFrame(step);
      if (t - last < 30) return;
      this._dots(Math.min(0.1, (t - last) / 1000));
      last = t;
    };
    this._raf = requestAnimationFrame(step);
  }
  _dots(dt) {
    const box = this._built && this.$("dots");
    if (!box) return;
    const seen = this.$("flx").getBoundingClientRect();
    if (seen.bottom < 0 || seen.top > innerHeight) return;
    for (const [k, f] of Object.entries(this._fl)) {
      if (!f.path.isConnected || !f.to) {
        f.els.splice(0).forEach((e) => e.remove());
        if (!f.path.isConnected) delete this._fl[k];
        f.k = 0;
        continue;
      }
      if (!f.len) {
        f.len = f.path.getTotalLength();
        if (!f.len) continue;
        /* Positions relevées une seule fois : le tracé ne bouge pas */
        f.pts = Array.from({ length: 101 }, (_, i) => f.path.getPointAtLength((f.len * i) / 100));
      }
      f.k += (f.to - f.k) * Math.min(1, dt * 2);
      const n = Math.max(1, Math.round((f.len / 50) * (1 + 3 * f.to)));
      const gap = f.len / n;
      f.d = (((f.d + f.dir * (9 + 55 * f.k) * dt) % gap) + gap) % gap;
      while (f.els.length > n) f.els.pop().remove();
      while (f.els.length < n) f.els.push(box.appendChild(document.createElementNS("http://www.w3.org/2000/svg", "circle")));
      f.els.forEach((e, i) => {
        const at = f.d + i * gap;
        const p = f.pts[Math.round((at / f.len) * 100)];
        e.setAttribute("cx", p.x.toFixed(1));
        e.setAttribute("cy", p.y.toFixed(1));
        /* Le point naît et disparaît en douceur au bord des bulles */
        e.setAttribute("r", ((2.4 + 1.8 * f.k) * Math.min(1, at / 5, (f.len - at) / 5)).toFixed(2));
        e.setAttribute("fill", f.color);
      });
    }
  }
  /* ------------------------------------------------------------ gros consommateurs, à droite de la maison
     Gardés par SEE (les mêmes sur tous les écrans), sauf s'ils sont écrits dans la configuration de la carte */
  _label(id) {
    return (this._src?.devs || []).find((x) => x.id === id)?.name || this._s(id)?.attributes?.friendly_name || id;
  }
  _devList() {
    const own = this._config?.devices;
    const ids = Array.isArray(own) && own.length ? own : this._devs ?? this._a.card_devices ?? [];
    return ids.map((d) => (typeof d === "string" ? { id: d } : { id: d.entity, name: d.name })).filter((d) => d.id).slice(0, MAX_DEV).map((d) => ({ id: d.id, name: d.name || this._label(d.id) }));
  }
  _devices() {
    const saved = this._a.card_devices;
    if (this._devs && saved && saved.join() === this._devs.join()) this._devs = null;
    const D = this._devList();
    const ys = [[], [152], [100, 204], [58, 146, 234], [32, 106, 180, 254]][D.length];
    const short = (n) => (n.length > 16 ? `${n.slice(0, 15)}…` : n);
    this._html("dev", D.length ? D.map((d, i) => {
      const y = ys[i];
      const a = (Math.atan2(2 * (y - 152), 76) * 180) / Math.PI;
      return `<path id="f-d${i}" class="fl" d="M184 152 C225 152 222 ${y} 263 ${y}" fill="none" stroke="var(--secondary-text-color)"/><g class="arr"><path id="g-${i}" d="M-5 -5 L6 0 L-5 5 Z" fill="var(--secondary-text-color)" transform="translate(223.5 ${(152 + y) / 2}) rotate(${a.toFixed(0)})"/></g><circle cx="286" cy="${y}" r="23" fill="var(--card-background-color,#fff)" stroke="var(--secondary-text-color)" stroke-width="2"/><text id="d-${i}" x="286" y="${y + 4}" text-anchor="middle" style="font-size:12px;font-weight:500"></text><text class="s" x="286" y="${y + 36}" text-anchor="middle" style="font-size:11px">${esc(short(d.name))}</text>`;
    }).join("") : `<g data-pop="conso" style="cursor:pointer"><circle cx="286" cy="152" r="23" fill="transparent" stroke="var(--secondary-text-color)" stroke-width="1.5" stroke-dasharray="4 4"/><text class="s" x="286" y="159" text-anchor="middle" style="font-size:20px">+</text><text class="s" x="286" y="190" text-anchor="middle" style="font-size:11px">${this._t.devs}</text></g>`);
    D.forEach((d, i) => {
      const p = this._p(d.id);
      this.$(`d-${i}`).textContent = W(p);
      this.$(`g-${i}`).style.display = p >= 10 ? "" : "none";
      this._flow(`d${i}`, p >= 10 ? p : 0, "var(--secondary-text-color)");
    });
  }
  _devBody() {
    const t = this._t.dev;
    const D = this._devList();
    const row = (d, on, dis) => `<button class="ck" role="checkbox" aria-checked="${on}" data-dev="${esc(d.id)}" ${dis ? "disabled" : ""}><ha-icon icon="mdi:checkbox-${on ? "marked" : "blank"}-outline"></ha-icon><span>${esc(d.name)}</span><b>${W(this._p(d.id))}</b></button>`;
    if (this._config?.devices?.length) return `<div class="txt"><div>${t.fixed}</div>${D.map((d) => row(d, true, true)).join("")}</div>`;
    const list = [...(this._src?.devs || [])];
    for (const d of D) if (!list.some((x) => x.id === d.id)) list.push(d);
    list.sort((x, y) => (this._p(y.id) || 0) - (this._p(x.id) || 0));
    const full = D.length >= MAX_DEV;
    const others = Object.values(this._hass.states).filter((s) => s.entity_id.startsWith("sensor.") && s.attributes.device_class === "power" && !list.some((x) => x.id === s.entity_id)).map((s) => [s.entity_id, s.attributes.friendly_name || s.entity_id]).sort((x, y) => x[1].localeCompare(y[1], LOC));
    return `<div class="txt"><div>${t.pick(MAX_DEV)}</div>${list.map((d) => {
      const on = D.some((x) => x.id === d.id);
      return row(d, on, full && !on);
    }).join("")}
<div class="h">${t.other}</div><select data-other aria-label="${t.other}" ${full ? "disabled" : ""}><option value="">${full ? t.full(MAX_DEV) : t.choose}</option>${others.map(([id, n]) => `<option value="${esc(id)}">${esc(n)}</option>`).join("")}</select><div class="sm err" id="o-e" role="alert"></div></div>`;
  }
  async _pickDev(id) {
    if (this._config?.devices?.length) return;
    const ids = this._devList().map((d) => d.id);
    this._devs = ids.includes(id) ? ids.filter((x) => x !== id) : [...ids, id].slice(0, MAX_DEV);
    const redraw = () => {
      this._watch();
      this._update();
      const body = this._kind === "conso" && this.$("pop").querySelector(".db");
      if (body) body.innerHTML = this._devBody();
      return body;
    };
    const body = redraw();
    if (body) [...body.querySelectorAll("[data-dev]")].find((x) => x.dataset.dev === id)?.focus();
    try {
      await this._call(SEE, "set_card_devices", { devices: this._devs });
    } catch (e) {
      this._devs = null;
      redraw();
      const box = this.$("o-e");
      if (box) box.textContent = e?.message || String(e);
    }
  }

  /* ------------------------------------------------------------ stockage : niveaux et puissances voulus */
  _field(k) {
    const id = this._see[FIELDS[k]];
    return { id, ok: this._ok(id), v: this._draft[k] !== undefined ? this._draft[k] : this._n(id), top: num(this._s(id)?.attributes?.max) };
  }
  _pairs() {
    const t = this._t;
    const on = this._s(this._see.reserve)?.state === "on";
    const f = Object.fromEntries(Object.keys(FIELDS).map((k) => [k, this._field(k)]));
    const min = this._minSoc ?? 5;
    const pairs = [["l", t.level, min, 100, "%"], ["c", t.cPower, 0, f.cx.top ?? 2400, "W"], ["d", t.dPower, 0, f.dx.top ?? 2400, "W"]].map(([k, name, lo, hi, u]) => {
      const n = f[`${k}n`];
      const x = f[`${k}x`];
      const a = k === "l" && !on ? min : n.v;
      /* Sans maximum réglable, ou sans minimum réglable : rien à comparer */
      const ko = (n.ok || k === "l") && (a === null || a < lo) ? true : x.ok && (x.v === null || x.v > hi || x.v <= 0 || (n.ok && !(a < x.v || (k === "l" && x.v === 100))));
      return { k, name, lo, hi, u, ko };
    });
    return { on, f, min, pairs };
  }
  _settings() {
    const t = this._t;
    const st = this._a.storage || {};
    const { on, f, min, pairs } = this._pairs();
    const act = this.shadowRoot.activeElement;
    for (const k of Object.keys(FIELDS)) {
      const el = this.$(k);
      const own = k === "ln" && !on;
      el.disabled = own || !f[k].ok;
      if (f[k].top !== null) el.max = f[k].top;
      if (el !== act) el.value = (own ? min : f[k].v) ?? "";
    }
    const sw = this.$("rsv");
    sw.setAttribute("aria-checked", String(on));
    sw.disabled = !this._ok(this._see.reserve);
    this.$("rm").textContent = on ? t.yes : t.no;
    let err = "";
    for (const p of pairs) {
      this.$(`${p.k}n`).classList.toggle("bad", p.ko);
      this.$(`${p.k}x`).classList.toggle("bad", p.ko);
      if (p.ko) err ||= t.order(p.name, nf(p.lo), nf(p.hi), p.u);
    }
    const ln = on ? f.ln.v ?? min : min;
    const lx = f.lx.v ?? 100;
    const y = (p) => 78 - Math.max(0, Math.min(100, p ?? 0)) * 0.66;
    for (const [l, tx, v] of [["mn", "tn", ln], ["mx", "tx", lx]]) {
      this.$(l).setAttribute("y1", y(v));
      this.$(l).setAttribute("y2", y(v));
      this.$(tx).setAttribute("y", y(v) + 4);
    }
    const b = this._bw;
    this.$("rt").textContent = b == null ? t.batUnknown : b >= 5 ? t.batCharge(W(b)) : b <= -5 ? t.batDischarge(W(-b)) : t.batIdle;
    this.$("ser").textContent = err || this._srvErr || "";
    const until = this._hm(st.level_max_until);
    const out = [on ? (this._hasCheap() ? t.resOn : t.resOnBase)(nf(ln)) : t.resOff(nf(min))];
    if (f.lx.ok) out.push(lx >= 100 || !st.level_max_until ? t.capOff : (st.level_reached ? t.capReached : t.capOn)(nf(lx), until));
    if (on) out.push({ on: st.contract_limit ? t.guardOn(W(st.contract_limit), this._hasCheap()) : "", user: t.guardUser, unavailable: t.guardNone }[st.contract_guard] || "");
    if (!f.lx.ok && this._a.ceilings_available === false) out.push(t.needCeil);
    else if (st.power_min_available === false) out.push(t.needZen);
    this.$("sum").innerHTML = out.filter(Boolean).map((x) => `<div>${esc(x)}</div>`).join("");
  }
  /* Une case quittée est envoyée à SEE si elle est cohérente ; en cas de refus, l'ancienne valeur revient */
  async _save(k) {
    const { id, v } = this._field(k);
    if (this._draft[k] === undefined || !id) return;
    if (this._pairs().pairs.find((p) => p.k === k[0]).ko) return;
    const mates = [k, k[0] + (k[1] === "n" ? "x" : "n")].filter((m) => this._draft[m] !== undefined);
    /* Les deux cases d'une ligne changées ensemble : d'abord celle qui agrandit l'intervalle */
    mates.sort((m) => ((m[1] === "x" ? this._draft[m] > this._n(this._see[FIELDS[m]]) : this._draft[m] < this._n(this._see[FIELDS[m]])) ? -1 : 1));
    this._srvErr = "";
    try {
      for (const m of mates) await this._call("number", "set_value", { entity_id: this._see[FIELDS[m]], value: m === k ? v : this._draft[m] });
    } catch (e) {
      this._srvErr = e?.message || String(e);
    }
    for (const m of mates) delete this._draft[m];
    this._settings();
  }

  /* ------------------------------------------------------------ énergie de la journée, par demi-heure */
  _chart() {
    const t = this._t;
    const D = this._slots;
    const tot = D.map((d) => (d ? d.solar + d.battery + d.grid : 0));
    /* Sous zéro : ce qui part en batterie et au réseau, si ces compteurs existent dans le tableau Énergie */
    const outs = [["cha", "stored"], ["gout", "injected"]].filter(([k]) => this._src?.[k]?.length);
    const down = Math.max(0, ...D.map((d) => (d ? outs.reduce((x, [k]) => x + d[k], 0) : 0)));
    const low = down >= 0.01;
    const { step, up: nu, down: nd } = dayScale(Math.max(...tot), low ? down : 0);
    const H = low ? 190 : 140;
    const px = H / (nu + nd);
    const zero = 20 + nu * px;
    const end = 20 + H;
    const w = 282 / 48;
    const ink = (k) => `fill="${DAY[k]}" fill-opacity=".55" stroke="${DAY[k]}" stroke-width=".6"`;
    const y = (v) => zero - (v / step) * px;
    let s = '<text class="s" x="4" y="12" style="font-size:11px">kWh</text>';
    for (let n = -nd; n <= nu; n++) s += `<line x1="34" x2="316" y1="${y(n * step)}" y2="${y(n * step)}" stroke="var(--divider-color)"/><text class="s" x="30" y="${y(n * step) + 4}" text-anchor="end" style="font-size:11px">${nf(Math.abs(n) * step, step < 0.1 || step === 0.25 ? 2 : step < 1 ? 1 : 0)}</text>`;
    [0, 6, 12, 18, 24].forEach((h) => (s += `<text class="s" x="${34 + h * 2 * w}" y="${end + 18}" text-anchor="${h === 24 ? "end" : "middle"}" style="font-size:11px">${h} h</text>`));
    D.forEach((d, i) => {
      if (!d) return;
      let v0 = 0;
      s += `<g data-k="${i}" style="cursor:pointer">`;
      for (const k of ["grid", "battery", "solar"]) {
        const h = y(v0) - y(v0 + d[k]);
        if (h > 0.2) s += `<rect x="${(34 + i * w + 0.6).toFixed(2)}" y="${y(v0 + d[k]).toFixed(1)}" width="${(w - 1.2).toFixed(2)}" height="${h.toFixed(1)}" ${ink(k)}/>`;
        v0 += d[k];
      }
      let v1 = 0;
      if (low)
        for (const [k] of outs) {
          const h = y(-v1 - d[k]) - y(-v1);
          if (h > 0.2) s += `<rect x="${(34 + i * w + 0.6).toFixed(2)}" y="${y(-v1).toFixed(1)}" width="${(w - 1.2).toFixed(2)}" height="${h.toFixed(1)}" ${ink(k)}/>`;
          v1 += d[k];
        }
      s += `<rect x="${(34 + i * w).toFixed(2)}" y="16" width="${w.toFixed(2)}" height="${H + 4}" fill="transparent"/></g>`;
    });
    if (low) {
      s += `<line x1="34" x2="316" y1="${zero}" y2="${zero}" stroke="var(--secondary-text-color)" style="pointer-events:none"/>`;
      /* Consommation de la maison : ligne en paliers, de la couleur du texte du thème (claire sur fond sombre, foncée sur fond clair), détachée des barres par un filet de la couleur du fond */
      let p = "";
      D.forEach((d, i) => {
        if (d) p += `${p && D[i - 1] ? "L" : "M"}${(34 + i * w).toFixed(2)} ${y(d.home).toFixed(1)}H${(34 + (i + 1) * w).toFixed(2)}`;
      });
      for (const [c, o, e] of [["var(--card-background-color,transparent)", 0.7, 4], ["var(--primary-text-color)", 1, 1.8]]) s += `<path class="home" d="${p}" fill="none" stroke="${c}" stroke-opacity="${o}" stroke-width="${e}" stroke-linejoin="round" style="pointer-events:none"/>`;
    }
    const ch = this.$("ch");
    ch.setAttribute("viewBox", `0 0 320 ${H + 50}`);
    ch.setAttribute("aria-label", low ? t.dayAria2 : t.dayAria);
    this.$("lu").hidden = this.$("ld").hidden = this.$("lh").hidden = !low;
    this.$("ld").innerHTML = `<span>${t.legDown}</span>${outs.map(([k, name]) => `<span>${dayMark(k)}${t[name]}</span>`).join("")}`;
    this.$("ro").classList.toggle("x", outs.length > 0);
    const line = (read, digits) => {
      const p = outs.map(([k, name]) => `${t[name]} ${nf(read(k), digits)}`).join(", ");
      return `\n${t.dayIn(...["solar", "battery", "grid"].map((k) => nf(read(k), digits)))}${p ? `\n${t.dayOut(p)}` : ""}`;
    };
    ch.innerHTML = s;
    const sumK = (k) => D.reduce((x, d) => x + (d ? d[k] : 0), 0);
    this.$("tot").textContent = t.dayHome(nf(sumK("home"), 1));
    this.$("ro").textContent = D.some(Boolean) ? `${t.daySum(nf(sumK("home"), 1))} ${t.dayTap}${line(sumK, 1)}` : t.dayNone;
    const hm = (k) => (this._lang === "fr" ? `${Math.floor(k / 2)} h ${k % 2 ? "30" : "00"}` : `${Math.floor(k / 2)}:${k % 2 ? "30" : "00"}`);
    ch.querySelectorAll("[data-k]").forEach((g) => {
      const read = () => {
        const k = Number(g.dataset.k);
        const d = D[k];
        this.$("ro").textContent = t.slot(hm(k), hm(k + 1), nf(d.home, 2)) + line((o) => d[o], 2);
      };
      g.addEventListener("click", read);
      g.addEventListener("pointerenter", read);
    });
  }

  /* ------------------------------------------------------------ actions */
  _click(e) {
    const b = e.composedPath().find((n) => n instanceof Element && n.matches?.("button,.ov,[data-pop]"));
    if (!b || b.disabled || !this.shadowRoot.contains(b)) return;
    if (b.dataset.close !== undefined) return this._close();
    if (b.dataset.dev) return void this._pickDev(b.dataset.dev);
    if (b.dataset.k && !b.dataset.pop) return this._forceClick(b);
    if (b.dataset.pop) return this._open(b.dataset.pop, b.dataset.id, b);
    const flip = (id) => this._call("switch", this._s(id)?.state === "on" ? "turn_off" : "turn_on", { entity_id: id }).catch(() => {});
    if (b.id === "rsv") return void flip(this._see.reserve);
    if (b.id === "cn0") return void (this.$("conf").hidden = true);
    if (b.id === "cy") {
      this.$("conf").hidden = true;
      return void flip(this._ask);
    }
    const id = b.id === "auto" ? this._see.auto_control : b.id === "bat" ? this._see.battery_control : b.dataset.sw;
    if (!id) return;
    const t = this._t;
    const label = b.id === "auto" ? t.auto : b.id === "bat" ? t.batCtl : b.dataset.l || "";
    this._ask = id;
    this.$("conft").textContent = (this._s(id)?.state === "on" ? t.turnOff : t.turnOn)(label);
    this.$("conf").hidden = false;
    this.$("cy").focus();
  }
  _open(kind, id, from) {
    this._close();
    const t = this._t;
    this._from = from;
    this._kind = kind;
    const router = this._routers.find((r) => r.id === id);
    const title = { plan: t.plan, conseil: t.advice, batterie: t.battery, routeur: router?.name || t.router, fbat: t.f.bat.title, feau: t.f.eau.title, fvoi: t.f.voi.title, conso: t.dev.title }[kind];
    this.$("pop").innerHTML = `<div class="ov" data-close></div><div class="dg" role="dialog" aria-modal="true" aria-label="${esc(title)}"><div class="dh"><button class="bk" data-close>${t.back}</button><span>${esc(title)}</span></div><div class="db"></div><div class="df"><button class="bk" data-close>${t.back}</button></div></div>`;
    const body = this.$("pop").querySelector(".db");
    if (kind === "conseil") body.innerHTML = this._advice();
    else if (kind === "conso") body.innerHTML = this._devBody();
    else if (["fbat", "feau", "fvoi"].includes(kind)) this._drawForce(kind.slice(1));
    else {
      const [tag, conf] = {
        plan: ["chef-orchestre-card", { show_chart: true, show_modes: true, show_settings: true }],
        batterie: ["zendure-solarflow-card", { device_id: this._main, show_history: true, show_flow: true }],
        /* La carte du routeur se configure par son sélecteur de mode (entity), pas par l'appareil */
        routeur: ["f1atb-routeur-card", { entity: router?.operating_mode, show_tiles: true, show_controls: true, show_planning: true }],
      }[kind];
      try {
        if (!customElements.get(tag)) throw new Error(t.notLoaded);
        const el = document.createElement(tag);
        el.setConfig({ type: `custom:${tag}`, ...conf });
        el.hass = this._hass;
        body.appendChild(el);
        this._pop = el;
      } catch (e) {
        body.innerHTML = `<div class="txt">${esc(e?.message || t.notLoaded)}</div>`;
      }
    }
    this._key = (e) => e.key === "Escape" && this._close();
    window.addEventListener("keydown", this._key);
    [...this.$("pop").querySelectorAll("button[data-close]")].find((b) => b.offsetParent)?.focus();
  }
  _close() {
    if (this._key) window.removeEventListener("keydown", this._key);
    this._key = this._pop = this._kind = null;
    if (this._built) this.$("pop").innerHTML = "";
    this._from?.focus?.();
    this._from = null;
  }
  _advice() {
    const t = this._t.adv;
    const a = this._s(this._see.daily_advice)?.attributes || {};
    const r = this._s(this._see.monthly_report)?.attributes || {};
    const rec = Array.isArray(a.received) ? a.received : [];
    const now = new Date();
    const today = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
    const has = a.text && a.date === today;
    return `<div class="txt"><div class="pan" style="margin-top:0;font-size:14px"><b>${t.today}</b><br>${esc(has ? a.text : t.none)}${has ? `<br><span class="mut sm">${esc(a.sent ? t.sent(this._when(a.sent_at)) : t.unsent)}</span>` : ""}</div>
<div class="h">${t.received}</div>${rec.length ? rec.map((x) => `<div class="li"><span class="mut sm">${esc(this._when(x.at))}</span><br>${esc(x.text)}</div>`).join("") : `<div class="mut">${t.empty}</div>`}
<div class="h">${t.report}</div><div>${r.text ? esc(r.text) : `<span class="mut">${t.noReport}</span>`}</div></div>`;
  }
}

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
        if (!this._config.devices?.length) delete this._config.devices;
        this.dispatchEvent(new CustomEvent("config-changed", { detail: { config: this._config }, bubbles: true, composed: true }));
      });
      this.appendChild(this._form);
    }
    this._form.hass = this._hass;
    this._form.schema = [{ name: "devices", selector: { entity: { multiple: true, filter: { domain: "sensor", device_class: "power" } } } }];
    this._form.data = { devices: (this._config.devices || []).map((d) => (typeof d === "string" ? d : d.entity)) };
  }
}

if (!customElements.get("chef-orchestre-energie-card")) {
  customElements.define("chef-orchestre-energie-card", ChefOrchestreEnergieCard);
  customElements.define("chef-orchestre-energie-card-editor", ChefOrchestreEnergieCardEditor);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: "chef-orchestre-energie-card",
    name: "SEE — Énergie",
    description: "Prix, flux, énergie du jour, stockage et routeur / Price, flows, energy today, storage and router",
    preview: true,
    documentationURL: "https://github.com/JVmaisGpeur/ha-chef-orchestre-energie",
  });
  console.info(`%c CHEF-ORCHESTRE-ENERGIE-CARD %c ${ENERGY_CARD_VERSION} `, "background:#0b7a75;color:#fff", "");
}
