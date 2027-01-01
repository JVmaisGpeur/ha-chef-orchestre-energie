# SEE – Superviseur d'énergie électrique

[English version](README.en.md)

Anciennement « Chef d'orchestre énergie ». Seul le nom affiché a changé en 1.4.12 : le dépôt, le domaine `chef_orchestre_energie`, les entités et les cartes gardent leurs identifiants.

Intégration Home Assistant qui décide chaque soir comment utiliser vos batteries pour que les heures pleines les plus chères soient couvertes par la batterie, au moindre coût.

Elle ne parle à aucun matériel. Elle **lit** vos tarifs, la prévision solaire et la consommation de la maison, et **pilote** votre batterie (ou votre Groupe de batteries) par son mode, sa limite de soutirage et son SOC cible de charge.

Chaque soir, elle répond à trois questions :

1. Faut-il charger cette nuit en heures creuses, et combien ?
2. Le gain justifie-t-il les pertes de la batterie ? Sinon, la batterie reste à l'arrêt la nuit, sans cycle inutile.
3. À quelle puissance charger sans faire disjoncter, compte tenu du chauffe-eau, de la PAC ou du VE ?

## L'écosystème

![Écosystème énergie : les compteurs, Tarifs, Zendure et le routeur fournissent leurs données à SEE et à la Rentabilité solaire ; le Suivi de recharge VE fournit les siennes à SEE](images/ecosysteme.svg)

SEE mène un petit écosystème d'intégrations qui fonctionnent chacune seule :

