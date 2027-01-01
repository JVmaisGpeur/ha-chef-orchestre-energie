# SEE – Supervisor for Electrical Energy

[Version française](README.md)

Formerly “Chef d'orchestre énergie”. Only the displayed name changed in 1.4.12: the repository, the `chef_orchestre_energie` domain, the entities and the cards keep their identifiers.

Home Assistant integration that decides every evening how to use your batteries so that the most expensive peak hours are covered by the battery, at the lowest cost.

It talks to no hardware. It **reads** your tariffs, the solar forecast and the house consumption, and **drives** your battery (or battery Group) through its mode, its grid import limit and its charge target SOC.

Every evening it answers three questions:

1. Should the battery charge tonight during off-peak hours, and how much?
2. Is the gain worth the battery losses? If not, the battery stays off at night, with no useless cycle.
3. At what power can it charge without tripping the main breaker, given the water heater, heat pump or EV?

## The ecosystem

![Energy ecosystem: meters, Tarifs, Zendure and the router supply their data to SEE and Solar payback; the EV charge tracker supplies its data to SEE](images/ecosystem.svg)

SEE leads a small ecosystem of integrations that each work on their own:

- **Home Assistant meters**, of any brand: solar production, grid import, grid export.
- **[Tarifs Électricité](https://github.com/JVmaisGpeur/ha-tarifs-electricite)**: current price and forecasts, off-peak hours, Tempo, subscribed power.
- **[Zendure SolarFlow Local](https://github.com/JVmaisGpeur/ha-zendure-solarflow-local)**: the batteries, their measurements and their external control by a pilot.
- **[F1ATB router](https://github.com/JVmaisGpeur/ha-routeur-f1atb)**: the solar router of the water tank, also drivable.
- **[EV charge tracker](https://github.com/JVmaisGpeur/ha-ev-charge-tracker)** (optional): charging a car on a smart plug, and its scheduled charges.
- **Solar payback** (coming): savings, payback and cost per kWh of the installation; it will give SEE the battery wear cost.

SEE reads this data through the interface contracts published in each README, and it is the only one that drives the batteries and the router. A missing integration blocks nothing: the feature that depends on it is simply turned off, and the card says so.

## Requirements

| Integration | Version | Role |
| --- | --- | --- |
| [ha-tarifs-electricite](https://github.com/JVmaisGpeur/ha-tarifs-electricite) | ≥ 1.1.0, recommended | Prices, off-peak hours, Tempo, subscribed power. Without it SEE installs but does not drive anything |
| [ha-zendure-solarflow-local](https://github.com/JVmaisGpeur/ha-zendure-solarflow-local) | ≥ 1.3.0 | Battery or battery Group to drive |
| A solar forecast | – | Forecast.Solar, Open-Meteo Solar Forecast or Solcast |
| The Home Assistant Energy dashboard (recommended) | – | The house consumption is learned from it with nothing to enter |
| A panel power sensor (optional) | – | For example Shelly Pro 3EM, to follow the contract limit and unlock the router |
| [ha-zendure-solarflow-local](https://github.com/JVmaisGpeur/ha-zendure-solarflow-local) ≥ 1.6.0 (optional) | – | Charge/discharge ceilings, power not to cover, calibration: excluded loads and router |
| [ha-routeur-f1atb](https://github.com/JVmaisGpeur/ha-routeur-f1atb) ≥ 1.1.0 (optional) | – | F1ATB solar router to drive |

With Forecast.Solar, add one entry per panel orientation: SEE adds them up hour by hour, like the Energy dashboard.

A battery must be driven by a single integration or automation at a time. Disable your old off-peak charging automations before enabling automatic control.

## Installation

1. HACS → Integrations → ⋮ menu → Custom repositories → `https://github.com/JVmaisGpeur/ha-chef-orchestre-energie`, category Integration.
2. Install "SEE", restart Home Assistant.
3. Settings → Devices & services → Add integration → SEE.

The setup detects the other integrations by itself and never asks again for what they already know (subscribed power, offer, prices, off-peak hours, battery modes and SOC):

1. **Detection**: integrations found and their versions; Zendure and a solar forecast are required, Tariffs is recommended;
2. **Sources**: only when there are several choices (two contracts, several batteries, several panel arrays);
3. **Profitability**: threshold (0.02 €/kWh), efficiency (85 %);
4. **Large loads**: name, power in kW, optional detection sensor;
5. **Power measurement**: optional panel power sensor;
6. **Summary**, with control activation.

The house consumption is read from the Home Assistant Energy dashboard. Everything can be changed later in **Configure**: economics, power (sensor, margin, three-phase), large loads, sources, consumption (manual setting if you do not use the Energy dashboard), notifications, advanced.

## How it decides

Before each off-peak period starts (and whenever an input changes), it simulates in 15-minute steps the period from the end of tonight to the start of the next off-peak hours:

- solar first covers the house, the surplus goes into the battery;
- a grid charge is only useful if `peak price − (off-peak price ÷ efficiency + wear)` exceeds the **profitability threshold** (€0.02/kWh by default);
- it looks for the minimum battery energy so the SOC never drops below its minimum during those hours, increased by the profile margin (cautious 20 %, balanced 10 %, economical 0 %);
- if the battery is too small, it keeps energy for the most expensive hours.

| Situation | Mode sent to the battery |
| --- | --- |
| Off-peak, no charge | `off` (or `smart_charge` when there is sun) |
| Off-peak, charge planned | `grid_charge` up to the target SOC, finishing 30 min before off-peak ends |
| Peak hours | `smart` |
| Peak hours kept for later | `smart_charge` |
| Control off or missing data | no command |

### Night on battery to make room for the sun

During off-peak hours without grid charging (at night, and the whole weekend with some offers), the battery powers the house only by what the expected sun would spill over (Configure → Economy, "Night on battery", on by default). Emptying more would mean buying that kWh back from the grid later at the same off-peak price, with battery losses and wear: in winter the battery keeps its energy for peak hours; in summer it empties at night by what the sun will refill. The floor never goes below the next peak-hour need plus margin and night reserve, minus the expected sun (v1.4.9).

### Learning kept across versions

The forecast journal, solar level and shade, and the consumption profile survive updates. The journal is only migrated when its format changes, and whatever can be read again from the statistics is rebuilt. Since v1.4.9: counter jumps (more than 36 kWh in one hour) are ignored and the affected days re-read, a missing hour taking the mean of its neighbours (v1.4.10); a "snow" day still counts when the panels produced at least 80 % of the raw forecast; an "I'm cooking" day (feature removed in 1.6.0) still counts, without the announced energy; a day whose forecast was erased by a migration is replayed from the data before that day; the confidence sensor exposes `excluded` (days left out, by reason), shown on the card.

### Reserve, maximum level and wanted powers (1.6.0)

These settings are in the "Storage" block of the Energy card, and exist as entities. They **never** touch the batteries' own min or max SOC.

- **Reserve** (Yes / No, and its level): energy you want to keep for the expensive hours. It **is used** at peak hours, or when the home gets close to the contract limit, even off-peak. Below the reserve, SEE tops up **off-peak only**, as late as possible and after counting the expected sun. The value stays from day to day. "No": only the batteries' min SOC counts.
- **Contract limit**: with the reserve and ha-zendure-solarflow-local ≥ 1.8.0, SEE sets Zendure's "maximum power at the meter" to 95 % of the subscribed power (8,500 W for 9 kVA): the batteries supply the excess. A value you chose in Zendure is never replaced. With three phases, Zendure must measure the connection phase.
- **Maximum level**: charging stops there and the solar surplus goes to the router or the grid. SEE goes back to 100 % just before the evening off-peak hours (22:55 without any). A full charge or a requested charge goes above it.
- **Maximum powers**: the batteries never charge or supply more. **Minimum powers**: a smaller surplus or need leaves the battery idle.
- **Battery below its min SOC**: the sun recharges it first, before the water tank, then the grid as soon as off-peak starts, with or without reserve.

| Offer | Reserve |
| --- | --- |
| Peak / off-peak, weekends included | Topped up during the last off-peak night before the peak hours |
| Tempo | Same every night; a red day may need more than the reserve, SEE then charges what is needed |
| Single rate, no off-peak hours | Recharged by the sun only, never by the grid |

### Max SOC of the batteries

- **Plenty of sun**: if the solar forecast exceeds what the battery can store under your max SOC, the max SOC goes to 100 % for the day, then back to your value at the start of the next off-peak hours. Grid charging never exceeds your maximum.
- Your values are remembered by SEE and restored when control is turned off, on restart and when the integration is removed. A value given back stays "pending" until the battery shows it, and is sent again at most every 30 minutes. Before 1.6.0 the reserve was written into the batteries' min SOC: on first start, SEE gives them your setting back.
- These settings are written to the battery memory: at most one write every 30 minutes, except to restore your values.

While charging, the import limit is `subscribed power × (1 − margin)`, with a margin of at least 10 % (÷ 3 for three-phase). The battery enforces it in real time: if the oven or water heater starts, it reduces its charge immediately.

## Entities

| Entity | Role |
| --- | --- |
| Automatic control | Off: no command is sent anymore |
| Caution profile | Cautious, balanced, economical |
| Profitability threshold | €/kWh, adjustable live |
| Reserve, Reserve level | Keep a minimum of energy or not, and how much (0 to 100 %); kept from day to day |
| Maximum charge level | Where charging stops today (10 to 100 %); goes back to 100 % by itself before the evening off-peak hours |
| Minimum and maximum charge and discharge powers | Wanted limits in automatic control; 0 W and the battery's maximum mean "no effect". Minimums need ha-zendure-solarflow-local ≥ 1.9.0 |
| Panel power | Power drawn, with subscribed power, margin and large-load states as attributes |
| Night plan | Charge, rest, not profitable, nothing to cover, suspended, missing data; `reason` and `hourly_plan` attributes |
| Energy to charge, Target state of charge, Charge start | Tonight's plan |
| Forecast consumption, Peak-hour need, Forecast solar production | The forecasts used |
| Forecast gain, Savings this month | What it earns |
| Battery efficiency, Forecast reliability | Diagnostics |
| Power alert | Risk of exceeding the subscribed power |
| Recalculate | Recomputes the plan |

Services: `chef_orchestre_energie.recalculate` and `chef_orchestre_energie.force_night` (charge or rest imposed for the current night; automatic control resumes the next day). Since 1.6.0: `force_charge`, `force_heating`, `cancel_forcing` (see "Charge the battery, heat the water") and `set_card_devices` (devices shown by the Energy card).

## Energy card

<p align="center"><img src="images/apercu-carte-energie-en.png" alt="SEE Energy card, light and dark themes. Preview with sample values" width="760"></p>

Overview card shipped with the integration and loaded by itself. One line is enough:

```yaml
type: custom:chef-orchestre-energie-card
devices:                      # optional, 4 at most
  - sensor.example_power      # otherwise: "+ Devices" button of the card
```

Redesigned in 1.6.0. The former options (`show_tariff`, `gauge_warn`…) are accepted and have no effect: nothing to change in your dashboards.

- **Top**: an alert if there is one, the "Automatic control" switch, the current price and its period. With **Tempo**, today's and tomorrow's colour (confirmed, expected or not known yet).
- **Controls**: "Plan details", "Advice of the day", "Charge the battery", "Heat the water", and the battery and router switches. Each window closes back to the card.
- **Power now**: the home in the centre, the sun, the grid, the batteries and up to 4 large consumers. Dots get more numerous and faster as the power rises. The chosen devices are kept by SEE: the same on all your screens.
- **Energy today**: per half hour. Above zero, everything supplied by solar, batteries and grid, including what charges the batteries (1.9.1). Below zero, the energy stored in the batteries and exported to the grid, on the same scale. The line over the bars is what the home used; its total is shown at the top. Tap a bar for the values. The meters come from Home Assistant's Energy dashboard.
- **Storage**: level, reserve, wanted levels and powers.
- **Router**: tank temperature, routed power and energy, what SEE does with it and the next expected heating.

A part without its source stays empty or does not appear (no router, a single battery, an offer without off-peak hours).

## Charge the battery, heat the water (1.6.0)

Two requests that come **before** automatic control, from the card or through a service. SEE keeps the time and the stop: you can close the page, and a restart changes nothing.

- **Charge the battery**: start time, level, power (300 W to the battery's maximum). The card announces the end, the energy and the cost, and warns if it runs outside off-peak hours.
- **Solar surplus only** (since 1.7.0): choose the energy to use in the “Heat the water” window. The same choice appears in “Charge the battery” only with the “Router first” setting: with “Batteries always first”, the battery already takes the surplus first. With this choice, nothing is bought from the grid for the charge or the heating. The battery goes before the water when it is requested (or when both are), and the water before the battery when it is requested alone. For the water, the router sets the power itself and keeps its solar temperature limit. Stops at sunset at the latest; asked at night, it starts at sunrise.
- **Heat the water** (F1ATB router with a temperature probe): start time, temperature from 30 to 65 °C, power. The power uses the opening of the router's forced mode: it is approximate, and the previous setting is given back at the end. The batteries do not empty into the tank, unless you declared it "powered by the batteries".
- **Above your requests**: the contract limit (heating waits when the home gets close to it), the battery limits and the tank's thermostat.
- **End**: level or temperature reached, stop requested, measurement missing for more than 10 minutes, tank thermostat off, or 8 hours of heating. A start missed by more than 2 hours is dropped. Except for a normal end or a cancellation, you are notified. SEE then resumes automatic control.

```yaml
action: chef_orchestre_energie.force_charge
data:
  target_soc: 80
  at: "2027-01-16 13:00:00"   # optional, otherwise right away
  power_w: 1500               # optional
```

## Detailed plan card

<p align="center"><img src="images/apercu-carte-plan-en.png" alt="Detailed plan card. Preview with sample values" width="600"></p>

The card ships with the integration and loads by itself: Edit dashboard → Add card → "SEE".

```yaml
type: custom:chef-orchestre-card
name: Batteries            # optional
show_chart: true           # next 48 h chart
show_modes: true           # planned mode strip
show_settings: true        # quick settings
```

It shows tonight's plan and its reason, the key figures (energy to charge, target SOC, start time, forecast gain, monthly savings), the simulated SOC and prices over 48 h with off-peak hours, the mode strip, the alerts, and quick settings (caution profile, profitability threshold, recalculate). It follows the Home Assistant language and theme.

## Large appliances

Water heater, heat pump, EV… declared in the options with their power and, if possible, a power sensor or on/off entity, an energy sensor and a usual time window (`23:00-02:00`). They are **never switched off**: they are used to bring the charge start forward and to warn you if they may exceed the subscribed power. Power is entered in kW.

**Powered by the batteries** (yes by default): set "no" so a device, for example the water heater, is never powered by the batteries. While it runs, SEE gives its power to Zendure ("Power not to cover"): the batteries cover the rest of the home, the device takes the sun or the grid. Its energy also leaves the need the evening plan asks the batteries to cover. Needs ha-zendure-solarflow-local 1.6.0 or newer and a running detection sensor.

### Car: scheduled or running charge (v1.4.11)

If the EV charge tracker is installed (1.5.0 or newer for scheduled charges), SEE reads each car and puts its charge into the plan, without commanding the car:

- **off-peak**, the charge counts in the power drawn from the grid, like a large appliance: battery charging slows down so as not to exceed the target power, and the night on battery does not empty the batteries into the car (at off-peak price, that energy would be bought back later with losses);
- **at peak hours**, the energy the batteries can supply is kept for that time (it enters the night's need); above their power, the grid completes; the current sun covers the car first.

The window runs from the start time to the end estimated by the tracker (energy ÷ learned power), never after the chosen end time. Without an estimate, SEE assumes 2.3 kW, and 4 hours if the energy is unknown ("assumed duration"). An "EV" line entered among the large appliances is replaced by the tracker on those slots. Plan attribute `ev_charges` and a "Car" line on the card, with its "i". Without the tracker, nothing changes.

## F1ATB solar router

With [ha-routeur-f1atb](https://github.com/JVmaisGpeur/ha-routeur-f1atb), SEE arbitrates between the water tank and the batteries. If that integration already has routers, the setup lists them directly, ticked: untick the ones not to drive. Each router kept becomes a large load the batteries do not power.

- **Batteries always first** (default): the router is locked (SEE takes its mode and sets it to off, renewed every 15 minutes; released at once when unlocked) while the batteries can take the surplus. It is released, after 2 minutes, when they are full or charging at 95 % or more of their maximum power with surplus going to the grid; it is locked again as soon as they discharge or their charge drops below 80 %.
- **Router first**: the tank heats first; the batteries only charge what it does not absorb, until it is hot.
- During a router ON slot (off-peak heating), the batteries do not discharge. The slot is blocked if the tank is already hot or tomorrow's sun is enough.
- The off-peak heating is counted in the night plan: the battery charge takes its power into account to stay within the subscribed power. A note under the router, in the Energy card, says what SEE plans.
- Option "SEE may move the off-peak heating" (Configure → Solar routers, off by default): if the ON slot would exceed the subscribed power or falls during the battery charge (scheduled charge, full charge, calibration), SEE blocks the router's slot and heats the tank itself (forced mode) at another time of the same off-peak hours, for the same duration, up to the slot's temperature.
- If the batteries discharge while the router heats for more than 2 minutes, the router is shed (summer exception: batteries above 90 % and enough sun tomorrow).
- When the router exposes it, its Pw threshold is checked every hour: it must be at least 20 W below the battery target (for example −20 W).
- Never a permanent write into the router; it only takes control with your agreement. Router offline, or set to "Display only" in its card: no command, and protection goes through Zendure's power not to cover.

## Full charge and calibration

According to Zendure support, the batteries may start an automatic charge-level calibration after about 30 days without a 100 % charge. It tries to fill the battery, with the sun or else the grid, and may stop and resume. A 100 % charge once or twice a month usually avoids it; a full discharge is not maintenance and wears the battery; during a calibration, keep the device powered, with a 100 % charge limit and no output power blocked at 0 W. If a calibration stays stuck, contact Zendure support (model, serial number, versions, SOC history).

SEE counts the days since each battery's last full charge ("Full charge" sensor). From 20 days (adjustable in Advanced), it schedules a 100 % charge: a sunny day if the forecast is enough, otherwise the cheapest off-peak night, avoiding the eve of a white or red Tempo day. During a calibration it lets it finish. The "Full charge" list (card, entity, `chef_orchestre_energie.full_charge` service) lets you choose: Automatic, Next sunny day, Tonight, Now, On the chosen date, Skip this cycle.

### Postpone, choose the date and the power (1.4.12)

- **On the chosen date**: start date and time (card, "Full charge start" entity, `at` field of the service). Until then, no automatic full charge: this is also how to postpone tonight's. At that time the charge starts from the grid, even at peak hours, up to 100 %. "Automatic" cancels it.
- **Power**: from 300 W to the batteries' maximum ("Full charge power" entity, `power_w` field), with ha-zendure-solarflow-local ≥ 1.6.0. It applies to "Now", "Tonight" and "On the chosen date". An automatic charge goes back to full power if yours cannot finish within the off-peak hours. The import limit always comes first.
- The card shows the estimated energy, cost and end time before you confirm, and warns if the charge falls at peak hours or after the date from which the batteries may start their own calibration.
- If control is off or Home Assistant is stopped at the chosen time, SEE waits 2 hours at most, then goes back to automatic and notifies you. A charge already started resumes after a restart.
- A calibration started by the battery itself can be neither started nor postponed by SEE.

```yaml
action: chef_orchestre_energie.full_charge
data:
  when: scheduled
  at: "2027-01-16 13:00:00"
  power_w: 1500
```

## Choosing what is driven

The main "Automatic control" switch stops everything. Below it, "Battery control" and one "Router control" per router let you leave a part autonomous; turned back on, the main switch restores those choices.

## Update and removal

- **On update**, SEE removes by itself its settings that have become useless; your settings and what it has learnt are kept. If a script or automation calls a service that no longer exists, Repairs names it: deleting it is up to you, SEE never changes what you created. The message then goes away by itself.
- **On removal** (Settings → Devices & services → SEE → ⋮ → Delete), the batteries and the router get their own management back, then SEE's entities, stored data and messages are erased. Then uninstall the integration in HACS and remove its cards from your dashboards.

## Notifications

Choose a `notify.*` service and the level: evening plan and alerts, alerts only, or none. Messages follow the Home Assistant language.

## Messages and AI assistant (1.5.0)

Configure → **Messages**. Everything stays off until you turn it on.

- **Morning advice**: at the chosen time (07:30 suggested) or at sunrise, on the chosen days. Expected sun, suggested slot for delay-start appliances (at least one hour with 600 W of average solar surplus), Tempo red day, tonight's charge, car charging. Option "only on days with something to do": no message on a day without sun and nothing to shift. The last advice is in the "Advice of the day" sensor and at the top of the card. The last 7 pieces of advice sent can be read again in the card, "Advice received" button (1.5.2).
- **Monthly report**: on the 1st at 8:05 am, for the past month: energy bought and its cost (Tarifs hourly prices), share of sun, battery savings, comparison with the same month last year, and the possible saving with another offer if Tarifs computed it. Kept in the "Monthly report" sensor (full text as an attribute) and behind the "Monthly report" link of the card.
- **Drifting device**: every day at 8:05 am, each large appliance with an energy meter and each device of the Home Assistant Energy dashboard is compared: last 30 days against the same period last year (otherwise the average of the previous 3 months). Alert above +20 % and +5 kWh, at most once per device and per month. For heating and heat pumps, the gap is adjusted to degree-days if an outdoor temperature sensor is set (Configure → Sources). The causes given are leads, not a diagnosis.
- **Written by AI** (optional): choose a Home Assistant AI task entity (`ai_task`, Home Assistant 2025.8 or newer; Google, OpenAI, Anthropic, Ollama…). The AI decides nothing and controls nothing: it puts SEE's figures into sentences. SEE checks its answer: a figure missing from the data, an error or more than 30 seconds, and the fixed text is sent instead, with a log message. Without AI, the same messages are sent with a fixed text.
- **Anonymised data**: even with a model installed at home, only rounded figures (0.1 kWh, €0.10) go to the AI. Devices are replaced by a marker (`[APPAREIL_1]`) and a generic category ("air conditioning", "fridge"… chosen on each large appliance, guessed from the name for the Energy dashboard). Never sent: device and room names, people, home name, position, supplier and offer name (replaced by "Tempo offer", "peak / off-peak offer"…), e-mail addresses, phone or meter numbers. Before each sending, SEE looks for these names in the data: if one is found, nothing is sent and the fixed text is used. Real names are put back in the message once it is back home. The debug log shows exactly what was sent.
- **SMS or notification**: choose an SMS channel (notify entity, or a legacy service such as `notify.free_mobile`) and the next screen sets the channel of each message type: advice, report, drift, night plan, alerts. Notification, SMS or both; a text message is 300 characters at most (the report is summarised with "Details in the app"). Without an SMS channel, this choice does not appear.
- **Try it now**: action `chef_orchestre_energie.send_message` (`message: morning`, `monthly` or `drift`).
- **Questions to the assistant**: SEE declares the "Énergie – SEE" API; add it to your conversation agent (Settings → Voice assistants → agent → control Home Assistant). Read-only tools: `plan_de_la_nuit`, `cout` (period, optional device), `production`, `conseil_du_jour`, `comparatif_offres`. They control nothing; their answers are anonymised the same way (a device named in the question is answered with its category).

Not done yet: snow analysis of the camera image by a vision AI.

## Known limitations

- An unconfirmed special day (`jour_special_confirme: false`) is computed with the normal-day price, then recomputed once confirmed (the plan runs every 15 minutes).
- An unknown Tempo colour uses the colour assumed in the options (white by default), then the plan is recomputed when it is announced.
- The learned consumption does not take the outdoor temperature into account yet.

## Interface with other integrations

### What SEE exposes

The **Automatic control** switch (`switch`, `translation_key: auto_control`) is the stable entity to detect. Its attributes:

| Attribute | Content |
| --- | --- |
| `controlled_device_id` | Driven device (battery or Group) |
| `controlled_device_ids` | Driven device and each member battery |
| `controlled_entities` | Entities SEE commands: mode, import limit, target SOC, and min/max SOC of each battery |
| `interface_version` | `1` |

While control is on, it also declares itself to ha-zendure-solarflow-local (≥ 1.5.0) through the `zendure_local.set_external_control` service (`device_id`, `active`, `controller`, `controlled_keys`), when turned on and then every 15 minutes, and withdraws when control is turned off. Without renewal for 30 minutes, the Zendure card shows all its settings again by itself. With an older Zendure version nothing is declared and everything else works.

### What it reads

SEE reads the other integrations only through their public contracts:

- ha-tarifs-electricite (French keys): `tarifs_electricite.previsions` service, `puissance_souscrite`, `offre`, `prix_actuel`, `tempo_demain` sensors;
- ha-zendure-solarflow-local (English keys): `operating_mode`, `import_limit`, `charge_target_soc`, `electric_level`, `usable_capacity`, `available_energy`, `missing_energy`, `battery_power`, `max_charge_power`, `max_discharge_power`, `regulation_state`, and per battery `min_soc` and `soc_set` (without them the max SOC is not raised on sunny days, with a Repairs alert); since 1.8.0 `peak_limit` (contract limit), since 1.9.0 `charge_power_min`, `discharge_power_min`;
- EV charge tracker (`ev_charge_tracker` domain), if installed, by device and `translation_key`: `en_charge` (attribute `plug_power_entity`), `depart_programme` (≥ 1.5.0; attributes `end_time`, `energy_kwh`, `duration_min`, `power_w`), `energie_restante`, `duree_restante`, `arret_programme`;
- ha-routeur-f1atb ≥ 1.1.0 (`f1atb_routeur` domain): `set_external_control` (key `mode` only) and `set_mode` (with `controller`) services; `routed_power`, `routed_energy_total`, `water_temperature`, `target_reached`, `connected`, `control_enabled`, `status`, `water_heater_power` entities (`load_power`, `on_slot_active`, `routing_power_threshold` read if present).

SEE's own technical keys (entities, values, attributes, services) are in English; displayed names are translated.

## License

MIT © JVmaisGpeur
