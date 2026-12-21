"""Tests for the number of parallel updates of the platforms."""

import importlib

import pytest


@pytest.mark.parametrize(
    ("platform", "expected"),
    [("sensor", 0), ("switch", 1), ("number", 1), ("select", 1)],
)
def test_parallel_updates(platform: str, expected: int) -> None:
    """Test sensors are not limited and writes are sent one at a time."""
    module = importlib.import_module(f"custom_components.goecharger.{platform}")
    assert module.PARALLEL_UPDATES == expected
