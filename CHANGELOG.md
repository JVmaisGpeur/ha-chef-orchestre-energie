# Changelog

## 1.9.1 – 31/12/2026

- **« Énergie de la journée » : les barres du haut montrent tout ce qui arrive.** Le réseau et le solaire y sont comptés en entier, y compris ce qui recharge les batteries ou part au réseau. Avant, seule la part utilisée par la maison était montrée : pendant une recharge, la barre des batteries semblait plus grande que celle du réseau ou du solaire qui les remplissait.
- **Ligne par-dessus les barres** : la consommation de la maison, par demi-heure. Elle prend la couleur du texte de votre thème : claire sur fond sombre, foncée sur fond clair. Son total reste écrit en haut du graphique, avec le mot « Maison ».
- Les totaux depuis minuit et le détail d'une barre donnent la maison, les entrées et les sorties sur trois lignes.
- Rien à nettoyer : aucune entité ni aucun réglage n'est ajouté ou retiré.

## 1.9.0 – 31/12/2026

- **« Énergie de la journée » montre aussi ce qui sort de la maison.** Sous la ligne de zéro : l'énergie mise dans les batteries et l'énergie injectée sur le réseau, utile avec un contrat de rachat. L'échelle est la même des deux côtés.
- **Mêmes couleurs que le tableau Énergie de Home Assistant** : solaire orange, batterie turquoise, réseau bleu, mise en batterie rose, injection violette. Si votre thème change ces couleurs, le graphique les suit. Les batteries restent regroupées.
- Les totaux depuis minuit et le détail d'une barre donnent aussi ces deux valeurs.
- Rien à régler : les compteurs sont lus dans le tableau Énergie de Home Assistant. Sans compteur de charge ni de retour au réseau, le graphique reste comme avant.
- Le total affiché en haut du graphique reste celui de la maison seule.
- **Touche Retour plus visible** : dans toutes les fenêtres de la carte, elle est bleue avec une flèche vers la gauche.
- **Lecture sur iPhone** : la fenêtre « Détail du plan » ne remonte plus en haut à chaque nouvelle mesure. Un défaut du moteur de Safari remettait le défilement à zéro ; les deux cartes n'utilisent plus le réglage en cause, et un essai avec ce moteur le vérifie à chaque version.
- Rien à nettoyer : aucune entité ni aucun réglage n'est ajouté ou retiré.

## 1.8.0 – 29/12/2026

- **Nouveau bouton « Charger la voiture »** dans la carte Énergie, sur le modèle de « Chauffer l'eau » : heure de départ, niveau voulu, puissance à la prise. Il apparaît avec le suivi de recharge VE 1.7.0 ou plus récent, quand celui-ci commande une prise. SEE ne lance jamais une charge de lui-même.
- **« Surplus solaire seulement »** pour la voiture, si sa puissance se règle : SEE suit le soleil, passe la voiture avant la batterie et l'eau, et met en pause quand il n'y a pas assez de surplus. Les batteries ne se vident pas dans la voiture. Un nuage peut faire acheter un peu de courant pendant quelques minutes.
- **« Solaire et batteries »** : les batteries aident la voiture jusqu'à leur niveau minimum, ou jusqu'à la réserve si elle est active. Ce choix passe avant le plan. Ensuite, la voiture prend seulement le surplus.
- **Limite du contrat** : la puissance de la voiture baisse, puis la charge attend si ce n'est pas assez. Elle reprend seule.
- **Arrêt en douceur** : SEE passe par le suivi de recharge, qui arrête la voiture avant de couper la prise. Une prise coupée à la main n'est jamais rallumée.
- Une charge prévue avec ce bouton entre dans le plan, avec sa durée à la puissance choisie.
- Action `force_car_charge`, et `car` dans `cancel_forcing`.
- Nettoyage : rien n'est à retirer. Si SEE est supprimé pendant une charge au surplus, cette charge est arrêtée pour ne pas continuer au réseau.

## 1.7.1 – 26/12/2026

- **Fenêtre « Charger la batterie » plus simple.** Le choix « Énergie » (« Solaire et réseau » ou « Surplus solaire seulement ») n'y est plus affiché quand les batteries passent avant le routeur : elles prennent déjà le surplus en premier, sans rien demander. Il reste affiché avec le réglage « Routeur d'abord », où il fait passer la batterie avant l'eau pour une fois.
- La fenêtre « Chauffer l'eau » ne change pas.
- L'action `force_charge` garde son champ facultatif `solar_only` : vos automatisations continuent de fonctionner. Une charge au surplus en cours pendant la mise à jour va à son terme et peut toujours être arrêtée depuis la carte.
- Rien à nettoyer : aucune entité ni aucun réglage n'est retiré.

## 1.7.0 – 26/12/2026

- **« Charger la batterie » et « Chauffer l'eau » avec le surplus solaire seulement.** Un nouveau choix « Énergie » dans les deux fenêtres de la carte : « Solaire et réseau » (comme avant) ou « Surplus solaire seulement ». Rien n'est alors acheté au réseau pour la charge ou la chauffe.
  - Batterie : elle prend le surplus avant le chauffe-eau, jusqu'à la puissance choisie ; le reste va à l'eau. En dehors du surplus, la batterie alimente la maison comme d'habitude.
  - Eau : le chauffe-eau prend le surplus avant les batteries, qui ne se vident pas dans le ballon. Le routeur suit le surplus et règle lui-même la puissance ; il garde sa propre limite de température au soleil. Ses plages de chauffe au réseau sont bloquées pendant ce temps, sauf pour l'hygiène.
  - Les deux demandés ensemble : la batterie d'abord, puis l'eau.
  - Arrêt au niveau ou à la température voulus, et au plus tard au coucher du soleil. Une demande faite la nuit part au lever du soleil.
- Actions `force_charge` et `force_heating` : nouveau champ facultatif `solar_only`. Sans lui, rien ne change pour vos automatisations.
- Rien à nettoyer : aucune entité ni aucun réglage n'est retiré. Une demande en cours pendant la mise à jour continue comme avant.

## 1.6.2 – 26/12/2026

- **Correction : recharge de nuit refusée à tort.** SEE comptait comme usure le « coût de stockage » de la Rentabilité solaire. Après 30 jours de mesures, ce coût suit l'usage réel et bondit quand la batterie sert peu : aucune recharge en heures creuses ne paraissait plus rentable, et la batterie servait encore moins. SEE lit maintenant l'**usure par kWh restitué** (`cycle_wear`), qui ne dépend que du prix, de la capacité et des cycles garantis.
- **Demande la Rentabilité solaire 1.0.5.** Avec une version plus ancienne, ou si son capteur manque, la valeur saisie dans Configurer → Économie est utilisée. La marge de prévision, qui tient compte de l'usure, est corrigée du même coup.
- L'usure saisie se règle au millième d'euro. Une usure saisie à la main reste en place : pour revenir à la lecture automatique, choisissez « Lue dans la Rentabilité solaire ».
- Rien à nettoyer : aucune entité ni aucun réglage n'est retiré.