- **Compteurs de Home Assistant**, de n'importe quelle marque : production solaire, soutirage, injection.
- **[Tarifs Électricité](https://github.com/JVmaisGpeur/ha-tarifs-electricite)** : prix du moment et prévisions, heures creuses, Tempo, puissance souscrite.
- **[Zendure SolarFlow Local](https://github.com/JVmaisGpeur/ha-zendure-solarflow-local)** : les batteries, leurs mesures et leur prise de main par un pilote.
- **[Routeur F1ATB](https://github.com/JVmaisGpeur/ha-routeur-f1atb)** : le routeur solaire du ballon d'eau chaude, lui aussi pilotable.
- **[Suivi de recharge VE](https://github.com/JVmaisGpeur/ha-ev-charge-tracker)** (facultatif) : la recharge d'une voiture sur une prise connectée, et ses charges programmées.
- **Rentabilité solaire** (à venir) : économies, amortissement et prix du kWh de l'installation ; elle fournira à SEE le coût d'usure des batteries.

SEE lit ces données par les contrats d'interface publiés dans chaque README, et il est le seul à commander les batteries et le routeur. Une intégration absente ne bloque rien : la fonction qui en dépend est simplement désactivée, et la carte le dit.

## Prérequis

| Intégration | Version | Rôle |
| --- | --- | --- |
| [ha-tarifs-electricite](https://github.com/JVmaisGpeur/ha-tarifs-electricite) | ≥ 1.1.0, recommandée | Prix, heures creuses, Tempo, puissance souscrite. Sans elle, SEE s'installe mais ne pilote pas |
| [ha-zendure-solarflow-local](https://github.com/JVmaisGpeur/ha-zendure-solarflow-local) | ≥ 1.3.0 | Batterie ou Groupe de batteries à piloter |
| Une prévision solaire | – | Forecast.Solar, Open-Meteo Solar Forecast ou Solcast |
| Le tableau Énergie de Home Assistant (recommandé) | – | La consommation de la maison y est apprise sans rien saisir |
| Un capteur de puissance au tableau (facultatif) | – | Par exemple Shelly Pro 3EM, pour suivre la limite du contrat et déverrouiller le routeur |
| [ha-zendure-solarflow-local](https://github.com/JVmaisGpeur/ha-zendure-solarflow-local) ≥ 1.6.0 (facultatif) | – | Plafonds de charge/décharge, puissance à ne pas couvrir, calibration : consommateurs exclus et routeur |
| ha-zendure-solarflow-local ≥ 1.8.0, puis ≥ 1.9.0 (facultatif) | – | Limite du contrat protégée par les batteries ; puissances minimales |
| [ha-routeur-f1atb](https://github.com/JVmaisGpeur/ha-routeur-f1atb) ≥ 1.1.0 (facultatif) | – | Routeur solaire F1ATB à piloter |

Avec Forecast.Solar, ajoutez une entrée par orientation de panneaux : SEE les additionne heure par heure, comme le tableau Énergie.

Une batterie ne doit être pilotée que par une seule intégration ou automatisation à la fois. Désactivez vos anciennes automatisations de charge en heures creuses avant d'activer le pilotage.

## Installation

1. HACS → Intégrations → menu ⋮ → Dépôts personnalisés → `https://github.com/JVmaisGpeur/ha-chef-orchestre-energie`, catégorie Intégration.
2. Installez « SEE », redémarrez Home Assistant.
3. Paramètres → Appareils et services → Ajouter une intégration → SEE.

L'assistant détecte seul les autres intégrations et ne redemande rien de ce qu'elles savent déjà (puissance souscrite, offre, prix, heures creuses, modes et SOC de la batterie) :

1. **Détection** : intégrations trouvées et leurs versions ; Zendure et une prévision solaire sont obligatoires, Tarifs est recommandée ;
2. **Sources** : seulement s'il y a plusieurs choix (deux contrats, plusieurs batteries, plusieurs champs de panneaux) ;
3. **Rentabilité** : seuil (0,02 €/kWh), rendement (85 %) ;
4. **Gros consommateurs** : nom, puissance en kW, capteur de détection facultatif ;
5. **Mesure de puissance** : capteur de puissance au tableau, facultatif ;
6. **Récapitulatif**, avec l'activation du pilotage.

La consommation de la maison est lue dans le tableau Énergie de Home Assistant. Tout se modifie ensuite dans **Configurer** : économie, puissance (capteur, marge, triphasé), gros consommateurs, sources, consommation (réglage manuel si vous n'utilisez pas le tableau Énergie), notifications, avancé.

## Comment il décide

Avant chaque début d'heures creuses (et dès qu'une donnée change), il simule par pas de 15 minutes la période qui va de la fin de cette nuit au début des heures creuses suivantes :

- le solaire couvre d'abord la maison, le surplus entre dans la batterie ;
- une charge réseau n'est utile que si `prix HP − (prix HC ÷ rendement + usure)` dépasse le **seuil de rentabilité** (0,02 €/kWh par défaut). Le **rendement** est mesuré côté prise sur 30 jours (ce qui ressort vers la maison pour ce qui est entré du réseau), entre 60 et 95 % ; sinon le rendement saisi (85 %) est gardé. L'**usure** est lue dans la Rentabilité solaire ≥ 1.0.5 (`cycle_wear`, le coût d'un kWh restitué de plus) quand elle est installée, sinon la valeur saisie ;
- il cherche l'énergie minimale en batterie pour ne jamais descendre sous le SOC minimum pendant ces heures, majorée de la marge du profil (prudent 20 %, équilibré 10 %, économe 0 %) ;
- si la batterie est trop petite, il garde l'énergie pour les heures les plus chères.

| Situation | Mode envoyé à la batterie |
| --- | --- |
| Heures creuses, pas de charge, nuit sur batterie | `smart` tant que le niveau est au-dessus du plancher, puis `smart_charge` |
| Heures creuses, pas de charge, batterie gardée | `off` (ou `smart_charge` s'il y a du soleil) |
| Heures creuses, charge prévue | `grid_charge` jusqu'au SOC cible, en finissant 30 min avant la fin des HC |
| Heures pleines | `smart` |
| Heures pleines réservées pour plus tard | `smart_charge` |
| Pilotage coupé ou données manquantes | aucune commande |

### Nuit sur batterie pour faire de la place au soleil

En heures creuses sans recharge au réseau (la nuit, et le week-end entier avec certaines offres), la batterie alimente la maison seulement de ce que le soleil prévu ferait déborder (Configurer → Économie, « Nuit sur batterie », activé par défaut). Vider davantage obligerait à racheter ce kWh au réseau plus tard, au même prix d'heures creuses, avec les pertes de la batterie et son usure : en hiver, la batterie garde donc son énergie pour les heures pleines ; en été, elle se vide la nuit de ce que le soleil remplira.

- **Plancher** : à chaque quart d'heure creux, SEE garde le plus haut de deux valeurs :
  - l'énergie qu'aurait la batterie sans la nuit sur batterie, moins le surplus solaire qui ne rentrerait plus (débordement) d'ici à ce qu'elle se vide d'elle-même (v1.4.9) ;
  - le besoin des prochaines heures pleines (consommation moins solaire prévu, pertes comprises), plus la marge du profil, plus la « réserve gardée la nuit » (2 kWh par défaut), moins le surplus solaire prévu d'ici là.
- **Pilotage** : la batterie est en mode intelligent tant que son niveau est au-dessus du plancher, puis passe en ``smart_charge`` (elle ne se décharge plus, mais stocke encore un éventuel surplus). Aucune écriture du SOC minimum, donc aucune usure de la mémoire de la batterie.
- **Batterie gardée** : si le plancher est au-dessus du niveau, rien ne change par rapport aux versions précédentes.
- **Jamais** pendant une nuit de recharge, une consigne imposée, une charge planifiée (ballon, voiture, gros consommateur) ou sans prévision solaire (``night_on_battery: unavailable``).
- Avec la **réserve** (ci-dessous), la batterie ne descend jamais sous elle pendant les heures creuses.

### Énergie gardée pour un jour rouge Tempo

Avec ha-tarifs-electricite ≥ 1.4.0 et une offre Tempo, SEE lit les couleurs des jours à venir, confirmées ou probables. Quand un jour rouge arrive dans les 2 jours ouvrés (un vendredi, le lundi compte), la batterie ne se décharge plus, en heures pleines bleues ou blanches, sous l'énergie qu'il faudra pendant ce rouge : besoin de ses heures pleines, pertes et marge comprises, moins le soleil prévu d'ici là (garder plus ferait partir ce soleil au réseau). La raison est affichée sur la carte.

- Un rouge **probable** sert seulement à garder l'énergie : il ne fait jamais charger au réseau et ne donne aucun prix.
- La veille, Tarifs annonce la vraie couleur : rouge confirmé, le plan de la nuit le couvre comme d'habitude ; sinon tout revient à la normale.
- Avec une version plus ancienne de Tarifs, rien ne change.

### Prévision solaire mélangée à la moyenne récente

En hiver, la prévision solaire, même corrigée par le niveau et les ombres, fait parfois moins bien que la simple moyenne des derniers jours. Le solaire utilisé vaut donc `w × prévision corrigée + (1 − w) × moyenne réelle des 7 derniers jours` (journées complètes, sans neige), réparti heure par heure selon la forme de la prévision. Le poids `w` est celui qui, sur les 14 derniers jours du journal, aurait donné la plus petite erreur moyenne, entre 0,3 et 1 ; 0,5 tant que moins de 7 jours sont mesurables. Pour les jours à venir, la prévision retenue est la médiane des 3 dernières lectures horaires : un pic isolé ne change pas le plan du soir. Pas de mélange pendant la neige ni quand la correction du solaire est coupée. La confiance et la marge automatique jugent la valeur mélangée. Attributs `blend_*` et `solar_days` de « Production solaire prévue ».

Simulation sur les données réelles de mars à novembre 2026 (offre avec week-ends en heures creuses) : 30,65 € d'électricité achetée au lieu de 121,19 € avec la version précédente.

### Apprentissage gardé d'une version à l'autre

Le journal des prévisions, le niveau et les ombres du solaire et le profil de consommation sont gardés lors d'une mise à jour. Le journal n'est migré que si son format change, et ce qui se relit dans les statistiques est reconstruit au lieu d'être perdu. Depuis la v1.4.9 :

- un saut de compteur (plus de 36 kWh en une heure, par exemple une remise à zéro suivie d'un retour au total) est écarté et les journées touchées sont relues ; une heure sans relevé prend la moyenne de ses voisines (v1.4.10) ;
- une journée marquée « neige » reste comparée si les panneaux ont produit au moins 80 % de la prévision brute ;
- une journée « Je cuisine » (fonction retirée en 1.6.0) reste comparée, sans l'énergie annoncée ;
- une journée dont la prévision a été effacée par une migration est rejouée : profil appris sur les seules données d'avant cette journée, prévision solaire gardée ce soir-là (attribut `replayed` dans les diagnostics) ;
- le capteur de confiance donne `excluded`, le nombre de journées écartées par raison (`weekend`, `snow`, `announced`, `no_forecast`, `incomplete`), affiché sur la carte.

### Réserve, niveau maximum et puissances voulus (1.6.0)

Ces réglages sont dans le bloc « Stockage » de la carte Énergie, et en entités. Ils ne touchent **jamais** au SOC minimum ni maximum des batteries.

- **Réserve** (Oui / Non, et son niveau) : l'énergie que vous voulez garder pour les heures chères. Elle **sert** en heures pleines, ou quand la maison approche de la limite du contrat, même en heures creuses. Sous la réserve, SEE complète **en heures creuses seulement**, le plus tard possible et après avoir compté le soleil attendu. La valeur reste d'un jour à l'autre. « Non » : seul le SOC minimum des batteries compte.
- **Limite du contrat** : avec la réserve et ha-zendure-solarflow-local ≥ 1.8.0, SEE règle la « puissance maximale au compteur » de Zendure à 95 % de la puissance souscrite (8 500 W pour 9 kVA) : les batteries fournissent ce qui dépasse. Une valeur que vous avez choisie dans Zendure n'est jamais remplacée. En triphasé, il faut que Zendure mesure la phase de raccordement.
- **Niveau maximum** : la charge s'arrête là, et le surplus de soleil va au routeur ou au réseau. SEE remet 100 % juste avant les heures creuses du soir (22 h 55 si l'offre n'en a pas). Une charge complète ou une charge demandée passe au-dessus.
- **Puissances maximales** : les batteries ne chargent ou ne fournissent pas plus. **Puissances minimales** : un surplus ou un besoin plus petit laisse la batterie au repos.
- **Batterie sous son SOC minimum** : le soleil la recharge en premier, avant le ballon, puis le réseau dès le début des heures creuses, réserve ou non.

| Offre | Réserve |
| --- | --- |
| Heures pleines / heures creuses, week-end compris | Complétée la dernière nuit d'heures creuses avant les heures pleines |
| Tempo | Pareil chaque nuit ; un jour rouge peut demander plus que la réserve, SEE charge alors ce qu'il faut |
| Base, sans heures creuses | Rechargée par le soleil seulement, jamais par le réseau |

### SOC maximum des batteries

- **Soleil abondant** : si la prévision solaire dépasse ce que la batterie peut stocker sous votre SOC maximum, le SOC maximum passe à 100 % pour la journée, puis revient à votre valeur au début des heures creuses suivantes. La charge réseau ne dépasse jamais votre maximum.
- Vos valeurs sont mémorisées par SEE et restituées quand le pilotage est coupé, au redémarrage et à la suppression de l'intégration. Une valeur rendue reste « en attente » jusqu'à ce que la batterie l'affiche, et elle est renvoyée au plus toutes les 30 minutes. Avant la 1.6.0, la réserve était écrite dans le SOC minimum des batteries : au premier démarrage, SEE leur rend votre réglage.
- Ces réglages sont écrits dans la mémoire de la batterie : au plus une écriture toutes les 30 minutes, sauf pour rendre vos valeurs.

Pendant la charge, la limite de soutirage vaut `puissance souscrite × (1 − marge)`, avec une marge d'au moins 10 % (÷ 3 en triphasé). La batterie la respecte en temps réel : si le four ou le chauffe-eau démarre, elle réduit sa charge aussitôt.

## Entités

| Entité | Rôle |
| --- | --- |
| Pilotage automatique | Coupé, plus aucune commande n'est envoyée |
| Profil de prudence | Prudent, équilibré, économe |
| Seuil de rentabilité | €/kWh, modifiable à chaud |
| Réserve, Niveau de la réserve | Garder ou non un minimum d'énergie, et combien (0 à 100 %) ; valeur gardée d'un jour à l'autre |
| Niveau de charge maximum | Où la charge s'arrête aujourd'hui (10 à 100 %) ; revient seul à 100 % avant les heures creuses du soir |
| Puissances de charge et de décharge minimales et maximales | Bornes voulues en automatique ; 0 W et le maximum de la batterie sont « sans effet ». Les minimales demandent ha-zendure-solarflow-local ≥ 1.9.0 |
| Puissance au tableau | Puissance appelée, avec la puissance souscrite, la marge et l'état des gros consommateurs en attributs |
| Plan de la nuit | Charge, repos, non rentable, rien à couvrir, suspendu, données manquantes ; attributs `reason`, `hourly_plan`, `night_on_battery`, `night_floor_soc`, `tomorrow_need_kwh`, `wear`, `wear_source`, `day_start` et `days` |
| Énergie à charger, SOC cible, Début de charge | Le plan de la nuit |
| Consommation prévue, Besoin en heures pleines, Production solaire prévue | Les prévisions utilisées, sur les **prochaines heures pleines** (attributs `period_start`, `period_end`) : à 6 h, elles portent déjà sur le lendemain |
| Production solaire prévue aujourd'hui / demain | Diagnostic, désactivés par défaut : jour civil, valeur utilisée par le plan, pour comparer au réel |
| Gain prévu, Économies du mois | Ce que ça rapporte. Avec Zendure ≥ 1.7.0, les économies du mois retirent le coût réel de la recharge (réseau au prix de chaque minute, solaire au prix de revente) |
| Coût de recharge du mois | Avec Zendure ≥ 1.7.0 : énergie réseau chargée × prix du moment, remis à zéro le 1er du mois ; kWh réseau et solaire et prix moyen en attributs |
| Coût de l'énergie en stock | Avec Zendure ≥ 1.7.0 : ce qu'a coûté l'énergie dans la batterie (€/kWh), coût une fois rendu, part solaire. Information seulement : aucune décision n'en dépend |
| Début de journée du plan, Heure de début de journée | Où commencent les cases « Plan du jour » et « Plan du lendemain » : fin des heures creuses (défaut), début des heures creuses, minuit ou heure fixe |
| Rendement de la batterie, Fiabilité de la prévision | Diagnostic. Rendement : attributs `provisional` (mesure sur 1,5 à 3 fois la capacité chargée), `ac_rejected` (compteurs côté prise écartés), `cycles` (énergie déjà comptée, `missing_kwh` avant une mesure ordinaire). Fiabilité : `profile_source` (valeur saisie, moyenne de 3 à 6 jours, profil appris) |
| Alerte puissance | Risque de dépasser la puissance souscrite |
| Recalculer | Relance le calcul |

Services : `chef_orchestre_energie.recalculate` et `chef_orchestre_energie.force_night` (charge ou repos imposé pour la nuit en cours ; le pilotage reprend le lendemain). Depuis la 1.6.0 : `force_charge`, `force_heating`, `cancel_forcing` (voir « Charger la batterie, chauffer l'eau ») et `set_card_devices` (appareils montrés par la carte Énergie).

## Carte Énergie

<p align="center"><img src="images/apercu-carte-energie.png" alt="Carte Énergie SEE, thèmes clair et sombre. Aperçu avec des valeurs d'exemple" width="760"></p>

Vue d'ensemble livrée avec l'intégration et chargée toute seule. Une ligne suffit :

```yaml
type: custom:chef-orchestre-energie-card
devices:                       # facultatif, 4 au plus
  - sensor.exemple_puissance   # sinon : bouton « + Appareils » de la carte
```

Refaite en 1.6.0. Les anciennes options (`show_tariff`, `gauge_warn`…) sont acceptées et sans effet : rien à changer dans vos tableaux de bord.

- **En haut** : une alerte s'il y en a une, l'interrupteur « Gestion automatique », le prix du moment avec sa période. Avec **Tempo**, la couleur d'aujourd'hui et celle de demain (confirmée, prévue ou pas encore connue).
- **Commandes** : « Détail du plan », « Conseil du jour », « Charger la batterie », « Chauffer l'eau », « Charger la voiture », et les interrupteurs des batteries et du routeur. Chaque fenêtre se referme sur la carte.
- **Puissance instantanée** : la maison au centre, le soleil, le réseau, les batteries et jusqu'à 4 gros consommateurs. Les points sont plus nombreux et plus rapides quand la puissance monte. Les appareils choisis sont gardés par SEE : les mêmes sur tous vos écrans.
- **Énergie de la journée** : par demi-heure. Au-dessus de zéro, tout ce que donnent le solaire, les batteries et le réseau, y compris ce qui recharge les batteries (1.9.1). Au-dessous (1.9.0), l'énergie mise dans les batteries et celle injectée sur le réseau, à la même échelle. La ligne par-dessus les barres est la consommation de la maison ; son total est écrit en haut. Touchez une barre pour les valeurs. Les compteurs viennent du tableau Énergie de Home Assistant : la partie basse demande un compteur de charge des batteries ou de retour au réseau.
- **Stockage** : niveau, réserve, niveaux et puissances voulus.
- **Routeur** : température du ballon, puissance et énergie routées, ce que SEE en fait et la prochaine chauffe prévue.

Une partie sans source reste vide ou n'apparaît pas (pas de routeur, une seule batterie, offre sans heures creuses).

## Charger la batterie, chauffer l'eau (1.6.0)

Deux demandes qui passent **avant** la gestion automatique, depuis la carte ou par un service. SEE tient l'heure et l'arrêt : vous pouvez fermer la page, et un redémarrage n'y change rien.

- **Charger la batterie** : heure de départ, niveau, puissance (300 W au maximum de la batterie). La carte annonce la fin, l'énergie et le coût, et prévient si c'est en dehors des heures creuses.
- **Surplus solaire seulement** (depuis la 1.7.0) : choisissez l'énergie à utiliser dans la fenêtre « Chauffer l'eau ». Le même choix apparaît dans « Charger la batterie » seulement si le réglage est « Routeur d'abord » : avec « Batteries toujours d'abord », la batterie prend déjà le surplus en premier. Avec ce choix, rien n'est acheté au réseau pour la charge ou la chauffe. La batterie passe avant l'eau quand c'est elle qui est demandée (ou les deux), et l'eau avant la batterie quand elle est demandée seule. Pour l'eau, le routeur règle lui-même la puissance et garde sa limite de température au soleil. Arrêt au plus tard au coucher du soleil ; une demande faite la nuit part au lever.
- **Chauffer l'eau** (routeur F1ATB avec une sonde de température) : heure de départ, température de 30 à 65 °C, puissance. La puissance passe par l'ouverture de la marche forcée du routeur : elle est approximative, et le réglage d'avant est rendu à la fin. Les batteries ne se vident pas dans le ballon, sauf si vous l'avez déclaré « alimenté par les batteries ».
- **Charger la voiture** (depuis la 1.8.0, avec le [suivi de recharge VE](https://github.com/JVmaisGpeur/ha-ev-charge-tracker) 1.7.0 ou plus récent qui commande une prise) : heure de départ, niveau, puissance à la prise si la voiture sait la régler. Avec « Surplus solaire seulement », la voiture prend le surplus avant la batterie et l'eau ; SEE règle sa puissance selon le soleil, et met la charge en pause pendant au moins 10 minutes quand il n'y en a pas assez. Un nuage peut faire acheter un peu de courant pendant quelques minutes. Avec « Solaire et batteries », les batteries aident en plus jusqu'à leur niveau minimum ou jusqu'à la réserve si elle est active ; ce choix passe avant le plan, même s'il gardait leur énergie pour plus tard. L'arrêt passe toujours par le suivi, en douceur. Ce bouton ne dépend pas de « Gestion automatique ».
- **Au-dessus de vos demandes** : la limite du contrat (la chauffe attend si la maison en approche), les limites des batteries et le thermostat du ballon.
- **Fin** : niveau ou température atteints, arrêt demandé, mesure absente plus de 10 minutes, thermostat du ballon coupé, ou 8 heures de chauffe. Un départ manqué de plus de 2 heures est abandonné. Hors fin normale ou annulation, vous êtes prévenu. SEE reprend ensuite sa gestion automatique.

```yaml
action: chef_orchestre_energie.force_charge
data:
  target_soc: 80
  at: "2027-01-16 13:00:00"   # facultatif, sinon tout de suite
  power_w: 1500               # facultatif
---
action: chef_orchestre_energie.force_heating
data:
  temperature: 55
  # device_id : le routeur, s'il y en a plusieurs
---
action: chef_orchestre_energie.force_car_charge
data:
  target_soc: 80
  solar_only: true   # ou battery_help: true, avec l'aide des batteries
  # entity_id : la voiture, s'il y en a plusieurs
---
action: chef_orchestre_energie.cancel_forcing   # what: battery, water, car ; sans rien : toutes
```

## Carte détaillée du plan

<p align="center"><img src="images/apercu-carte-plan.png" alt="Carte détaillée du plan. Aperçu avec des valeurs d'exemple" width="600"></p>

La carte est livrée avec l'intégration et se charge toute seule : Modifier le tableau de bord → Ajouter une carte → « SEE ».

```yaml
type: custom:chef-orchestre-card
name: Batteries            # facultatif
show_chart: true           # graphique des 48 h à venir
show_modes: true           # frise des modes prévus
show_settings: true        # réglages rapides
show_days: true            # plan du jour et plan du lendemain
```

Elle montre le plan de la nuit et sa raison, la nuit sur batterie (« Heures creuses : la batterie fait de la place au soleil, jusqu'à 47 % »), le rendement et l'usure utilisés, les chiffres clés (énergie à charger, SOC cible, heure de début, gain prévu, économies du mois), le SOC simulé et les prix sur 48 h avec les heures creuses, la frise des modes, les alertes, les cases « Plan du jour » et « Plan du lendemain » (charge prévue, réserve, niveau des batteries au début, au plus bas et à la fin, énergie et coût estimé de la charge), et les réglages rapides (profil de prudence, seuil de rentabilité, début de journée, recalcul). Chaque bloc a son bouton « i ». Elle suit la langue et le thème de Home Assistant.

## Gros consommateurs

Chauffe-eau, PAC, VE… déclarés dans les options avec leur puissance, et si possible un capteur de puissance ou une entité marche/arrêt, un capteur d'énergie et une plage habituelle (`23:00-02:00`). Ils ne sont **jamais coupés** : ils servent à avancer l'heure de début de charge, et à vous prévenir s'ils risquent de dépasser la puissance souscrite. La puissance se saisit en kW.

**Alimenté par les batteries** (oui par défaut) : mettez « non » pour qu'un appareil, par exemple le chauffe-eau, ne soit jamais alimenté par les batteries. Quand il est en marche, SEE indique sa puissance à Zendure (« Puissance à ne pas couvrir ») : les batteries couvrent le reste de la maison, l'appareil prend le solaire ou le réseau. Son énergie sort aussi du besoin que le plan du soir fait couvrir aux batteries. Nécessite ha-zendure-solarflow-local 1.6.0 ou plus récente et un capteur de mise en route.

### Voiture : charge programmée ou en cours (v1.4.11)

Si le suivi de recharge VE (1.5.0 ou plus récent pour les charges programmées) est installé, SEE lit chaque voiture et met sa charge dans le plan. SEE ne commande la voiture que si vous le demandez avec « Charger la voiture » (1.8.0) :

- **en heures creuses**, la charge compte dans la puissance tirée du réseau, comme un gros consommateur : la recharge des batteries ralentit pour ne pas dépasser la puissance visée, et la nuit sur batterie ne vide pas les batteries dans la voiture (au prix creux, ce serait de l'énergie rachetée plus tard avec des pertes) ;
- **en heures pleines**, l'énergie que les batteries peuvent fournir est gardée pour cette heure-là (elle entre dans le besoin de la nuit) ; au-delà de leur puissance, le réseau complète ; le soleil du moment couvre d'abord la voiture.

La fenêtre va de l'heure de début à la fin estimée par le suivi (énergie ÷ puissance apprise), jamais après l'heure de fin choisie. Sans estimation, SEE suppose 2,3 kW, et 4 heures si l'énergie n'est pas connue (« durée supposée »). Une ligne « voiture » saisie dans les gros consommateurs est remplacée par le suivi sur ces créneaux. Attribut `ev_charges` du plan et ligne « Voiture » sur la carte, avec son « i ». Sans suivi de charge, rien ne change.

## Routeur solaire F1ATB

Avec [ha-routeur-f1atb](https://github.com/JVmaisGpeur/ha-routeur-f1atb), SEE arbitre entre ballon et batteries. Si l'intégration a déjà des routeurs, l'assistant les liste directement, cochés : vous décochez ceux à ne pas piloter. Chaque routeur retenu devient un gros consommateur que les batteries n'alimentent pas.

- **Batteries toujours d'abord** (par défaut) : le routeur est verrouillé (SEE prend son mode et le met à l'arrêt, renouvelé toutes les 15 minutes ; rendu aussitôt au déverrouillage) tant que les batteries peuvent prendre le surplus. Il est libéré, après 2 minutes, quand elles sont pleines ou qu'elles chargent à au moins 95 % de leur puissance maximale avec du surplus qui part au réseau ; il est reverrouillé dès qu'elles se déchargent ou que leur charge passe sous 80 %.
- **Routeur d'abord** : le ballon chauffe en premier ; les batteries ne chargent que ce qu'il n'absorbe pas, jusqu'à ce qu'il soit chaud.
- Pendant une plage ON du routeur (chauffe en heures creuses), les batteries ne se déchargent pas. La plage est bloquée si le ballon est déjà chaud ou si le soleil de demain suffit.
- La chauffe prévue en heures creuses est comptée dans le plan de la nuit : la charge des batteries tient compte de sa puissance pour ne pas dépasser la puissance souscrite. Une note sous le routeur, dans la carte Énergie, dit ce que SEE a prévu.
- Option « SEE peut déplacer la chauffe en heures creuses » (Configurer → Routeurs solaires, désactivée par défaut) : si la plage ON dépasserait la puissance souscrite ou tombe pendant la charge des batteries (charge programmée, charge complète, calibration), SEE bloque la plage du routeur et chauffe lui-même le ballon (marche forcée) à un autre moment des mêmes heures creuses, pendant la même durée, jusqu'à la température de la plage.
- Si les batteries se déchargent pendant que le routeur chauffe, plus de 2 minutes, le routeur est délesté (sauf exception été : batteries au-dessus de 90 % et soleil de demain suffisant).
- Quand le routeur l'expose, son seuil Pw est vérifié chaque heure : il doit être au moins 20 W sous la cible des batteries (par exemple −20 W).
- Jamais d'écriture permanente dans le routeur ; il ne prend la main que sur votre accord. Routeur hors ligne, ou réglé sur « Affichage seulement » dans sa carte : aucune commande, et la protection passe par la puissance à ne pas couvrir de Zendure.

## Charge complète et calibration

D'après le support Zendure, les batteries peuvent lancer une calibration automatique du niveau de charge après environ 30 jours sans charge à 100 %. Elle cherche à remplir la batterie, avec le solaire ou à défaut le réseau, et peut s'interrompre puis reprendre. Une charge à 100 % une à deux fois par mois suffit en général à l'éviter ; une décharge complète n'est pas un entretien et use la batterie ; pendant une calibration, laissez l'appareil sous tension, avec une limite de charge à 100 % et aucune puissance de sortie bloquée à 0 W. Si une calibration reste bloquée, contactez le support Zendure (modèle, numéro de série, versions, historique du SOC).

SEE compte les jours depuis la dernière charge complète de chaque batterie (capteur « Charge complète »). À partir de 20 jours (réglable dans Avancé), il programme une charge à 100 % : un jour de soleil si la prévision suffit, sinon la nuit d'heures creuses la moins chère, en évitant les veilles de jour Tempo blanc ou rouge. Pendant une calibration, il la laisse aller au bout. La liste « Charge complète » (carte, entité, service `chef_orchestre_energie.full_charge`) permet de choisir : Automatique, Au prochain jour de soleil, Cette nuit, Maintenant, À la date choisie, Ignorer pour ce cycle.

### Reporter, choisir la date et la puissance (1.4.12)

- **À la date choisie** : date et heure de départ (carte, entité « Départ de la charge complète », champ `at` du service). D'ici là, aucune charge complète automatique : c'est aussi la façon de reporter celle de cette nuit. À l'heure dite, la charge part du réseau, même en heures pleines, jusqu'à 100 %. « Automatique » annule.
- **Puissance** : de 300 W au maximum des batteries (entité « Puissance de la charge complète », champ `power_w`), avec ha-zendure-solarflow-local ≥ 1.6.0. Elle vaut pour « Maintenant », « Cette nuit » et « À la date choisie ». Une charge automatique repasse en pleine puissance si la vôtre ne permet pas de finir en heures creuses. La limite de soutirage passe toujours avant.
- La carte montre l'énergie, le coût et l'heure de fin estimés avant de valider, et prévient si la charge tombe en heures pleines ou après la date où les batteries peuvent lancer seules leur calibration.
- Si le pilotage est coupé ou Home Assistant arrêté à l'heure choisie, SEE attend 2 heures au plus, puis revient en automatique et prévient. Une charge déjà partie reprend après un redémarrage.
- Une calibration lancée par la batterie elle-même ne peut être ni lancée ni reportée par SEE.

```yaml
action: chef_orchestre_energie.full_charge
data:
  when: scheduled
  at: "2027-01-16 13:00:00"
  power_w: 1500
```

## Choisir ce qui est piloté

L'interrupteur général « Pilotage automatique » arrête tout. Sous lui, « Pilotage des batteries » et un « Pilotage du routeur » par routeur permettent de laisser une partie en autonome ; rallumé, l'interrupteur général retrouve ces choix.

## Mise à jour et suppression

- **À la mise à jour**, SEE retire seul ses réglages devenus inutiles ; vos réglages et ce qu'il a appris sont gardés. Si un script ou une automatisation appelle un service qui n'existe plus, Réparations le nomme : à vous de le supprimer, SEE ne modifie jamais ce que vous avez créé. Le message part seul ensuite.
- **À la suppression** (Paramètres → Appareils et services → SEE → ⋮ → Supprimer), les batteries et le routeur retrouvent leur gestion, puis les entités, les données enregistrées et les messages de SEE sont effacés. Désinstallez ensuite l'intégration dans HACS, et retirez ses cartes de vos tableaux de bord.

## Diagnostics

Paramètres → Appareils et services → SEE → ⋮ → **Télécharger les diagnostics** : journal des prévisions (prévu et réel jour par jour), profil de consommation, niveau et ombres du solaire, mélange avec la moyenne récente, rendement, plan en cours et sources trouvées. De quoi juger le modèle sans lire `.storage`. Rien n'est envoyé : le fichier n'est créé que sur demande. Noms d'entités, identifiants d'appareils, service de notification et noms des consommateurs sont masqués, mais ce sont les données de votre maison : relisez le fichier avant de le partager.

## Notifications

Choisissez un service `notify.*` et le niveau : plan du soir et alertes, alertes uniquement, ou aucune. Les messages suivent la langue de Home Assistant.

## Messages et assistant IA (1.5.0)

Configurer → **Messages**. Tout est désactivé tant que vous ne l'activez pas.

- **Conseil du matin** : à l'heure choisie (07:30 proposé) ou au lever du soleil, les jours choisis. Soleil prévu, créneau conseillé pour les appareils à départ différé (au moins une heure avec un surplus solaire moyen de 600 W), jour rouge Tempo, charge de la nuit, charge de la voiture. Option « seulement les jours où il y a quelque chose à faire » : pas de message un jour sans soleil ni rien à décaler. Le dernier conseil est dans le capteur « Conseil du jour » et en haut de la carte. Les 7 derniers conseils envoyés se relisent dans la carte, bouton « Conseils reçus » (1.5.2).
- **Bilan du mois** : le 1er à 8 h 05, pour le mois écoulé : énergie achetée et son coût (prix heure par heure de Tarifs), part du soleil, économies de la batterie, comparaison avec le même mois de l'an dernier, et l'économie possible avec une autre offre si Tarifs l'a calculée. Gardé dans le capteur « Bilan du mois » (texte complet en attribut) et derrière le lien « Bilan du mois » de la carte.
- **Appareil qui dérive** : chaque jour à 8 h 05, chaque gros consommateur avec un compteur d'énergie et chaque appareil du tableau Énergie de Home Assistant est comparé : 30 derniers jours contre la même période de l'an dernier (sinon la moyenne des 3 mois précédents). Alerte au-delà de +20 % et +5 kWh, une fois par appareil et par mois au plus. Pour le chauffage et la pompe à chaleur, l'écart est ramené aux degrés-jours si un capteur de température extérieure est donné (Configurer → Sources). Les causes proposées sont des pistes, pas un diagnostic.
- **Rédaction par l'IA** (facultatif) : choisissez une entité de tâche IA de Home Assistant (`ai_task`, Home Assistant 2025.8 ou plus récent ; Google, OpenAI, Anthropic, Ollama…). L'IA ne décide de rien et ne commande rien : elle met en phrases des chiffres que SEE a calculés. SEE relit sa réponse : un chiffre absent des données, une erreur ou plus de 30 secondes, et c'est le texte fixe qui part, avec un message dans le journal. Sans IA, les mêmes messages partent avec un texte fixe.
- **Données anonymisées** : même avec un modèle installé dans la maison, seuls des chiffres arrondis (0,1 kWh, 0,10 €) partent vers l'IA. Les appareils sont remplacés par un repère (`[APPAREIL_1]`) et une catégorie générique (« climatisation », « réfrigérateur »… choisie sur chaque gros consommateur, devinée d'après le nom pour le tableau Énergie). Jamais envoyés : noms des appareils et des pièces, personnes, nom du lieu, position, fournisseur et nom commercial de l'offre (remplacés par « offre Tempo », « offre heures pleines / heures creuses »…), adresses e-mail, numéros de téléphone ou de compteur. Avant chaque envoi, SEE cherche ces noms dans les données : s'il en trouve un, rien n'est envoyé et le texte fixe part. Les vrais noms sont remis dans le message une fois revenu à la maison. Le journal en mode débogage montre exactement ce qui a été envoyé.
- **SMS ou notification** : choisissez un canal SMS (entité de notification, ou ancien service comme `notify.free_mobile`) et l'écran suivant règle le canal de chaque type de message : conseil, bilan, dérive, plan de la nuit, alertes. Notification, SMS ou les deux ; un SMS fait 300 caractères au plus (le bilan y est résumé avec « Détail dans l'application »). Sans canal SMS, ce choix n'apparaît pas.
- **Essayer tout de suite** : action `chef_orchestre_energie.send_message` (`message: morning`, `monthly` ou `drift`).
- **Questions à l'assistant** : SEE déclare l'API « Énergie – SEE » ; ajoutez-la à votre agent de conversation (Paramètres → Assistants vocaux → agent → contrôle de Home Assistant). Outils en lecture seule : `plan_de_la_nuit`, `cout` (période, appareil facultatif), `production`, `conseil_du_jour`, `comparatif_offres`. Ils ne commandent rien ; leurs réponses sont anonymisées de la même façon (un appareil nommé dans la question est rendu par sa catégorie).

Pas encore fait : l'analyse de la neige sur l'image de la caméra par une IA de vision.

## Limites connues

- Un jour spécial non confirmé (`jour_special_confirme: false`) est calculé avec le prix d'un jour normal, puis recalculé dès la confirmation (le plan est relancé toutes les 15 minutes).
- Une couleur Tempo inconnue prend la couleur supposée dans les options (blanc par défaut), puis le plan est recalculé à l'annonce.
- La consommation apprise ne tient pas encore compte de la température extérieure.
- Les 3 premiers jours, la consommation vient de la valeur saisie à l'installation ; de 3 à 6 jours complets, de leur moyenne réelle (gros consommateurs exclus retirés) ; ensuite, du profil appris heure par heure.

## Interface pour les autres intégrations

### Ce que SEE expose

L'interrupteur **Pilotage automatique** (`switch`, `translation_key: auto_control`) est l'entité stable à détecter. Ses attributs :

| Attribut | Contenu |
| --- | --- |
| `controlled_device_id` | Appareil piloté (batterie ou Groupe) |
| `controlled_device_ids` | Appareils réellement pilotés : batterie ou Groupe et ses membres (si le pilotage des batteries est actif), routeurs dont il a la main |
| `controlled_entities` | Entités que SEE commande : mode, limite de soutirage, SOC cible, plafonds et puissance à ne pas couvrir (Zendure ≥ 1.6.0), et SOC min/max de chaque batterie |
| `interface_version` | `1` |

Quand le pilotage est actif, il se déclare aussi auprès de ha-zendure-solarflow-local (≥ 1.5.0) par le service `zendure_local.set_external_control` (`device_id`, `active`, `controller`, `controlled_keys`), à l'activation puis toutes les 15 minutes, et retire sa déclaration quand le pilotage est coupé. Sans renouvellement pendant 30 minutes, la carte Zendure réaffiche seule tous ses réglages. Avec une version plus ancienne de Zendure, rien n'est déclaré et le reste fonctionne.

### Ce qu'il lit

SEE ne lit les autres intégrations que par leurs contrats publics :

- ha-tarifs-electricite (clés en français) : service `tarifs_electricite.previsions` (et son champ `couleurs_tempo` avec Tarifs ≥ 1.4.0), capteurs `puissance_souscrite`, `offre`, `prix_actuel`, `tempo_demain` ; `prix_revente` (≥ 1.2.0) s'il existe, 0 sinon ;
- ha-zendure-solarflow-local (clés en anglais) : `operating_mode`, `import_limit`, `charge_target_soc`, `electric_level`, `usable_capacity`, `available_energy`, `missing_energy`, `battery_power`, `max_charge_power`, `max_discharge_power`, `regulation_state`, et par batterie `min_soc` et `soc_set` (sans eux, le SOC maximum n'est pas relevé les jours de soleil, avec une alerte dans Réparations) ; en 1.6.0, `charge_power_limit`, `discharge_power_limit`, `excluded_power` et par batterie `calibrating`, détectés par leur présence ; en 1.8.0, `peak_limit` (limite du contrat) ; en 1.9.0, `charge_power_min`, `discharge_power_min` ; compteurs `energy_charged`, `energy_discharged`, `energy_grid_input`, `energy_output_home` (rendement côté prise) ; en 1.7.0, `energy_charged_grid`, `energy_charged_solar`, `stored_energy_grid` (attribut `initial_share`), `stored_energy_solar` et `stored_solar_share`, facultatifs ;
- Suivi de recharge VE (domaine `ev_charge_tracker`), s'il est installé, par appareil et `translation_key` : `en_charge` (attribut `plug_power_entity`), `depart_programme` (≥ 1.5.0 ; attributs `end_time`, `energy_kwh`, `duration_min`, `power_w`), `energie_restante`, `duree_restante`, `arret_programme` ;
- Rentabilité solaire (domaine `solar_payback`), si elle est installée : `cycle_wear` (≥ 1.0.5) de chaque batterie (moyenne pondérée par l'attribut `usable_capacity`) ;
- ha-routeur-f1atb ≥ 1.1.0 (domaine `f1atb_routeur`) : services `set_external_control` (clé `mode` seulement) et `set_mode` (avec `controller`) ; entités `routed_power`, `routed_energy_total`, `water_temperature`, `target_reached`, `connected`, `control_enabled`, `status`, `water_heater_power` (`force_opening`, `load_power`, `on_slot_active`, `routing_power_threshold` lues si elles existent).

Les clés techniques de SEE (entités, valeurs, attributs, services) sont en anglais ; les noms affichés sont traduits.

## Licence

MIT © JVmaisGpeur
