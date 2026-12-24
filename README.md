# go-eCharger for Home Assistant

[![hacs_badge](https://img.shields.io/badge/HACS-Default-orange.svg)](https://github.com/custom-components/hacs)
[![Validate with hassfest](https://github.com/cathiele/homeassistant-goecharger/actions/workflows/hassfest.yaml/badge.svg?branch=main)](https://github.com/cathiele/homeassistant-goecharger/actions/workflows/hassfest.yaml)
![installs](https://img.shields.io/badge/dynamic/json?color=41BDF5&logo=home-assistant&label=integration%20usage&suffix=%20installs&cacheSeconds=15600&url=https://analytics.home-assistant.io/custom_integrations.json&query=$.goecharger.total)

Monitor and control a [go-eCharger](https://go-e.com) wallbox from Home Assistant. The integration talks to the charger in your local network (HTTP API v1 or v2) – no cloud account needed.

- [Features](#features)
- [Supported chargers](#supported-chargers)
- [Installation](#installation)
- [Configuration](#configuration)
- [Entities](#entities)
- [Actions](#actions)
- [Examples](#examples)
- [Data updates](#data-updates)
- [Known limitations](#known-limitations)
- [Troubleshooting and reporting issues](#troubleshooting-and-reporting-issues)
- [Removal](#removal)

## Features

- Charging state, power, current, voltage, energy and temperature as sensors, with long-term statistics and for the energy dashboard
- Allow or stop charging with a switch
- Chargers in the network are found automatically
- Change max current, absolute max current, charge limit, stop mode and cable lock mode on the dashboard or in automations
- With the API v2: restart the charger
- With the API v2: switch between 1 and 3 phases
- With the API v2: force charging on or off
- With the API v2: see why the charger charges or not
- With the API v2: charging mode default, eco or Daily Trip, and the highest price for eco
- With the API v2: charge with PV surplus in eco mode, from a set surplus
- With the API v2 (beta): send the power of the grid, PV and battery from Home Assistant sensors to the charger, so it charges with PV surplus without a go-e Controller, see [PV surplus with data from Home Assistant](#pv-surplus-with-data-from-home-assistant-beta)
- With the API v2: allowed current, charging duration and average power
- With the API v2: energy of the session by source (PV, grid, battery, other)
- With the API v2: state of the cable lock
- With the API v2: Wi-Fi signal and grid frequency (diagnostic)
- Several chargers, each as its own device
- Correction factor for older chargers that measure the voltage and energy 5–10 % too low
- Diagnostics download for bug reports
- Texts in English and German

## Supported chargers

go-eCharger models with the **local HTTP API v1 or v2**, e.g. go-eCharger HOME+ / HOMEfix (hardware v2, v3, v4) and Gemini. The API v2 needs hardware v3 or newer.

On newer firmware the local APIs can be disabled: enable the **local HTTP API** (v1, v2 or both) in the go-e app (settings of the charger) before adding the charger. See [API v1 and API v2](#api-v1-and-api-v2).

Tested with real data of hardware v4 / firmware 60.6 (see [tests/fixtures](tests/fixtures/README.md)). Recordings of other models are welcome, see [Opening an issue](#opening-an-issue).

Not supported (yet): the go-e cloud.

## Installation

Requires Home Assistant 2026.6 or newer.

[![Open your Home Assistant instance and open this repository](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=cathiele&repository=homeassistant-goecharger&category=integration)

The button opens the integration in the Marketplace (or in HACS). Or step by step:

**Marketplace** (Home Assistant 2026.11 and newer)
1. Settings → **Marketplace**, search for **go-eCharger**.
2. Open it and select **Install**.
3. Restart Home Assistant if asked (Settings → System → Repairs).

**HACS** (Home Assistant before 2026.11)
1. HACS → search for **go-eCharger**.
2. Open it and select **Download**.
3. Restart Home Assistant.

**Manual**
1. Copy the folder `custom_components/goecharger` of this repository to `custom_components/goecharger` in your Home Assistant configuration folder.
2. Restart Home Assistant.

## Configuration

[![Open your Home Assistant instance and add the go-eCharger integration](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=goecharger)

**Found automatically:** chargers in your network are found by themselves (they announce themselves via mDNS). Settings → Devices & services shows "Discovered: go-eCharger" with the name from the go-e app: choose **Add**, enter a name and the charger is added with the default settings (API automatic). If the IP address of a charger changes, it is updated by itself (not if the charger was set up with a hostname).

**Manually:** Settings → Devices & services → **Add integration** → **go-eCharger**. Add each charger this way, e.g. if it is in another network.

| Setting | Description |
|---|---|
| Host | IP address or hostname of the charger in your network. The charger is checked before it is added. |
| Name | Unique name of the charger. It is used in the entity IDs, e.g. `sensor.goecharger_wallbox_car_status` for the name `wallbox`, and cannot be changed later. |
| Poll interval | How often the status is read, in seconds (default 20, minimum 10). |
| Correction factor | Factor for the "corrected" energy sensors, e.g. `1.05` if the charger measures 5 % too little. `1.0` = no correction. |
| Highest current of the charger | **16 A (11 kW)** or **32 A (22 kW)**. Only used with the API v1: it does not report the model, so the default is 32 A. Choose 16 A for an 11 kW charger: the entities then do not offer more than 16 A. With the API v2 the charger reports its model and this setting is not used. |
| API of the charger | **Automatic** (default): the API v2 if the charger has it, otherwise the API v1. **API v1** or **API v2**: always this API. Chargers added before this setting existed use the API v1 until you change it. See [API v1 and API v2](#api-v1-and-api-v2). |

Each charger has its own setting: e.g. an old charger with the API v1 and a new one with the API v2 can be used at the same time.

### API v1 and API v2

The go-eCharger has two local HTTP APIs. Enable the one you use in the go-e app (settings of the charger → API).

| | API v1 | API v2 |
|---|---|---|
| Chargers | all (hardware v2, v3, v4, Gemini) | hardware v3 and newer, firmware 051 and newer |
| Temperatures with firmware 60.x | not sent (unknown) | sent |
| Values | current in 0.1 A, power in 0.1 kW | current in A, power in W (more decimals) |
| Stop mode | select `stop_mode` | no select: see [Charge limit](#charge-limit) |
| 11 kW or 22 kW | setting "Highest current of the charger" | reported by the charger (16 A or 32 A) |
| Allow charging | `alw` (allowed or not) | force state `frc`: off, or neutral (the charger decides, e.g. with its schedule or eco mode) |
| Device model | "HOME" | e.g. "go-eCharger V4 11 kW" |
| Restart | – | button `restart` |
| Phase switching | – | select `phase_mode` |
| Force charging | – | select `force_state` |
| Charging reason | – | sensor `charging_reason` |
| Charging mode | – | select `charging_mode` |
| Eco: highest price | – | number `eco_max_price` |
| Eco: PV surplus | – | switch `use_pv_surplus`, number `pv_starting_power` |
| Daily Trip | – | time `daily_trip_time`, number `daily_trip_energy` |
| Charging details | – | sensors `allowed_current`, `charging_duration`, `power_average` |
| Energy by source | – | sensors `session_energy_solar`, `_grid`, `_battery`, `_other` |
| Cable lock state | – | sensor `cable_lock_status` |
| Wi-Fi signal, grid frequency | – | diagnostic sensors `wifi_signal`, `grid_frequency` |
| PV data from Home Assistant (beta) | – | option, see [PV surplus with data from Home Assistant](#pv-surplus-with-data-from-home-assistant-beta) |

Change the API: Settings → Devices & services → go-eCharger → ⋮ → **Reconfigure** → API of the charger.

Messages in Settings → System → **Repairs**:
- **The charger also has the API v2:** a charger set up before this setting existed uses the API v1 and also answers with the API v2. Choose **Automatic (API v2)** or **Keep the API v1**, or ignore the message (the charger stays on the API v1).
- **The API … does not answer:** the chosen API does not answer, but the other one does, e.g. the API v1 was disabled in the go-e app. Enable it again in the go-e app (the message then disappears by itself), or switch to the other API. With **Automatic**, the API is detected again without a message.

### Changing the settings

Settings → Devices & services → go-eCharger, next to the charger:

- ⚙ **Configure** (options): poll interval, correction factor and highest current; with the API v2 also [PV data from Home Assistant](#pv-surplus-with-data-from-home-assistant-beta). The charger is reloaded with the new settings.
- ⋮ → **Reconfigure**: host and API. The new address is checked before it is saved.

The name cannot be changed: it is part of the entity IDs.

### configuration.yaml (deprecated)

Chargers in `configuration.yaml` are imported automatically at startup: they then appear under Settings → Devices & services with the same entity IDs. A repair issue tells you when you can remove the `goecharger:` section from `configuration.yaml`.

If a charger cannot be imported (e.g. it is offline at startup), it keeps working from `configuration.yaml` and the import is tried again at the next start; a repair issue tells you why.

<details>
<summary>Format of the YAML configuration</summary>

```yaml
goecharger:
  scan_interval: 20 # optional, seconds
  chargers:
    - name: wallbox
      host: 192.168.1.10
      correction_factor: "1.0" # optional
```

</details>

## Entities

Each charger is a device with these entities. `<name>` is the name of the charger; the entities are shown with the name of the charger, e.g. "wallbox Car status".

### Controls

| Entity | Description |
|---|---|
| `switch.goecharger_<name>_allow_charging` | Charging allowed. Off stops charging. |
| `number.goecharger_<name>_max_current` | Max current for charging, 6 A up to the lowest of: absolute max current, current coding of the connected cable, 16 A with the 16 A adapter. Not written to the charger's flash memory, so it can be changed often (e.g. for solar charging). |
| `number.goecharger_<name>_absolute_max_current` | Absolute max current (configuration), 6 A up to the highest current of the charger. The max current cannot be set higher. |
| `number.goecharger_<name>_charge_limit` | Charge limit in kWh (0.1 kWh steps), `0` = no limit. See [Charge limit](#charge-limit). |
| `select.goecharger_<name>_stop_mode` | Stop mode: `manual` or `kwh_based` (stop when the charge limit is reached). API v1 only. |
| `select.goecharger_<name>_cable_lock_mode` | Cable lock mode (configuration): `unlock_car_first` (locked while a car is connected), `automatic` (unlock when charging is finished), `locked` (always locked). |
| `select.goecharger_<name>_force_state` | Force charging: `neutral` (the charger logic decides: schedule, eco mode, PV surplus), `off`, `on`. The switch "Allow charging" sets `off` or `neutral`. API v2 only. |
| `select.goecharger_<name>_phase_mode` | Phase switching: `auto` (the charger switches, e.g. with PV surplus), `one` (1 phase), `three` (3 phases). Only chargers with phase switching (hardware v3 and newer), API v2 only. The charger pauses charging briefly when it switches. |
| `select.goecharger_<name>_charging_mode` | Charging mode as in the go-e app: `default` (charge at once), `eco` (charge when the electricity price is low or with PV surplus), `next_trip` (Daily Trip: charge the energy for the next trip in time, see the next two rows). API v2 only. |
| `time.goecharger_<name>_daily_trip_time` | Daily Trip: departure time, in the time zone of the charger. API v2 only. |
| `number.goecharger_<name>_daily_trip_energy` | Daily Trip: energy to charge until the departure, in kWh (0 to 100, 0.1 steps). API v2 only. |
| `number.goecharger_<name>_eco_max_price` | Eco mode charges when the electricity price is below this price, in ct/kWh (-100 to 100, 0.1 steps). Needs a dynamic electricity tariff in the go-e app. API v2 only. |
| `switch.goecharger_<name>_use_pv_surplus` | Eco mode also charges with PV surplus. The charger needs the PV data (go-e Controller, a supported inverter in the go-e app or [PV data from Home Assistant](#pv-surplus-with-data-from-home-assistant-beta)). API v2 only. |
| `number.goecharger_<name>_pv_starting_power` | PV surplus in W from which eco mode starts charging (0 to 22,000 W, 10 W steps). API v2 only. |
| `button.goecharger_<name>_restart` | Restarts the charger (configuration). It is unavailable for a few seconds. API v2 only. |

### Sensors

| Entity ID `sensor.goecharger_<name>_…` | Description | Unit |
|---|---|---|
| `car_status` | Car status: `Charger ready, no vehicle`, `charging`, `Waiting for vehicle`, `charging finished, vehicle still connected` | |
| `charger_err` | Error: `OK`, `RCCB`, `PHASE`, `NO_GROUND`, `INTERNAL` | |
| `p_all` | Power | kW |
| `p_l1`, `p_l2`, `p_l3`, `p_n` | Power per phase | kW |
| `i_l1`, `i_l2`, `i_l3` | Current per phase | A |
| `u_l1`, `u_l2`, `u_l3`, `u_n` | Voltage per phase | V |
| `lf_l1`, `lf_l2`, `lf_l3`, `lf_n` | Power factor per phase | % |
| `current_session_charged_energy` | Energy of the current charging session | kWh |
| `energy_total` | Total energy charged (for the energy dashboard) | kWh |
| `current_session_charged_energy_corrected`, `energy_total_corrected` | The same, multiplied by the correction factor | kWh |
| `charger_temp` | Temperature | °C |
| `charger_max_current` | Max current setting | A |
| `charger_absolute_max_current` | Absolute max current setting | A |
| `cable_max_current` | Current coding of the connected cable (0 = no cable) | A |
| `charge_limit` | Charge limit setting | kWh |
| `stop_mode` | Stop mode setting: `manual`, `kWh based` | |
| `cable_lock_mode` | Cable lock mode setting: `0`, `1`, `2` (see the select) | |
| `charger_access` | Access control: `free`, `rfid/app`, `cost based / automatic` | |
| `unlocked_by_card` | Number of the RFID card used (`0` = none) | |
| `allowed_current` | Current the car may charge with now (after all limits). API v2 only. | A |
| `charging_duration` | Duration of the current charging, or of the last one. API v2 only. | s |
| `power_average` | Charging power averaged over 30 seconds. API v2 only. | W |
| `session_energy_solar`, `session_energy_grid`, `session_energy_battery`, `session_energy_other` | Energy of the session by source. Only split with PV data (go-e Controller, a supported inverter or [PV data from Home Assistant](#pv-surplus-with-data-from-home-assistant-beta)); otherwise everything is `other`. API v2, firmware 60 and newer. | kWh |
| `cable_lock_status` | State of the cable lock: `unlocked`, `locked`, `unlock_failed`, `lock_failed`, `unlocked_power_outage`. API v2 only. | |
| `charging_reason` | Why the charger charges or not, e.g. `pv_surplus`, `force_state_off`, `energy_limit` (charge limit reached), `scheduler`. API v2 only. | |

Diagnostic sensors (shown under "Diagnostic" on the device page): phases before and after the contactor (`pre_contactor_l1` … `post_contactor_l3`), temperatures of the single sensors (`charger_temp0` … `charger_temp3`), `adapter`, `wifi`, `wifi_enabled`, `wifi_ssid`, `firmware`, `serial_number`, `timezone_offset`, `timezone_dst_offset`; with the API v2 also `wifi_signal` (dBm) and `grid_frequency` (Hz), and with [PV data from Home Assistant](#pv-surplus-with-data-from-home-assistant-beta) `pv_data_grid`, `pv_data_pv`, `pv_data_battery` and `pv_data_age`.

For new chargers, the phases before and after the contactor, the single temperatures, `firmware`, `serial_number`, `wifi_ssid`, `wifi_enabled`, the time zone offsets, `wifi_signal` and `grid_frequency` are disabled; enable them on the device page if needed (firmware and serial number are also shown in the device info).

While a charger is not reachable, its entities are `unavailable`.

### Charge limit

Charging stops when the car has charged this energy in the current session (sensor `current_session_charged_energy`).

**API v1:** two settings.
1. Set the charge limit, e.g. 15 kWh.
2. Set the stop mode to `kwh_based`.

With the stop mode `manual`, the charger keeps the charge limit but does not stop.

**API v2:** one setting. There is no stop mode: the charger stops as soon as a charge limit is set.
- Charge limit 15 kWh: stops after 15 kWh.
- Charge limit `0`: no limit (same as `manual` with the API v1).

The sensor `stop_mode` shows `kWh based` while a charge limit is set, `manual` without.

## Actions

The entities above are the easiest way to change settings. The actions do the same and can change all chargers at once.

| Action | Fields |
|---|---|
| `goecharger.set_max_current` | `max_current` (6–32 A), `charger_name` (optional) |
| `goecharger.set_absolute_max_current` | `charger_absolute_max_current` (6–32 A), `charger_name` (optional) |
| `goecharger.set_charge_limit` | `charge_limit` (kWh, `0` = no limit), `charger_name` (optional) |
| `goecharger.set_cable_lock_mode` | `cable_lock_mode` (`0` unlock car first, `1` automatic, `2` locked), `charger_name` (optional) |

- Without `charger_name`, the setting is sent to all chargers.
- Values can be numbers or the entity ID of an entity whose state is the value, e.g. `input_number.charge_limit`.
- Invalid values and unknown chargers are reported as an error of the action.

```yaml
action: goecharger.set_max_current
data:
  charger_name: wallbox
  max_current: 10
```

## PV surplus with data from Home Assistant (beta)

> [!CAUTION]
> **Beta.** Tested with one charger (hardware v4, firmware 60.6) so far. Do not use it together with a go-e Controller, an inverter set up in the go-e app or another system that controls the charger (e.g. evcc). Feedback is welcome: please open an issue with the [diagnostics](#diagnostics) attached.

In eco mode with PV surplus, the charger itself decides when and with how much current it charges. It needs the power at the grid connection, which it usually gets from a go-e Controller or a supported inverter. With this option, Home Assistant sends the values of your sensors instead (API key `ids`). The charger does the rest: start power, phase switching, minimum charging time and so on, as set in the go-e app.

**Requirements**

- API v2 (see [API v1 and API v2](#api-v1-and-api-v2)).
- A sensor with the power at the grid connection (all phases together), in W or kW. Optionally sensors for the PV production and the home battery.
- No go-e Controller or inverter in the go-e app, and no other system that controls the charger, e.g. evcc: they would work against each other.

**Setting it up**

1. Settings → Devices & services → go-eCharger → ⚙ **Configure**: switch on **Send PV data from Home Assistant**.
2. Choose how the grid and the battery are measured:
   - **One sensor with a sign**: grid from the grid positive and to the grid negative; battery discharging positive and charging negative. If your sensor shows it the other way round, switch on **Invert the sign**.
   - **Two sensors**, both positive: from the grid and to the grid; battery charging and discharging.
3. Choose the sensors. Only power sensors (W, kW) are offered; each needs a value at the moment.
4. Check the values: the last step shows what the charger will get and the house consumption that follows from it. If it is negative, a sign is probably wrong.
5. In the go-e app, or with the entities of this integration: charging mode **eco** (`charging_mode`), **PV surplus** on (`use_pv_surplus`, start power `pv_starting_power`) and force charging **neutral** (`force_state`; with `off` the charger does not charge).

Several PV systems or batteries: combine them first with the helper **Sensor group** (Settings → Devices & services → Helpers → Create helper → Group → Sensor group, type **Sum**).

**How it works**

- The values are sent every 5 seconds. The charger keeps them for about 10 seconds.
- If the grid value is missing (sensor `unavailable`, Home Assistant restarting), nothing is sent: after about 10 seconds the charger stops charging with PV surplus. This is logged once. A missing PV or battery value is left out.
- The charger needs about a minute to start charging after the surplus is reached (it may simulate unplugging the car to wake it up).
- Diagnostic sensors show what the charger received: `pv_data_grid`, `pv_data_pv`, `pv_data_battery` (W) and `pv_data_age` (s). They are updated with the poll interval.
- The diagnostics contain the chosen sensors and the last values sent.

## Examples

The examples use a charger named `wallbox`.

### Charge with solar surplus

With the API v2, [PV surplus with data from Home Assistant](#pv-surplus-with-data-from-home-assistant-beta) lets the charger do this itself. With the API v1, an automation can adjust the max current every minute to the power that is available: what is fed into the grid (`sensor.grid_export_power` in W, replace it with your sensor) plus what the car is charging with. 690 W per ampere is for 3-phase charging at 230 V; use 230 for 1-phase. With the API v2, set **Phase switching** to `one` to charge with less surplus (from 1.4 kW instead of 4.1 kW).

```yaml
automation:
  - alias: "Wallbox: charge with solar surplus"
    triggers:
      - trigger: time_pattern
        minutes: "/1"
    conditions:
      - condition: state
        entity_id: sensor.goecharger_wallbox_car_status
        state: "charging"
    actions:
      - action: number.set_value
        target:
          entity_id: number.goecharger_wallbox_max_current
        data:
          value: >
            {% set surplus = states('sensor.grid_export_power') | float(0)
               + states('sensor.goecharger_wallbox_p_all') | float(0) * 1000 %}
            {{ [6, [16, (surplus / 690) | int] | min] | max }}
```

### Notify when charging is finished

Replace `notify.notify` with your notification action, e.g. `notify.mobile_app_<phone>`.

```yaml
automation:
  - alias: "Wallbox: charging finished"
    triggers:
      - trigger: state
        entity_id: sensor.goecharger_wallbox_car_status
        to: "charging finished, vehicle still connected"
    actions:
      - action: notify.notify
        data:
          message: >
            The car is charged
            ({{ states('sensor.goecharger_wallbox_current_session_charged_energy') }} kWh).
```

### Dashboard card

```yaml
type: entities
title: Wallbox
entities:
  - sensor.goecharger_wallbox_car_status
  - switch.goecharger_wallbox_allow_charging
  - number.goecharger_wallbox_max_current
  - select.goecharger_wallbox_stop_mode
  - number.goecharger_wallbox_charge_limit
  - sensor.goecharger_wallbox_p_all
  - sensor.goecharger_wallbox_current_session_charged_energy
  - sensor.goecharger_wallbox_energy_total
```

## Data updates

The status of each charger is read every 20 seconds (see Poll interval under [Configuration](#configuration)), and right after a setting was changed. If a charger is not reachable, its entities are `unavailable` until it answers again; this is logged once, not at every update.

## Known limitations

- Some entities only exist with the API v2, see [API v1 and API v2](#api-v1-and-api-v2).
- With the API v1 the charger does not report whether it is an 11 kW or a 22 kW model: set the highest current yourself (see [Configuration](#configuration)).
- Hardware v2 with firmware 042: the max current set by the integration may not be shown by the charger ([#84](https://github.com/cathiele/homeassistant-goecharger/issues/84)).
- Chargers with firmware 60.x send no temperature via the API v1 (checked with hardware v4): the temperature sensors are unknown. Use the API v2 to get them.
- The charge limit set by the integration may not be shown in the go-e app ([#78](https://github.com/cathiele/homeassistant-goecharger/issues/78)).
- PV surplus with data from Home Assistant is a beta: see [its section](#pv-surplus-with-data-from-home-assistant-beta).
- Automatic discovery needs mDNS in the network of Home Assistant (not across VLANs without an mDNS repeater). Checked with firmware 60.6 (hardware v4); older chargers may not announce themselves: add them manually.

## Troubleshooting and reporting issues

### Diagnostics

Settings → Devices & services → go-eCharger → ⋮ (next to the charger) → **Download diagnostics**.

The file contains:
- `entry`, `options`: the settings of the charger
- `status`: the values as shown by the sensors
- `last_writes`: the last 10 settings sent to the charger (actions and entities) with time and result
- `fixture`: the raw response of the charger (`/status` with the API v1, `/api/status` with the API v2)
- `pv_data`: with [PV data from Home Assistant](#pv-surplus-with-data-from-home-assistant-beta), the chosen sensors, the last values sent and the last problem

Serial number, Wi-Fi name and keys, RFID cards, cloud credentials and the charger's address are removed. Please still look through the file before sharing it.

For a charger that is still set up from `configuration.yaml`, use `script/record_status.py` (see [tests/fixtures](tests/fixtures/README.md)).

### Debug log

Settings → Devices & services → go-eCharger → **Enable debug logging**, reproduce the problem, then **Disable debug logging** to download the log.

### Opening an issue

Please add to the [bug report](https://github.com/cathiele/homeassistant-goecharger/issues/new?template=bug_report.md):
- the diagnostics file
- for problems with a setting (e.g. max current): diagnostics downloaded **before** and **after** changing it
- the debug log, if there are errors

Recordings of other hardware or firmware versions also help to extend the tests: save the `fixture` block as a file in `tests/fixtures/` and fill in the hardware version and a label.

## Removal

1. Settings → Devices & services → go-eCharger → ⋮ next to the charger → **Delete**. Repeat for each charger.
2. Remove the `goecharger:` section from `configuration.yaml`, if there is one.
3. Uninstall the integration in the Marketplace or HACS (or delete `custom_components/goecharger`) and restart Home Assistant.
