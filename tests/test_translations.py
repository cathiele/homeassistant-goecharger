"""Tests for the translations of go-eCharger."""

import json
from pathlib import Path
import re
import string

import pytest

COMPONENT = Path(__file__).parent.parent / "custom_components" / "goecharger"
TRANSLATIONS = COMPONENT / "translations"


def _load(language: str) -> dict:
    return json.loads((TRANSLATIONS / f"{language}.json").read_text(encoding="utf-8"))


def _placeholders(message: str) -> set[str]:
    return {name for _, name, _, _ in string.Formatter().parse(message) if name}


def test_every_exception_key_is_translated() -> None:
    """Test each translation_key raised in the code has an English text."""
    code = "\n".join(path.read_text() for path in COMPONENT.glob("*.py"))
    keys = set(
        re.findall(r'translation_domain=DOMAIN,\s*translation_key="([a-z_]+)"', code)
    )
    assert keys
    assert keys <= set(_load("en")["exceptions"])


@pytest.mark.parametrize("language", ["de"])
def test_exceptions_match_english(language: str) -> None:
    """Test the translated exception texts have the same keys and placeholders."""
    english = _load("en")["exceptions"]
    translated = _load(language)["exceptions"]

    assert set(translated) == set(english)
    for key, value in english.items():
        assert _placeholders(translated[key]["message"]) == _placeholders(
            value["message"]
        ), key