## 1.6.1 – 25/12/2026

Nettoyage automatique : une mise à jour ou une suppression ne laisse plus rien d'inutile.

- **Scripts et automatisations à supprimer** : ceux qui appellent encore le service `plan_usage`, retiré en 1.6.0 (« Je cuisine »), sont nommés dans Réparations. SEE ne les modifie jamais ; une fois supprimés, le message part seul dans le quart d'heure.
- **Réglages inutiles retirés** : les seuils orange et rouge de l'ancienne jauge ne sont plus demandés dans Configurer → Puissance, puisque la nouvelle carte n'a plus de jauge ; l'ancienne valeur de départ de la réserve est effacée des options après avoir été reprise. Vos autres réglages et l'apprentissage sont gardés.
- **À la suppression de SEE**, ses données enregistrées et ses messages dans Réparations sont effacés avec ses entités.
- **Retiré** : les attributs `gauge_warn` et `gauge_crit` du capteur de puissance au tableau.

## 1.6.0 – 25/12/2026

Nouvelle carte Énergie, réserve choisie, et deux boutons pour charger la batterie ou chauffer l'eau quand vous le voulez.

- **Carte Énergie refaite** : prix et période (couleurs Tempo d'aujourd'hui et de demain), flux avec la maison au centre et jusqu'à 4 appareils, énergie de la journée par demi-heure selon sa provenance, stockage, routeur avec la température du ballon. Les autres cartes s'ouvrent en fenêtre et se referment dessus. Elle s'adapte aux offres heures creuses, Tempo, Base ou à prix dynamique. Même nom dans vos tableaux de bord ; les anciennes options sont sans effet.
- **Réserve** : un minimum d'énergie gardé pour les heures chères, utilisé aussi près de la limite du contrat, complété en heures creuses seulement. **Désactivée à la mise à jour** : activez-la dans la carte. Elle n'écrit plus rien dans le SOC minimum des batteries.
- **Limite du contrat** : avec la réserve et Zendure local ≥ 1.8.0, les batteries fournissent ce qui dépasse 95 % de la puissance souscrite.
- **Niveau maximum** pour laisser du soleil au ballon, remis à 100 % avant les heures creuses du soir. **Puissances minimales et maximales** de charge et de décharge (minimales : Zendure local ≥ 1.9.0).
- **« Charger la batterie » et « Chauffer l'eau »** : heure de départ, niveau ou température, puissance ; prioritaires sur la gestion automatique, sous la limite du contrat. Services `force_charge`, `force_heating`, `cancel_forcing`.
- **Batterie sous son SOC minimum** : le soleil la recharge en premier, puis le réseau dès les heures creuses.
- **Retiré** : « Je cuisine » et le service `plan_usage` (une automatisation ou un script qui l'appelle est à supprimer) ; la réserve des nuits non rentables, remplacée par la nouvelle ; les attributs du plan `reserve_from`, `reserve_until`, `applied_min_soc`, `usage_plans`.

## 1.5.2 – 17/12/2026

- **Conseils reçus dans la carte** : les 7 derniers conseils du jour envoyés en notification restent consultables dans la carte (bouton « Conseils reçus », avec date et heure), même quand le conseil d'un jour suivant est calculé sans être envoyé. Sous le conseil du jour, la carte indique s'il a été envoyé et à quelle heure, ou pourquoi il ne l'a pas été. Nouveaux attributs `sent_at` et `received` du capteur « Conseil du jour ».

## 1.5.1 – 17/12/2026

- **Journal plus lisible** : quand l'IA ne répond pas, l'avertissement tient sur une ligne et donne la cause (« quota de l'IA dépassé », « accès refusé », « délai dépassé »…) au lieu de recopier toute la réponse d'erreur du fournisseur. Le détail complet reste visible en mode débogage. Le texte fixe part toujours à la place.

## 1.5.0 – 16/12/2026

SEE parle : conseil du matin, bilan du mois, appareil qui dérive, questions à l'assistant (spécification 1.7.0). Comprend les corrections de la 1.4.14.

- **Configurer → Messages** : conseil du matin (heure choisie ou lever du soleil, jours choisis, seulement les jours où il y a quelque chose à faire), bilan du mois le 1er, alertes « appareil qui dérive » (+20 % et +5 kWh sur 30 jours, une fois par appareil et par mois). Tout est désactivé par défaut.
- **Rédaction par l'IA de Home Assistant** (entité `ai_task`, facultative) : l'IA met en phrases les chiffres de SEE, ne décide et ne commande rien. Réponse relue : un chiffre inventé, une erreur ou plus de 30 s, et le texte fixe part, avec un message dans le journal.
- **Données anonymisées** avant tout envoi à l'IA : repères `[APPAREIL_n]` et catégories génériques (nouveau champ « Catégorie envoyée à l'IA » sur chaque gros consommateur), aucun nom d'appareil, de pièce, de personne, de lieu ou de fournisseur, aucune coordonnée, chiffres arrondis ; contrôle des noms connus avant l'envoi. Les vrais noms sont remis à la maison.
- **SMS ou notification** pour chaque type de message, y compris le plan de la nuit et les alertes des versions précédentes ; SMS de 300 caractères au plus.
- **Capteurs « Conseil du jour » et « Bilan du mois »**, ligne et lien sur la carte avec leur « i ».
- **API « Énergie – SEE »** pour les agents de conversation : `plan_de_la_nuit`, `cout`, `production`, `conseil_du_jour`, `comparatif_offres`, en lecture seule.
- **Action `send_message`** pour envoyer un message tout de suite.
- Pas encore fait : l'analyse de la neige par une IA de vision.

## 1.4.14 – 16/12/2026

- **Neige : votre réponse décide toujours en premier.** Les boutons « Neige sur les panneaux » et « Panneaux dégagés » de la carte l'emportent maintenant quel que soit l'ordre des signes choisi dans Configurer → Sources. Avant, une météo placée devant la réponse décidait seule et les boutons semblaient sans effet.
- **« Panneaux dégagés » ne cache pas la neige encore annoncée** : la réponse vaut pour la neige déjà tombée ; si la météo annonce encore de la neige, ce sont les autres signes qui décident.
- **Niveau du soleil appris sur les jours clairs** : le facteur qui corrige la prévision solaire est calculé sur les jours où la production a atteint au moins 60 % de la prévision corrigée (14 derniers jours). Un brouillard de vallée ou des nuages que la météo n'avait pas vus ne font plus baisser la prévision des jours suivants. Avec moins de 3 jours clairs, tous les jours comptent, comme avant.

## 1.4.13 – 14/12/2026

- **Dernière charge complète avec une seule batterie** : la carte SEE — Énergie montre maintenant la ligne « Charge complète » et son menu (lancer, reporter, puissance) même sans groupe de batteries. Avant, elle n'existait que sur les lignes détaillées des groupes.
- **Date affichée** : « Charge complète le 02/11 (il y a 12 j) », avec une ou plusieurs batteries. Tant qu'aucune charge à 100 % n'a été vue, la carte le dit au lieu de compter depuis l'installation comme si elle avait eu lieu.

## 1.4.12 – 13/12/2026

Le Chef d'orchestre énergie devient **SEE – Superviseur d'énergie électrique**, et la charge complète se choisit.

- **Charge complète à la date choisie** : date et heure de départ, depuis la carte, l'entité « Départ de la charge complète » ou le service `full_charge` (`when: scheduled`, `at`). C'est aussi la façon de reporter une charge automatique : d'ici là, il n'y en a plus. Une charge partie va jusqu'à 100 %, même après un redémarrage ; une date manquée de plus de 2 heures n'est pas rattrapée, vous êtes prévenu.
- **Puissance de la charge complète** : de 300 W au maximum des batteries (entité « Puissance de la charge complète », champ `power_w`), avec ha-zendure-solarflow-local ≥ 1.6.0. Une charge automatique repasse en pleine puissance si la vôtre ne suffit pas à finir en heures creuses.
- **Estimation avant de valider** : énergie, coût, heure de fin, part en heures pleines, et alerte si la date dépasse celle où les batteries peuvent lancer seules leur calibration. Le plan heure par heure montre maintenant la charge immédiate ou programmée. « Cette nuit (calibration) » devient « Cette nuit, à 100 % » : c'est une précaution, pas une calibration.
- **Nouveau nom** : textes, cartes, notifications et titre de l'entrée (s'il valait encore l'ancien nom). Le domaine, les entités, les cartes `custom:chef-orchestre-…`, les services et le dépôt ne changent pas : rien à refaire.
- Corrigé : après une charge complète lancée en journée, la recharge de la nuit suivante pouvait partir dès le début des heures creuses au lieu de l'heure prévue.

## 1.4.11 – 13/12/2026

Le Chef tient compte de la voiture.

- **Charge de voiture dans le plan** : avec le suivi de recharge VE, une charge programmée (≥ 1.5.0) ou en cours entre dans le plan. En heures creuses, elle compte dans la puissance tirée du réseau : la recharge des batteries reste sous la puissance visée et la nuit sur batterie ne vide pas les batteries dans la voiture. En heures pleines, l'énergie que les batteries peuvent fournir est gardée pour cette heure-là. Fenêtre estimée par le suivi (énergie, durée, puissance), jamais après l'heure de fin ; sinon 2,3 kW et 4 heures supposés.
- Attributs `ev_charges`, `ev_battery_kwh`, `ev_grid_kwh` du plan ; ligne « Voiture » sur la carte avec son « i ». Le plan est refait quand une charge est programmée, démarre ou s'arrête.
- Sans suivi de charge, rien ne change. Une ligne « voiture » des gros consommateurs est remplacée par le suivi sur les créneaux qu'il connaît.

## 1.4.10 – 06/12/2026

Deux corrections vues sur la première nuit en 1.4.9.

- **Plus de changement de mode inutile au plancher** : quand la batterie était pile à son plancher de nuit sur batterie, le SOC arrondi à 0,1 % la faisait passer juste au-dessus ; le mode alternait entre `smart` et `smart_charge` à chaque quart d'heure (une commande aux batteries à chaque fois, pour une énergie infime). Le plancher est maintenant calculé sur l'énergie simulée non arrondie.
- **Heure manquante complétée** : une journée à laquelle il manque une heure de relevé (saut de compteur écarté, coupure) gardait 0 pour cette heure, en soleil comme en consommation, ce qui aurait fait croire à une ombre et sous-estimé le besoin. L'heure prend maintenant la moyenne de ses voisines. Journal version 4 : les 35 dernières journées fermées sont relues dans les statistiques.

## 1.4.9 – 05/12/2026

Ne plus vider la batterie pour rien, ne plus perdre de journées d'apprentissage.

- **Nuit sur batterie pour faire de la place au soleil (N1)** : en heures creuses sans recharge, la batterie ne se vide plus que de ce que le soleil prévu ferait déborder. Avant, elle se vidait jusqu'au besoin des prochaines heures pleines, même quand tout le soleil aurait tenu dans la batterie : avec une offre où le week-end est en heures creuses, l'énergie prise le samedi devait être rachetée au réseau pour les heures pleines suivantes, au même prix, avec les pertes et l'usure en plus. En été (batterie pleine, soleil abondant), rien ne change. Textes du réglage et de la carte réécrits.
- **Sauts de compteur écartés (N2a, N2b)** : une valeur horaire de plus de 36 kWh (remise à zéro d'un compteur puis retour au total, par exemple) n'est plus comptée comme réelle, pour aucun compteur. Journal version 3 : les journées touchées sont relues dans les statistiques et le pic de production est recalculé (un pic faux désactivait le signe « production faible » de la neige).
- **Neige sans effet (N2c)** : une journée marquée « neige » reste comparée, et compte pour le niveau du solaire, si les panneaux ont produit au moins 80 % de la prévision brute.
- **« Je cuisine » gardé (N2d)** : la journée reste comparée, sans l'énergie annoncée. Les journées annoncées avant cette version restent écartées (part annoncée inconnue).
- **Prévisions rejouées (N2e)** : une journée dont la prévision a été effacée par une migration est rejouée avec les seules données d'avant cette journée et la prévision solaire gardée ce soir-là (`replayed`).
- **Pourquoi des journées sont écartées (N2f)** : attribut `excluded` de la confiance (`weekend`, `snow`, `announced`, `no_forecast`, `incomplete`), ligne « Journées écartées » sur la carte avec son « i ».

## 1.4.8 – 04/12/2026

Mieux prévoir, mieux mesurer.

- **Diagnostics (D1)** : « Télécharger les diagnostics » sur l'entrée donne le journal des prévisions, le profil de consommation, le niveau et les ombres du solaire, le rendement, le plan en cours et les sources trouvées (par rôle). Noms d'entités, identifiants et service de notification masqués ; rien n'est envoyé.
- **Période des prévisions (D2)** : « Production solaire prévue » et « Consommation prévue » portent sur les prochaines heures pleines, ce qui à 6 h veut dire le lendemain. Elles le disent dans leur nom et par les attributs `period_start` et `period_end` ; leur historique est gardé. Deux capteurs de diagnostic, désactivés par défaut : « Production solaire prévue aujourd'hui » et « demain ».
- **Solaire d'hiver mélangé à la moyenne récente (D3)** : solaire utilisé = w × prévision corrigée + (1 − w) × moyenne réelle des 7 derniers jours ; w mesuré sur les 14 derniers jours du journal, entre 0,3 et 1 (0,5 pendant l'apprentissage). Pour les jours à venir, médiane des 3 dernières lectures de la prévision : un pic isolé ne change plus le plan du soir. Le journal garde la prévision corrigée et la valeur mélangée ; la confiance juge la valeur mélangée.
- **Jour rouge Tempo anticipé (D4)** : avec ha-tarifs-electricite ≥ 1.4.0, un jour rouge confirmé ou probable dans les 2 jours ouvrés fait garder l'énergie des batteries en heures pleines bleues ou blanches, moins le soleil attendu d'ici là. Un rouge probable ne fait jamais charger au réseau. Raison sur la carte (« Énergie gardée pour le jour rouge probable du … »), attributs `red_day`, `red_confirmed`, `red_keep_kwh` du plan.
- **Apprentissage plus rapide (D5)** : dès 3 jours complets de statistiques, la moyenne réelle (gros consommateurs exclus retirés) remplace la consommation saisie à l'installation, en attendant le profil appris (7 jours). La journée en cours ne compte plus comme un jour de données. Alerte dans Réparations si l'énergie d'un chauffe-eau piloté ne peut pas être retirée du besoin.
- **Journal migré (D6)** : une fonction de migration par version ; les journées dont le réel est à refaire sont relues dans les statistiques au lieu d'être perdues. Seules les prévisions passées fausses sont effacées.
- **Rendement mesuré plus vite (D7)** : sans compteurs côté prise utilisables, mesure « provisoire » dès 1,5 fois la capacité chargée (stock qui varie de 15 % au plus), ordinaire dès 3 fois ; toujours entre 60 et 95 %. Attributs `provisional`, `ac_rejected` et, dans `cycles`, `missing_kwh`.

## 1.4.7 – 04/12/2026

- **L'hygiène passe avant « ballon chaud » (C9)** : sur une plage ON, le Chef ne verrouille plus le routeur parce que le ballon est « chaud » tant que l'hygiène est à faire. Avec ha-routeur-f1atb ≥ 1.2.0, « ballon chaud » reste vrai jusqu'à la cible moins l'hystérésis (52 °C pour 55 °C) : sans cette règle, un ballon à 53 °C dont les 55 °C n'ont pas été tenus depuis 24 h n'aurait jamais été chauffé.
- **Une seule alerte d'hygiène (C10)** : quand le routeur suit lui-même l'hygiène (ha-routeur-f1atb ≥ 1.2.0, qui fonctionne aussi sans le Chef), c'est lui qui alerte, avec son propre minimum ; le Chef se tait. Il garde son alerte avec un routeur plus ancien.

## 1.4.6 – 03/12/2026

- **Charge étalée dès le début des heures creuses (C8)** : la charge réseau commence au début des heures creuses, à puissance lissée (énergie ÷ temps restant × 1,25, 600 W au moins), au lieu du plus tard possible. Pendant la charge, la limite de soutirage déjà envoyée à Zendure la ralentit quand un gros consommateur démarre ; la puissance, recalculée à chaque minute à partir du niveau atteint et du temps restant, remonte ensuite pour finir à temps. Le week-end, la charge se fait la dernière nuit. Si elle ne tient pas même à pleine puissance, le placement d'avant reprend. Réglage « Moment de la charge de nuit » (Configurer → Avancé) : étalée (par défaut) ou le plus tard possible.
- **Hygiène du ballon (C1, C3)** : en plage ON, le Chef ne bloque plus la chauffe pour le soleil annoncé tant que la sonde n'a pas tenu 55 °C pendant 10 minutes dans les 24 dernières heures, ou si elle ne répond plus depuis 30 minutes. Les batteries ne se déchargent pas pendant cette chauffe. Avec ha-routeur-f1atb ≥ 1.2.0, son `hygiene_due` est lu à la place de la sonde.
- **Alerte d'hygiène (C6)** : à la fin des heures creuses, une notification (niveau « alertes ») si un ballon n'a pas tenu 55 °C dans les 24 h.
- **Planning du routeur lu en entier (C4)** : les plages ON qui se suivent (23 h 01 → 24 h, puis 0 h → 5 h 59) comptent pour une seule, et la chauffe ne pèse sur la puissance que le temps estimé (besoin quotidien ÷ puissance du ballon + 15 min), pas toute la plage.
- **Soleil au-delà du plan (C7)** : en « batteries d'abord », le routeur s'ouvre aussi quand les batteries ont de l'avance sur le plan du jour et du lendemain (énergie prévue au coucher du soleil moins le besoin jusqu'à la fin des heures pleines du lendemain, + 5 %) et que du surplus part au réseau ; il se referme dès que l'avance disparaît ou que les batteries se déchargent. États « hygiene » et « spare » sur la carte Énergie ; attributs `hygiene_due` et `spare_kwh` des routeurs.
- **Neige (correction)** : l'après-midi, une neige annoncée pour la nuit et une bonne production du jour se contredisaient à chaque passage (toutes les 10 minutes : « annoncée », puis « fonte ») et le plan de la nuit basculait entre charge et rien. Une production revenue dit seulement que les panneaux sont dégagés maintenant : elle n'efface plus une neige encore à venir, et une neige déjà tombée puis fondue ne revient plus par la météo. Défaut présent depuis la 1.4.4.

