"""The sensors keep the values they had with the goecharger library.

aiogoecharger reads the status of the charger; status.py turns it into the
values of the sensors. For every recorded status, the values must be the
same as those of goecharger 0.2.1 (same keys, values and types).
"""

import json
from pathlib import Path
import random
from unittest.mock import MagicMock

from aiogoecharger import ApiVersion, GoeCharger
from goecharger.goecharger import GoeChargerStatusMapper
import pytest

from custom_components.goecharger.status import to_sensor_values

from .conftest import FakeSession, answer
from .const import CHARGER_HOST, FIXTURE_CHARGING

FIXTURES = sorted((Path(__file__).parent / "fixtures").glob("*.json"))


def _status(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))["status"]


async def _assert_same_values(status: dict) -> None:
    expected = GoeChargerStatusMapper().mapApiStatusResponse(status)
    api = GoeCharger(
        CHARGER_HOST,
        session=FakeSession(MagicMock(return_value=answer(status))),
        api_version=ApiVersion.V1,
    )
    values = to_sensor_values(await api.async_get_status())
    assert values.keys() == expected.keys()
    for key, value in expected.items():
        assert values[key] == value, key
        assert type(values[key]) is type(value), key


@pytest.mark.parametrize("path", FIXTURES, ids=[path.name for path in FIXTURES])
async def test_recorded_status(path: Path) -> None:
    """Recorded answers of chargers with firmware 033 to 60.6."""
    await _assert_same_values(_status(path))


@pytest.mark.parametrize(
    "changes",
    [
        # Firmware 060.x: no temperature via the API v1
        {},
        {"tmp": "33"},
        {"tma": [21, 15.5]},
        {"tma": [29.875, 34.375, 30, 31.25]},
        # A sensor that sends null (#60)
        {"tma": [30.5, None, 31.0, None]},
        {"tma": [None, None]},
        {"err": "99"},
        {"car": "7"},
        {"ast": "2"},
        {"stp": "2", "dwo": "23"},
        {"adi": "1"},
        {"ust": "2"},
        {"wst": "1", "wen": "0"},
        {"wss": ""},
        {"tof": "98", "tds": "0"},
        {"pha": "0"},
        {"nrg": [230, 231, 229, 0, 160, 161, 159, 37, 37, 36, 0, 110, 100, 99, 98, 0]},
    ],
    ids=str,
)
async def test_status_variants(changes: dict) -> None:
    """Values the recorded answers do not contain."""
    await _assert_same_values(
        {**_status(Path(__file__).parent / "fixtures" / FIXTURE_CHARGING), **changes}
    )


async def test_missing_values() -> None:
    """Keys the charger does not send."""
    status = _status(Path(__file__).parent / "fixtures" / FIXTURE_CHARGING)
    for key in ("nrg", "pha", "tma", "car", "fwv", "sse", "wst", "tof", "dws", "dwo"):
        await _assert_same_values({k: v for k, v in status.items() if k != key})


async def test_measurements_with_decimals() -> None:
    """Firmware 60.x sends voltage, current and power factor with decimals."""
    rnd = random.Random(1)
    status = _status(Path(__file__).parent / "fixtures" / FIXTURE_CHARGING)
    for _ in range(500):
        nrg = [
            # Power (index 7-11) is sent in whole 0.1 kW / 0.01 kW
            rnd.randint(0, 9999)
            if 7 <= index <= 11
            else round(rnd.uniform(0, 400), rnd.choice([0, 1, 2, 3, 7]))
            for index in range(16)
        ]
        await _assert_same_values({**status, "nrg": nrg})
