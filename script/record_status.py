#!/usr/bin/env python3
"""Record an anonymized go-eCharger API v1 status response as a test fixture.

Usage (on a computer in the same network as the charger):

    python3 script/record_status.py 192.168.1.50 --hardware v3 --label charging

Writes e.g. status_v3_fw60.6_charging.json in the current directory; test
fixtures live in tests/fixtures/.
Only the Python standard library is needed. The charger must have the
local HTTP API v1 enabled (go-e app: Internet -> Advanced settings).

Values that identify you or grant access (serial number, Wi-Fi name and
keys, RFID card IDs and names, MQTT/cloud credentials) are replaced
before the file is written. Please still look through the file before
sharing it.
"""

import argparse
import datetime
import json
import re
import sys
import urllib.request

# Keys of the API v1 /status response that must not be shared.
REDACT = {
    "sse": "000000",  # serial number
    "wss": "SSID",  # Wi-Fi network name
    "wke": "********",  # Wi-Fi password (already masked by most firmwares)
    "wak": "********",  # hotspot / access key
    "mcs": "",  # MQTT/cloud server
    "mcu": "",  # MQTT/cloud user
    "mck": "",  # MQTT/cloud key
}
# RFID card IDs (rca, rcr, rcd, rc1..rc9) and card names (rna, rnm, rne, rn1..rn9)
CARD_KEY = re.compile(r"^r[cn][a-z0-9]$")
# Anything else that looks like a secret in firmwares we don't know yet.
SECRET_KEY = re.compile(r"(pass|pwd|key|token|secret)", re.IGNORECASE)


def anonymize(status: dict) -> dict:
    result = {}
    for key, value in status.items():
        if key in REDACT:
            result[key] = REDACT[key]
        elif CARD_KEY.match(key) and value not in ("", None):
            result[key] = "REDACTED"
        elif SECRET_KEY.search(key):
            result[key] = "********"
        else:
            result[key] = value
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("host", help="IP address or hostname of the charger")
    parser.add_argument("--hardware", required=True, help="e.g. v2, v3, v4, gemini")
    parser.add_argument(
        "--label",
        default="snapshot",
        help="what the charger is doing, e.g. idle, connected, charging, finished",
    )
    args = parser.parse_args()

    url = f"http://{args.host}/status"
    try:
        with urllib.request.urlopen(url, timeout=10) as response:
            body = response.read().decode("utf-8")
    except OSError as err:
        print(f"Cannot reach {url}: {err}", file=sys.stderr)
        return 1

    try:
        status = json.loads(body)
    except json.JSONDecodeError:
        print(f"{url} did not return JSON. Is API v1 enabled?", file=sys.stderr)
        print(body[:500], file=sys.stderr)
        return 1

    firmware = str(status.get("fwv", "unknown"))
    fixture = {
        "_meta": {
            "hardware": args.hardware,
            "firmware": firmware,
            "label": args.label,
            "recorded": datetime.date.today().isoformat(),
            "source": "GET /status (API v1), anonymized by record_status.py",
        },
        "status": anonymize(status),
    }

    filename = f"status_{args.hardware}_fw{firmware}_{args.label}.json"
    with open(filename, "w", encoding="utf-8") as file:
        json.dump(fixture, file, indent=2, ensure_ascii=False)
        file.write("\n")
    print(f"Written {filename} ({len(status)} keys). Please review it before sharing.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