## 1.4.5 – 01/12/2026

- **« Je cuisine » (U2)** : un four ou des plaques ne servent pas tous les soirs, et la prévision habituelle ne peut pas deviner lesquels. Deux boutons sur la carte (ce soir, demain soir) et le service `plan_usage` annoncent l'usage ; la charge de nuit en tient compte. Quantité apprise sur les soirs chargés des 28 derniers jours (1,5 kWh tant que moins de 5 soirs chargés et 5 autres sont connus), modifiable, puissance facultative. Le soir annoncé compte le plus grand de l'annonce et de la marge, jamais la somme. Annoncé trop tard, le Chef ne charge pas au prix fort et le dit. Soir en heures creuses : rien n'est stocké. L'annonce expire à la fin du soir, survit à un redémarrage, et sa journée n'entre ni dans la confiance ni dans la marge automatique. Attributs `evening_need_kwh`, `evening_extra_kwh`, `evening_source`, `evening_power_capped`, `usage_plans`, `usage_learned_kwh` du plan de la nuit.
- **Puissance des batteries (U4)** : la charge prévue respectait déjà la puissance du groupe, limite de circuit comprise ; le plancher de la nuit sur batterie la respecte aussi, et la part d'un usage annoncé que les batteries ne peuvent pas fournir n'est pas stockée. Le Chef n'écrit jamais la limite de circuit.
- **Marge automatique** : l'usure de la batterie est comptée dans le coût d'un manque ; elle couvre un peu moins de jours.

