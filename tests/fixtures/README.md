# Recorded charger data

Each file holds the response of `GET http://<charger>/status` (local HTTP API v1)
of a real charger, recorded with `script/record_status.py`. Serial number,
Wi-Fi name and keys, RFID card IDs and names and MQTT/cloud credentials are
replaced by the script.

| File | Hardware | Firmware | State |
|---|---|---|---|
| `status_v3_fw60.6_idle.json` | v3 | 60.6 | no car connected |
| `status_v3_fw60.6_connected.json` | v3 | 60.6 | car connected, charging not allowed |
| `status_v3_fw60.6_charging.json` | v3 | 60.6 | charging on one phase, 6 A |
| `status_v3_fw60.6_charging_amx10.json` | v3 | 60.6 | charging on three phases after `goecharger.set_max_current` to 10 A |

Recordings of other hardware and firmware versions are welcome:

    python3 script/record_status.py <charger ip> --hardware v2 --label charging

Without a computer in the charger's network, the same data can be taken from
Home Assistant: Settings → Devices & services → go-eCharger → ⋮ → Download
diagnostics. Save the `fixture` block as a new file here and fill in
`_meta.hardware` and `_meta.label`.
