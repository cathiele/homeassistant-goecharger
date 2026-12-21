"""Fixtures for go-eCharger tests."""

from collections.abc import Generator
import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from .const import CHARGER_HOST, FIXTURE_IDLE

FIXTURES = Path(__file__).parent / "fixtures"


def load_status(name: str) -> dict:
    """Return the raw API v1 /status response of a recorded fixture."""
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))["status"]


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Enable loading of custom integrations in all tests."""
    return


@pytest.fixture
def charger_fixture() -> str:
    """Name of the recorded status to serve (override with parametrize)."""
    return FIXTURE_IDLE


@pytest.fixture
def mock_charger(charger_fixture: str) -> Generator[MagicMock]:
    """Simulate a charger at CHARGER_HOST answering with a recorded status.

    Only the HTTP layer is replaced: the goecharger library parses the
    recorded response exactly as it would a real one.
    """
    status = load_status(charger_fixture)

    def fake_get(url, *args, **kwargs):
        assert url.startswith(f"http://{CHARGER_HOST}/"), url
        response = MagicMock()
        response.json.return_value = status
        return response

    with patch("goecharger.goecharger.requests.get", side_effect=fake_get) as mock:
        yield mock