## 1.4.4 – 01/12/2026

- **Consommation du soir sous-estimée (correction)** : une heure où l'un des compteurs (réseau, solaire, batteries) n'a pas de relevé n'entre plus dans le profil. Avant, les soirs alimentés par la batterie mais antérieurs à l'installation de ses compteurs comptaient pour 0 kWh, et la médiane suivait : besoin des heures pleines presque nul, aucune recharge. Attribut `dropped_hours` de « Fiabilité de la prévision ».
- **Profil décalé d'une heure (correction)** : Home Assistant range sous « 4 h » l'énergie de 4 h à 5 h ; le Chef la comptait à 3 h. Consommation apprise, production réelle du journal et tranches de coût de 5 minutes sont remises à leur heure. Défaut présent depuis les premières versions.
- **Journal (correction)** : au premier démarrage, les besoins prévus et réels et les heures solaires des journées enregistrées par les 1.4.2 et 1.4.3, faux, sont effacés ; les totaux solaires sont gardés. Une valeur de 0 n'est plus perdue au redémarrage. Les journées sans heures pleines n'entrent plus dans la confiance ni dans la marge.
- **Gain prévu (correction)** : il comptait toute l'énergie rendue par la batterie, stock et soleil compris. C'est maintenant l'écart avec le même plan sans recharge, usure déduite, le reste en batterie étant valorisé au prix d'une recharge ; 0 sans recharge prévue.
- **Neige (correction)** : une production revenue au-dessus de 50 % de la prévision lève la neige même après une réponse « Oui » (de plus d'une heure) ou une image du matin ; le soir, la météo regarde le prochain lever du soleil ; une neige annoncée l'après-midi marque le lendemain.
- **CHANGELOG 1.4.2 rectifié** : marge automatique et puissance crête.

## 1.4.3 – 29/11/2026

- **Correction** : « Ordre des signes de neige » (Configurer → Sources → Neige sur les panneaux) s'affichait en cases à cocher, qui ne permettent pas de choisir un ordre : Home Assistant n'accepte le glisser-déposer que pour les entités. Il devient cinq listes déroulantes, du « 1er signe consulté » au « 5e signe ». Un signe choisi deux fois garde son meilleur rang ; un signe oublié passe à la fin. L'ordre déjà enregistré est repris.

## 1.4.2 – 29/11/2026

Le Chef devient plus précis avec le temps : il compare chaque prévision au réel, règle sa marge sur ses erreurs, apprend les ombres sur les panneaux et tient compte de la neige.

- **Journal des prévisions (Q1)** : chaque soir, le Chef garde sa prévision de la journée suivante (consommation, solaire brut et corrigé heure par heure, besoin des heures pleines) ; la nuit suivante, il la compare au réel. 400 jours gardés. Une journée sans données complètes ou marquée « neige » n'entre pas dans les erreurs.
- **Indice de confiance (Q2)** : nouveau capteur « Confiance de la prévision » (%), avec la note (apprentissage, fiable, moyenne, incertaine), l'erreur que 9 jours sur 10 n'ont pas dépassée et les erreurs moyennes de consommation et de solaire, sur les 30 dernières journées de la même saison. « Fiabilité de la prévision » garde ses valeurs et ne passe à « bonne » que si la confiance est « fiable ».
- **Marge automatique (Q3)** : la marge ajoutée au besoin des heures pleines est l'erreur que N jours sur 100 n'ont pas dépassée. N est calculé chaque soir : coût d'un kWh qui manque (heures pleines de demain − prix de la charge ÷ rendement) ÷ (ce coût + coût d'un kWh chargé en trop : le rendement perdu, ou tout le kWh quand le soleil de demain remplira la batterie). Prix lus dans Tarifs (Tempo, prix dynamiques, revente), rendement mesuré. Prudent : 10 points de plus, économe : 10 de moins, bornes 30 à 95. Marge au plus 200 % du besoin ; les 14 premiers jours, la marge fixe de la v1.4.1. Simulée sur mars → novembre 2026 : écarts de moins de 0,50 € entre variantes, réglages choisis sur les mêmes données ; en comptant l'énergie restant en batterie, une part fixe de 85 jours sur 100 fait un peu mieux. Avantage non démontré (rectifié le 01/12/2026). Attributs `margin_kwh`, `margin_source`, `margin_coverage`, `margin_reason` du plan de la nuit.
- **Solaire : niveau et ombres apprises (Q4)** : le niveau (réel ÷ prévu sur 14 jours) est désormais borné de 0,3 à 2,0 (0,5 à 1,5 avant). Un masque d'ombre, un coefficient par heure appris sur les jours ensoleillés (production d'au moins 60 % de la prévision corrigée), corrige les heures à l'ombre d'un arbre, d'une cheminée ou du relief ; il est gardé mois par mois pendant un an. Les heures où la prévision attend moins de 5 % de la plus forte production horaire connue sont ignorées. Un écart durable avec la prévision (niveau au-delà de 1,3 ou en deçà de 0,7 pendant 30 jours) s'affiche comme une information, masquable (« C'est normal, ne plus afficher », service `dismiss_solar_notice`) ; seule une correction bloquée à sa limite pendant 7 jours crée une réparation. Attributs `shade_mask`, `shaded_hours`, `shade_month`, `shade_days`, `level_notice`, `level_alert` du capteur « Production solaire prévue ».
- **Neige sur les panneaux (Q5)** : cinq signes, tous facultatifs, dans un ordre réglable (Configurer → Sources → Neige sur les panneaux) : votre réponse, la caméra des panneaux, la production avec la température, le sol vu par la caméra, la météo prévue. Pendant la neige, le solaire compte 0 toute la journée s'il gèle, sinon 0 jusqu'à midi puis la moitié ; la nuit sur batterie et la recharge en tiennent compte. Au premier signe, notification « Neige sur les panneaux ? Oui / Non » (avec boutons sur l'application mobile) ; bouton sur la carte ; service `snow_answer`. Caméra : zones « panneaux » et « sol » tracées sur la carte, en pourcentage de l'image (service `set_camera_zones`) ; analyse du blanc dans la maison, sans IA, aucune image gardée ; la caméra ne doit filmer que votre propriété. Le Chef ne connaît pas la puissance crête : « 30 % de la puissance crête » veut dire 30 % de la plus forte production horaire connue. Attributs `snow`, `snow_source` du plan de la nuit. « Risque de neige » peut être désactivé.
- **Carte** : lignes confiance, marge, ombres apprises, information du solaire et neige, chacune avec son « i » ; éditeur des zones de la caméra avec la part de blanc en direct.
- **CI** : vérification de la syntaxe des cartes JavaScript.

## 1.4.1 – 28/11/2026

- **Correction (F1)** : Configurer → Économie affiche maintenant les valeurs en vigueur du seuil de rentabilité, de la réserve si non rentable et du profil de prudence, y compris celles réglées depuis la carte. Valider l'écran sans rien changer ne remet plus l'ancienne valeur (un seuil réglé à 0,05 €/kWh revenait à 0,10).
- **Rendement mesuré sur des cycles (F2)** : quand les compteurs côté prise ne permettent pas la mesure (identiques à ceux du pack, comme sur la SolarFlow 2400 AC, ou absents), le rendement se mesure sur 90 jours : (énergie rendue + variation du stock) ÷ énergie chargée, la variation du stock venant du niveau de charge × la capacité utile. Il faut au moins 3 cycles complets ; sinon le rendement saisi reste. L'ancienne mesure (sortie ÷ entrée) donnait 98 % quand la batterie finissait la période plus vide qu'au début. Attributs `basis: cycles` et `cycles` du capteur « Rendement de la batterie » ; le message « hors des bornes » n'est plus un avertissement.
## 1.4.0 – 28/11/2026

- **Nuit sur batterie quand le soleil de demain suffit (P1)** : les nuits sans recharge au réseau, la batterie alimente la maison en heures creuses (nuits, week-ends, jours fériés) avec l'énergie dont les prochaines heures pleines n'auront pas besoin. Le plancher (besoin des prochaines heures pleines + marge + réserve de 2 kWh, moins le soleil prévu d'ici là) est recalculé à chaque quart d'heure ; sous le plancher, la batterie passe en `smart_charge`, sans écriture du SOC minimum. Réglages « Nuit sur batterie » et « Réserve gardée la nuit » dans Configurer → Économie. Jamais pendant une charge planifiée (ballon, voiture) ni sans prévision solaire. Quand elle s'applique, le plancher remplace la réserve fixe de 50 %.
- **Rendement mesuré côté prise (C0)** : le rendement se mesure sur les compteurs AC (réseau → pack, pack → maison) et non plus dans le pack, où il sortait à 98 %. Bornes 60 à 95 % ; en dehors, le rendement saisi est gardé et le journal le signale. Le plan devient plus prudent. Un rendement de 98 % mémorisé par la 1.3.6 n'est pas repris.
- **Usure lue dans la Rentabilité solaire (C4)** : nouveau choix « Source de l'usure » (Configurer → Économie) ; son `storage_cost` remplace la valeur saisie tant qu'il est disponible. Attributs `wear` et `wear_source` du plan de la nuit.
- **Coût réel de la recharge (C1)** : avec ha-zendure-solarflow-local 1.7.0, la hausse de `energy_charged_grid` est valorisée au prix de chaque minute ; rattrapage par tranches de 5 minutes après une coupure ; un compteur qui repart à zéro n'est jamais un coût négatif. Nouvelle entité « Coût de recharge du mois ». Les économies du mois retirent ce coût et le solaire stocké au prix de revente ; sans Zendure 1.7.0, la formule de la 1.3.6 reste.
- **Coût de l'énergie en stock (C2)** : nouvelle entité, par origine (réseau au prix payé, solaire au prix de revente), qui suit les stocks de Zendure ; « estimé » tant que le stock de départ pèse plus de 10 %. Information seulement : aucune décision n'en dépend.
- **Prix de revente (C3)** : lu dans ha-tarifs-electricite 1.2.0 (`prix_revente`), 0 sinon.
- **Plan du jour et plan du lendemain (ex-1.3.7)** : deux cases dans la carte Chef d'orchestre (option `show_days`), découpées selon le « Début de journée du plan » (fin des heures creuses par défaut, début des heures creuses, minuit ou heure fixe), avec la charge prévue, la réserve, le niveau des batteries, l'énergie et le coût estimé. Nouvelles entités « Début de journée du plan » et « Heure de début de journée » ; nouveaux attributs `day_start` et `days`, et `charge` et `floor` dans `hourly_plan`. La carte Énergie coupe « Plan pour demain » au même endroit.
- **Cartes** : un bouton « i » sur chaque bloc de la carte Chef d'orchestre ; dans la carte Énergie, lignes « Stock » et « Coût de recharge du mois » avec leur « i ».
- Correction de mise en forme dans `strings.json`.
## 1.3.6 – 26/11/2026

- **Correction (R2)** : le SOC min mémorisé comme réglage de l'utilisateur pouvait garder la valeur de la réserve. Au rechargement de l'intégration, la valeur de l'utilisateur était renvoyée puis la mémoire de la réserve posée effacée ; au redémarrage, si Zendure affichait encore 50 %, ce 50 % devenait « le réglage de l'utilisateur » et la batterie s'arrêtait à 50 % en heures pleines. Le même défaut pouvait survenir à la levée de la réserve à la fin des heures creuses.
- **Restitution en deux temps** : la valeur rendue reste « en attente » (enregistrée) jusqu'à ce que la batterie l'affiche. Tant qu'elle affiche encore la valeur posée, celle-ci n'est jamais prise pour le réglage de l'utilisateur et la valeur rendue est renvoyée au plus toutes les 30 minutes, même pilotage coupé. Une valeur différente des deux reste un changement de l'utilisateur.
- **Garde-fou** : une valeur lue égale à la réserve n'est pas mémorisée si une réserve a été posée sur cette batterie depuis le dernier réglage connu ; le réglage mémorisé est gardé et rendu, et un message est écrit dans le journal.
- **Migration** : au premier démarrage en 1.3.6, un SOC min mémorisé égal à la réserve, sans rien de posé, sur une batterie où le Chef d'orchestre a déjà écrit, reprend la valeur d'avant la réserve trouvée dans l'historique (à défaut, le réglage d'une autre batterie). Elle est écrite sur la batterie et notée dans le journal.
- **Réparation « SOC min de l'utilisateur égal à la réserve »** : signale le cas s'il se produit encore, avec un formulaire pour rendre 5 % ou la valeur de son choix.

## 1.3.5 – 26/11/2026

- **Correction (R1)** : la réserve de SOC d'une nuit non rentable ne s'applique plus que pendant ses heures creuses. Elle était posée dès le calcul du plan (à midi par exemple) : un jour rouge Tempo, les batteries s'arrêtaient à 50 % avant 22:00 et la maison achetait au tarif rouge. Maintenant, en heures pleines, les batteries descendent toujours jusqu'au SOC min de l'utilisateur ; la réserve est posée au début des heures creuses et levée à leur fin.
- La réserve n'est jamais posée sur un créneau plus cher que le prix des heures creuses + le seuil de rentabilité (heure pleine tardive, jour spécial).
- Une batterie déjà sous la réserve au début des heures creuses garde son niveau : la réserve l'empêche de descendre, sans la faire charger sur le réseau.
- Une pose et une levée par nuit et par batterie (mémoire flash) ; la levée passe toujours.
- **Carte Énergie** : la ligne « SOC min appliqué » montre la valeur en cours et, quand une réserve est prévue, « réserve 50 % de 22:00 à 06:00 » en dessous. Le bouton « i » du bloc Batteries et celui de la ligne l'expliquent.
- Nouveaux attributs du plan de la nuit : `reserve_from`, `reserve_until`, `reserve_active`. `applied_min_soc` donne désormais la valeur en vigueur.

## 1.3.4 – 26/11/2026

- **Correction** : le chauffe-eau ne chauffait pas pendant la plage ON du routeur (rattrapage en heures creuses). Le Chef d'orchestre reconnaissait la plage ON à l'état « on_slot » du routeur ; or un routeur qu'il verrouille affiche « blocked », jamais « on_slot » : il restait donc verrouillé toute la plage. La plage se lit maintenant sur le capteur « Plage en cours » (`planning`) du routeur, verrouillé ou non.
- **Carte Énergie, bloc Routeur solaire** : quand une plage ON (chauffe en heures creuses) arrive dans les 24 h, une note sous le routeur dit ce que le Chef d'orchestre a prévu : laisser chauffer (avec l'horaire et le seuil de température de la plage), bloquer la plage parce que le soleil du lendemain suffira, ou ne rien faire parce que le ballon est déjà chaud. Le Chef d'orchestre peut encore adapter la plage jusqu'à son début. Nouvel attribut `next_on` dans `routers` du plan de la nuit.
- **Plan de la nuit** : la chauffe prévue du ballon (plage ON) compte maintenant dans la puissance disponible pour la charge des batteries, comme un gros consommateur. Avant, le routeur ne comptait que pendant la minute en cours.
- **Nouvelle option « Le Chef d'orchestre peut déplacer la chauffe en heures creuses »** (Configurer → Routeurs solaires, désactivée par défaut) : si la plage ON dépasserait la puissance souscrite ou tombe pendant la charge des batteries (charge programmée, charge complète, calibration), le Chef d'orchestre bloque la plage du routeur et chauffe lui-même le ballon en marche forcée à un autre moment des mêmes heures creuses, pendant la même durée, jusqu'à la température de la plage. La note de la carte indique le nouvel horaire et la raison. Une chauffe commencée ne bouge plus.

## 1.3.3 – 25/11/2026

- **Correction** : dans la carte Énergie, le bouton du routeur ouvrait une carte vide (« Choisissez le sélecteur de mode d'un routeur F1ATB ») : la carte du routeur reçoit maintenant son sélecteur de mode (`entity`), avec tuiles, commandes et planning.
- **Carte Énergie** : un bouton « i » à côté du titre de chaque bloc (Tarif en cours, Batteries, Routeur solaire, Plan pour demain, Puissance au tableau) explique à quoi sert le bloc et ce qu'il fait, en français et en anglais.
- La petite icône carrée est remplacée par un bouton « Ouvrir la carte du routeur » sous chaque routeur, comme « Ouvrir la carte Zendure ». La pop-up porte le nom du routeur.

## 1.3.2 – 25/11/2026

- **Correction** : la puissance au tableau mettait à jour les entités depuis un autre fil que celui de Home Assistant, ce qui pouvait le faire planter (signalé dans les journaux, `manager.py` ligne 222 en 1.2.0).
- **Correction** : un routeur piloté apparaissait comme une batterie « Indisponible » dans le bloc Batteries de la carte Énergie. L'interrupteur de pilotage expose maintenant `battery_device_ids`, que la carte utilise ; les batteries restent affichées quand leur pilotage est coupé.

## 1.3.1 – 25/11/2026

- **Correction** : verrouillage du routeur conforme à ha-routeur-f1atb 1.1.x. La clé `shed` était refusée par `set_external_control`, donc le routeur n'était jamais verrouillé, et `set_mode` partait sans `controller`. Désormais : clé `mode` seule, `set_mode` « off » en tant que pilote, renouvelé toutes les 15 min, et main rendue tout de suite au déverrouillage (plus d'arrêt de 30 min qui traîne).
- **Correction** : en « Routeur d'abord », le plafond de charge des batteries (0 W tant que le ballon n'absorbe pas tout) bloquait aussi la charge réseau des heures creuses et la charge complète ; il est maintenant levé pendant toute charge réseau.
- **Correction** : plage ON lue sur le capteur `status` (« on_slot ») et puissance du ballon sur `water_heater_power` quand `on_slot_active` et `load_power` n'existent pas.
- **Correction** : un routeur ne compte plus dans la limite de soutirage, sauf pendant une plage ON.
- **Correction** : le besoin quotidien du ballon ne compte plus la journée en cours.
- **Correction** : après minuit, la « veille de jour cher » pour la charge complète se lit sur la couleur Tempo du jour même.
- **Correction** : les capteurs « Charge complète » des batteries d'un Groupe apparaissent aussi quand Zendure démarre après le Chef d'orchestre.

