"""Fixtures for go-eCharger tests."""

from collections.abc import Generator
import json
from pathlib import Path
from unittest.mock import MagicMock, PropertyMock, patch
from urllib.parse import parse_qsl, unquote, urlsplit

import pytest

from .const import CHARGER_HOST, FIXTURE_IDLE

FIXTURES = Path(__file__).parent / "fixtures"


def load_v2_status(name: str) -> dict:
    """Return the API v2 /api/status of a recorded fixture in fixtures/v2."""
    return load_status(f"v2/{name}")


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


class FakeResponse:
    """Answer of the charger: the JSON of response.json()."""

    def __init__(self, response) -> None:
        """Initialize the answer."""
        self._response = response
        self.status = 200

    async def text(self) -> str:
        """Return the body."""
        if self._response is None:
            return "<html>not JSON</html>"
        return json.dumps(self._response.json())

    async def __aenter__(self):
        """Enter the context."""
        return self

    async def __aexit__(self, *args) -> None:
        """Leave the context."""


class FakeSession:
    """HTTP session that passes every request to mock(url).

    v2 maps a host to the status of a charger with the API v2; other hosts
    only have the API v1.
    """

    def __init__(self, mock: MagicMock, v2: dict[str, dict] | None = None) -> None:
        """Initialize the session."""
        self._mock = mock
        self._v2 = v2 or {}

    async def get(self, url, *args, **kwargs) -> FakeResponse:
        """Send GET url.

        A ValueError of mock is an answer that is not JSON. The simulated
        charger only has the API v1: /api/... answers with HTTP 404.
        """
        if "/api/" in str(url):
            parts = urlsplit(str(url))
            status = self._v2.get(parts.hostname)
            if status is None:
                response = FakeResponse(None)
                response.status = 404
                return response
            self._mock(str(url))
            if parts.path == "/api/set":
                values = {key: json.loads(value) for key, value in parse_qsl(parts.query)}
                status.update(values)
                return FakeResponse(answer(dict.fromkeys(values, True)))
            return FakeResponse(answer(status))
        try:
            return FakeResponse(self._mock(str(url)))
        except ValueError:
            return FakeResponse(None)


def apply_payload(status: dict, url: str) -> dict:
    """Return the status after GET /mqtt?payload=<key>=<value>, as the charger does."""
    if "/mqtt?payload=" in url:
        key, _, value = unquote(url.split("/mqtt?payload=", 1)[1]).partition("=")
        status[key] = value
    return status


def answer(status: dict) -> MagicMock:
    """Return an answer of the charger with the status."""
    response = MagicMock()
    response.json.return_value = status
    return response


def charger_error(error):
    """Return a patch for new connections that fail with error."""
    return patch(
        "custom_components.goecharger.coordinator.async_get_clientsession",
        return_value=FakeSession(MagicMock(side_effect=error)),
    )


@pytest.fixture
def mock_charger(charger_fixture: str) -> Generator[MagicMock]:
    """Simulate a charger at CHARGER_HOST answering with a recorded status.

    Only the HTTP layer is replaced: aiogoecharger parses the recorded
    response exactly as it would a real one. mock(url) is called for every
    request; a setting (GET /mqtt?payload=...) changes the status.
    """
    status = load_status(charger_fixture)

    def fake_get(url, *args, **kwargs):
        assert url.startswith(f"http://{CHARGER_HOST}/"), url
        return answer(apply_payload(status, url))

    mock = MagicMock(side_effect=fake_get)
    with patch(
        "custom_components.goecharger.coordinator.async_get_clientsession",
        return_value=FakeSession(mock),
    ):
        yield mock


@pytest.fixture
def entity_registry_enabled_by_default() -> Generator[None]:
    """Enable all entities, also those disabled by default (as in HA core)."""
    with patch(
        "homeassistant.helpers.entity.Entity.entity_registry_enabled_default",
        new_callable=PropertyMock,
        return_value=True,
    ):
        yield
