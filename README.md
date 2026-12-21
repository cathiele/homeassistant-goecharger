# Home Assistant integration for the go-eCharger (WIP)

[![hacs_badge](https://img.shields.io/badge/HACS-Default-orange.svg)](https://github.com/custom-components/hacs)
[![Validate with hassfest](https://github.com/cathiele/homeassistant-goecharger/actions/workflows/hassfest.yaml/badge.svg?branch=main)](https://github.com/cathiele/homeassistant-goecharger/actions/workflows/hassfest.yaml)

Integration for Homeassistant to view and Control the go-eCharger for electric Vehicles via the local ip-interface via API Version 1. In newer chargers the V1 API has to be enabled via the App first.

## Features
- attributes from charger available as sensors
- switch to turn off/on charger
- set charge limit in kWh (0.1 kWh steps)
- set max current for charging in ampere (6-32A)
- set absolute maximum current for charging (max can not be set higher than "absolute max")
- change max current, absolute max current, charge limit and cable lock mode directly on the dashboard (number and select entities, see [Settings](#settings))
- no cloud connection needed to control the charger - only local ip-access needed.
- correction factor for older devices which often present 5-10% lower voltage and therefore energy values

# Warning: WIP - Breaking changes possible
This is the first version of the Integration so there are still breaking changes possible.

# Installation

- clone this repository
```
git clone https://github.com/cathiele/homeassistant-goecharger.git
```
- copy the content of the `custom_components`-Folder to the `custom_components` folder of your home-assistant installation

```
# mkdir -p <your-ha-config-dir>/custom_components
# cp -r custom_components/goecharger <your-ha-config-dir>/custom_components
```

* setup your Charger in the `configuration.yaml` (for always connected chargers):

```yaml
goecharger:
  chargers:
    - name: charger1
      host: <ip of your charger>
    - name: charger2
      host: <ip or hostname of charger 2>
      correction_factor: factor for correction for total and session charged 
```

# Settings

Each charger has these entities to change its settings (`<name>` is the name of the charger):

| Entity | Setting | Range |
|---|---|---|
| `number.goecharger_<name>_max_current` | Max current (temporary, not written to the charger's flash memory) | 6 A up to the lowest of: absolute max current, current coding of the connected cable, 16 A with the 16 A adapter |
| `number.goecharger_<name>_absolute_max_current` | Absolute max current | 6 A up to the highest current of the charger |
| `number.goecharger_<name>_charge_limit` | Charge limit, `0` = no limit | 0–100 kWh |
| `select.goecharger_<name>_cable_lock_mode` | Cable lock mode | locked while a car is connected / unlock when charging is finished / always locked |

The services (`goecharger.set_max_current`, `goecharger.set_absolute_max_current`, `goecharger.set_charge_limit`, `goecharger.set_cable_lock_mode`) keep working, e.g. for automations.

## Highest current of the charger (11 kW / 22 kW)

The charger does not report whether it is an 11 kW (16 A) or a 22 kW (32 A) model. The default is 32 A. For an 11 kW charger, choose **16 A (11 kW)**, so the entities do not offer currents above 16 A:
- when adding the charger, or
- later: Settings → Devices & services → go-eCharger → ⋮ (next to the charger) → **Reconfigure**. There you can also change the address, poll interval and correction factor.

Chargers configured in `configuration.yaml` always allow up to 32 A.

# Troubleshooting and reporting issues

## Diagnostics

Settings → Devices & services → go-eCharger → ⋮ (next to the charger) → **Download diagnostics**.

The file contains:
- `status`: the values as shown by the sensors
- `last_writes`: the last 10 settings sent to the charger (services and the "Charging allowed" switch) with time and result
- `fixture`: the raw response of the charger (`http://<charger>/status`)

Serial number, Wi-Fi name and keys, RFID cards, cloud credentials and the charger's address are removed. Please still look through the file before sharing it.

Diagnostics are available for chargers set up in the UI, not for chargers configured in `configuration.yaml`. For those, use `script/record_status.py` (see [tests/fixtures](tests/fixtures/README.md)).

## Debug log

Settings → Devices & services → go-eCharger → **Enable debug logging**, reproduce the problem, then **Disable debug logging** to download the log.

## Opening an issue

Please add to the [bug report](https://github.com/cathiele/homeassistant-goecharger/issues/new?template=bug_report.md):
- the diagnostics file
- for problems with a setting (e.g. max current): diagnostics downloaded **before** and **after** calling the service
- the debug log, if there are errors

Recordings of other hardware or firmware versions also help to extend the tests: save the `fixture` block as a file in `tests/fixtures/` and fill in the hardware version and a label.

# Sample View
![screenshot of Home Assistant](doc/ha_entity_view.png)

# Example Config

## Lovelace-UI Card Example

**Important: Replace `111111` with your chargers name.**

```yaml
cards:
entities:
  - entity: switch.goecharger_111111_allow_charging
  - entity: number.goecharger_111111_charge_limit
  - entity: number.goecharger_111111_max_current
  - entity: sensor.goecharger_111111_car_status
  - entity: sensor.goecharger_111111_charger_temp
  - entity: sensor.goecharger_111111_current_session_charged_energy
  - entity: sensor.goecharger_111111_current_session_charged_energy_corrected
  - entity: sensor.goecharger_111111_p_all
  - entity: sensor.goecharger_111111_p_l1
  - entity: sensor.goecharger_111111_p_l2
  - entity: sensor.goecharger_111111_p_l3
  - entity: sensor.goecharger_111111_u_l1
  - entity: sensor.goecharger_111111_u_l2
  - entity: sensor.goecharger_111111_u_l3
  - entity: sensor.goecharger_111111_i_l1
  - entity: sensor.goecharger_111111_i_l2
  - entity: sensor.goecharger_111111_i_l3
  - entity: sensor.goecharger_111111_energy_total
  - entity: sensor.goecharger_111111_energy_total_corrected
show_header_toggle: false
title: EV Charger (go-eCharger)
type: entities
```