### Interface

- ha-routeur-f1atb ≥ 1.1.0 : `f1atb_routeur.set_external_control` (clé `mode`) et `set_mode` (avec `controller`) ; entités lues `routed_power`, `routed_energy_total`, `water_temperature`, `target_reached`, `connected`, `control_enabled`, `status`, `water_heater_power`, et si elles existent `load_power`, `on_slot_active`, `routing_power_threshold`.
- La déclaration de pilote auprès de Zendure demande ha-zendure-solarflow-local ≥ 1.5.0 (documentation corrigée).

## 1.3.0 – 25/11/2026

- **Routeur solaire F1ATB** (ha-routeur-f1atb) : routeurs listés directement à l'installation, priorité « batteries d'abord » (verrouillage par arrêts forcés de 30 min renouvelés) ou « routeur d'abord » (plafond de charge des batteries), décharge interdite pendant les plages ON, plage ON bloquée si le ballon est chaud ou si le soleil de demain suffit, délestage quand les batteries chauffent le ballon (exception été), contrôle horaire du seuil Pw, mode « Affichage seulement » respecté. Nouvel écran « Routeurs solaires » dans l'assistant et les options.
- **Consommateurs non alimentés par les batteries** : option « Alimenté par les batteries » par gros consommateur (non par défaut pour un routeur). Leur puissance en marche est envoyée à Zendure (« Puissance à ne pas couvrir ») et leur énergie sort du besoin du plan du soir.
- **Charge complète et calibration** : compteur de jours depuis la dernière charge à 100 % par batterie, charge complète programmée à partir de 20 jours (soleil, sinon nuit bon marché hors veille de jour cher), calibration en cours respectée, liste « Charge complète » (Automatique, prochain soleil, cette nuit, maintenant, ignorer) et service `full_charge`. Synthèse de la réponse du support Zendure dans le README et la carte.
- **Choisir ce qui est piloté** : interrupteurs « Pilotage des batteries » et « Pilotage du routeur » (un par routeur) sous l'interrupteur général.
- **Carte Énergie** : « Gain par kWh » et boutons « i » (gain, SOC min appliqué, marge, charge complète), ligne « Charge complète » par batterie avec menu et confirmation du coût pour « Maintenant », bloc Routeur solaire (une ligne par routeur, interrupteur, ouverture de sa carte en pop-up), mention « Réseau » pour les consommateurs exclus.
- **Correction** : le menu Avancé des réglages affichait une erreur (champ numérique sans unité).
- Changement : seule l'énergie des consommateurs non alimentés par les batteries est retirée de la consommation apprise.

