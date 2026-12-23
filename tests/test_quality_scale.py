"""Tests for quality_scale.yaml: every rule is listed with a valid status."""

from pathlib import Path

import yaml

FILE = Path(__file__).parent.parent / "custom_components" / "goecharger" / "quality_scale.yaml"

# https://contributors.home-assistant.io/core/quality-scale/rules/
RULES = {
    # Bronze
    "action-setup", "appropriate-polling", "brands", "common-modules", "config-flow",
    "config-flow-test-coverage", "dependency-transparency", "docs-actions",
    "docs-conditions", "docs-high-level-description", "docs-installation-instructions",
    "docs-removal-instructions", "docs-triggers", "entity-event-setup",
    "entity-unique-id", "has-entity-name", "runtime-data", "test-before-configure",
    "test-before-setup", "unique-config-entry",
    # Silver
    "action-exceptions", "config-entry-unloading", "docs-configuration-parameters",
    "docs-installation-parameters", "entity-unavailable", "integration-owner",
    "log-when-unavailable", "parallel-updates", "reauthentication-flow", "test-coverage",
    # Gold
    "devices", "diagnostics", "discovery", "discovery-update-info", "docs-data-update",
    "docs-examples", "docs-known-limitations", "docs-supported-devices",
    "docs-supported-functions", "docs-troubleshooting", "docs-use-cases",
    "dynamic-devices", "entity-category", "entity-device-class",
    "entity-disabled-by-default", "entity-translations", "exception-translations",
    "icon-translations", "reconfiguration-flow", "repair-issues", "stale-devices",
    # Platinum
    "async-dependency", "inject-websession", "strict-typing",
}


def test_every_rule_listed() -> None:
    """Test the file lists each rule once, no more and no less."""
    rules = yaml.safe_load(FILE.read_text(encoding="utf-8"))["rules"]

    assert set(rules) == RULES


def test_status_valid() -> None:
    """Test each status is done, todo or exempt; exempt needs a reason."""
    rules = yaml.safe_load(FILE.read_text(encoding="utf-8"))["rules"]

    for rule, value in rules.items():
        if isinstance(value, dict):
            assert value["status"] in ("done", "todo", "exempt"), rule
            if value["status"] == "exempt":
                assert value.get("comment"), rule
        else:
            assert value in ("done", "todo"), rule