### Interface

- Zendure ≥ 1.6.0 détecté par ses entités : `charge_power_limit`, `discharge_power_limit`, `excluded_power` (déclarés dans `controlled_keys`), `calibrating` par batterie.
- ha-routeur-f1atb : `f1atb_routeur.set_external_control` et `set_mode` ; entités lues `routed_power`, `routed_energy_total`, `water_temperature`, `target_reached`, `connected`, `control_enabled`, `load_power`, `on_slot_active`, `routing_power_threshold`.
- `controlled_device_ids` et `controlled_entities` ne listent que ce qui est réellement piloté.
- Nouvelles entités : `switch.battery_control`, `switch.router_control` (par routeur), `select.full_charge`, `sensor.full_charge_days` (par batterie) ; nouveaux attributs du plan : `routers`, `full_charge_planned`, `full_charge_request`, `full_charge_now_kwh`, `full_charge_now_cost`, `calibrating`, `excluded_power`, `battery_control`.
- Nouvelles alertes : `full_charge_late`, `router_found`, `router_threshold`.

## 1.2.0 – 23/11/2026

- **Carte Énergie** (`type: custom:chef-orchestre-energie-card`), livrée avec l'intégration : tarif en cours, batteries, plan pour demain et puissance au tableau, avec l'interrupteur de pilotage. Les boutons ouvrent la carte Tarifs électricité, la carte Zendure et la carte détaillée du plan dans une pop-up. Blocs masqués par défaut, seuils de jauge 80 / 95 % réglables, états dégradés affichés en clair, français et anglais.
- **Réserve de SOC** : une nuit non rentable, le SOC minimum de chaque batterie passe à la réserve (50 % par défaut, nouvelle entité « Réserve si non rentable ») ; il revient à votre valeur exacte dès que c'est rentable, quand le pilotage est coupé, au redémarrage ou à la suppression.
- **SOC maximum à 100 %** les jours où la prévision solaire dépasse ce que la batterie peut stocker sous votre maximum ; votre valeur revient au début des heures creuses suivantes. La charge réseau ne dépasse jamais votre maximum.
- Vos SOC min et max sont mémorisés par le Chef d'orchestre ; une valeur changée pendant la réserve est retenue. Au plus une écriture toutes les 30 minutes dans la mémoire de la batterie.
- **Nouvel assistant** en six écrans : détection des intégrations et de leurs versions, sources (seulement s'il y a plusieurs choix), rentabilité, gros consommateurs (puissance en kW), capteur de puissance au tableau, récapitulatif avec activation du pilotage. Plus aucune puissance souscrite ni entité de consommation à saisir.
- La consommation de la maison est lue dans le tableau Énergie de Home Assistant quand aucun capteur n'est saisi.
- Tarifs électricité devient recommandée et non bloquante : sans elle, l'intégration s'installe et attend les prix pour piloter.
- Sans prévision solaire pendant 24 h, plus de charge en heures creuses (plan « Prévision solaire indisponible »).
- Nouveau capteur « Puissance au tableau » ; options Puissance : capteur, seuils de jauge, marge, triphasé.
- Une installation 1.1.x garde ses entités, ses réglages et sa carte.

### Interface

- L'interrupteur `auto_control` porte `controlled_device_id`, `controlled_device_ids`, `controlled_entities` et `interface_version` (1).
- Déclaration de pilote externe par `zendure_local.set_external_control` (ha-zendure-solarflow-local ≥ 1.4.0) à l'activation et toutes les 15 minutes, retirée quand le pilotage est coupé.
- Capteur `night_plan` : nouveaux attributs `price_gap`, `charge_end`, `reserve_soc`, `user_min_soc`, `user_max_soc`, `applied_min_soc`, `applied_max_soc`, `full_charge`, `gain_threshold`, `efficiency`, `tariff_ok`, `tariff_entity`, `battery_ok`, `reserve_available`, `consumption_source` ; nouvelles valeurs de `missing` : `tariff`, `solar_forecast`.
- Nouvelles entités `number.reserve_soc` et `sensor.board_power` ; nouvelle alerte de réparation `reserve_unavailable`.

## 1.1.2 – 22/11/2026

- Correction : le plan restait sur « Données manquantes ». Les prévisions tarifaires commencent à l'instant de l'appel, alors que la grille de calcul démarre au quart d'heure précédent : le premier pas ne trouvait pas son tarif et le calcul s'arrêtait. Chaque pas prend maintenant la tranche qui couvre son milieu.
- Le capteur « Plan de la nuit » indique ce qui manque (attribut `missing`), et la carte l'affiche dans l'alerte.

### Interface

- Ajout de l'attribut `missing` au capteur `night_plan` : `sources`, `tariff_forecast`, `battery_state`, `subscribed_power`, `off_peak_price`, `error`.

## 1.1.1 – 22/11/2026

- Correction : les compteurs d'énergie en Wh, MWh ou GWh (Enphase, par exemple) sont convertis en kWh, chacun selon l'unité enregistrée avec ses statistiques, même s'il est momentanément indisponible. Avant, la consommation apprise pouvait être 1 000 fois trop faible ou trop forte.
- Aide ajoutée sous chaque capteur de l'écran Consommation, avec des exemples Enphase, et l'avertissement sur les batteries AC.

## 1.1.0 – 22/11/2026

- Nouvelle carte Lovelace « Chef d'orchestre énergie », livrée avec l'intégration et chargée automatiquement (`type: custom:chef-orchestre-card`) :
  - plan de la nuit avec sa raison, et interrupteur de pilotage automatique ;
  - énergie à charger, SOC cible, heure de début, gain prévu, économies du mois ;
  - graphique des 48 prochaines heures : SOC simulé, charge réseau, prix, heures creuses, avec infobulle ;
  - frise des modes prévus ;
  - alertes (puissance, charge non terminée, batterie trop petite, pilotage suspendu, données manquantes) ;
  - réglages rapides : profil de prudence, seuil de rentabilité, recalcul.
- Le plan horaire (`hourly_plan`) indique aussi les heures creuses (`off_peak`).

### Interface

- Ajout du champ `off_peak` dans l'attribut `hourly_plan` du capteur `night_plan`.

## 1.0.1 – 22/11/2026

- Correction : l'écran « Sources » de l'assistant s'affichait vide. Le contrat de tarifs et la batterie se choisissent maintenant dans des listes simples, comme les prévisions solaires.

## 1.0.0 – 22/11/2026

Première version.

- Calcul du soir par pas de 15 minutes : besoin des heures pleines, rentabilité d'une charge réseau, quantité et heure de début de charge.
- Pilotage de ha-zendure-solarflow-local (batterie seule ou Groupe) par `operating_mode`, `import_limit` et `charge_target_soc`.
- Lecture de ha-tarifs-electricite par le service `previsions` et ses capteurs ; prix inconnus complétés (couleur Tempo supposée).
- Prévision solaire de plusieurs champs additionnée via la plateforme du tableau Énergie, avec facteur de correction appris.
- Consommation apprise heure par heure (semaine, samedi, dimanche et jours fériés), médiane des dernières semaines.
- Rendement aller-retour appris sur 30 jours.
- Gros consommateurs : planification de la puissance de charge et alertes, sans jamais les couper.
- Entités, services `recalculate` et `force_night`, notifications et alertes Réparations.
- Entièrement en français et en anglais.

### Interface

- Clés techniques en anglais : entités `night_plan`, `energy_to_charge`, `target_soc`, `charge_start`, `forecast_consumption`, `peak_need`, `forecast_solar`, `forecast_gain`, `monthly_savings`, `measured_efficiency`, `forecast_reliability`, `power_alert`, `auto_control`, `profile`, `gain_threshold`, `recalculate`.
