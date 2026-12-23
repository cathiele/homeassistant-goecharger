# AGENTS.md

Instructions for AI coding agents (and humans) working on this repository.

## Project

Home Assistant custom integration for the go-eCharger (go-e). It talks to the
charger locally over HTTP, with the API v1 or v2, through the library
[`aiogoecharger`](https://github.com/vistalba/aiogoecharger). Distributed
with HACS.

## References

- [Integration Quality Scale](https://contributors.home-assistant.io/core/quality-scale/)
  and its [rules](https://contributors.home-assistant.io/core/quality-scale/rules/);
  the status of each rule is in `custom_components/goecharger/quality_scale.yaml`
- Home Assistant skill [`ha-integration-knowledge`](https://github.com/home-assistant/core/blob/dev/.claude/skills/ha-integration-knowledge/SKILL.md)
- [Home Assistant developer docs](https://developers.home-assistant.io/)
- go-e API v1: [goecharger/go-eCharger-API-v1](https://github.com/goecharger/go-eCharger-API-v1)
- go-e API v2: [goecharger/go-eCharger-API-v2](https://github.com/goecharger/go-eCharger-API-v2),
  keys per firmware in `API_KEYS_FIRMWARE/`

## Principles

### No breaking changes (preferred)

- Avoid breaking changes whenever possible: entity IDs, unique IDs,
  services, YAML configuration, options and states stay as they are. Add,
  do not rename or remove.
- A breaking change needs a specific reason and must be **explicitly
  approved** by the maintainer before it is implemented.
- An approved breaking change MUST be named in all three places:
  - the PR title, e.g. `feat!: BREAKING CHANGE - remove the YAML import`
  - the PR description, in a `## Breaking change` section: what breaks, why,
    and what users have to do
  - the changelog / release notes

### Lowest supported Home Assistant

- Rule of thumb: the current release minus about one year (in 2026.12 the
  lowest is 2025.11 or 2025.12).
- Test with the lowest supported version and with the latest
  (`requirements_test_min.txt` and `requirements_test.txt`).
- Raise it regularly, in its own `chore:` PR, and remove the code that was
  only needed for older versions. This keeps the code current and clean.

### No drive-by fixes

- Found an unrelated problem while working on something else? Do not fix it
  in the same change.
- Report it (in the PR or as an issue) and decide whether and when to fix
  it. If it is fixed, then in its own commit and, where it makes sense, its
  own PR.
- One PR does one thing; that keeps reviews short and reverts safe.

### Other

- No protocol code here: requests and parsing belong in `aiogoecharger`.
- Settings: how the charger is reached (address, API) in "Reconfigure";
  everything else in the options.
- Values that only the API v2 has: create the entity only with the API v2
  (and if the charger reports the value), remove it otherwise.
- Never commit personal data (serial number, SSID, MAC, IP, RFID cards,
  cloud tokens). Fixtures are anonymized; diagnostics redact these values.
- README and translations are for users: plain language, English and German.
- Code comments, commits, PRs and docs are in English.

## Layout

- `custom_components/goecharger/`
  - `coordinator.py`: polling, writes, API selection
  - `config_flow.py`, `repairs.py`, `diagnostics.py`
  - one file per platform: `sensor.py`, `number.py`, `select.py`, `switch.py`, ...
  - `translations/`, `icons.json`
- `tests/`: unit tests with recorded charger fixtures
- `e2e/`: end-to-end test, a real Home Assistant with simulated chargers

## Testing

- Unit tests: `pytest` with `requirements_test_min.txt` (2025.11) and
  `requirements_test.txt` (latest).
- End-to-end: `e2e/run.sh` (also runs in GitHub Actions).
- **Test in Home Assistant and read its log.** Every change runs in a real
  Home Assistant (`e2e/run.sh`, or on hardware). Errors and warnings in the
  log are fixed or explained in the PR, never ignored.
- Change an existing test only when the change makes it fail on purpose. A
  failing test means something broke until proven otherwise.
- New behaviour gets new tests; where it makes sense also an E2E section.
- Coverage: every module above 95 %, the config flow at 100 %, including
  error paths.
- When a change affects a quality scale rule, update its status in
  `quality_scale.yaml` in the same PR.
- Lint the changed files with `ruff`; add no new findings.

## Contributions

- One branch and one PR per feature or fix; branch `<type>/<kebab-case>`.
- PR title with a conventional prefix (`feat:`, `fix:`, `chore:`, `test:`,
  `docs:`); body with `## Problem`, `## Change`, `## Compatibility`,
  `## Testing`.
- A feature includes its tests, translations (en, de), icons and README.
- Updating `aiogoecharger` is its own `chore:` PR: `manifest.json` and both
  test requirement files together.
- Branches that build on each other (a chain) are rebased after each squash
  merge upstream, without changing their content. Otherwise prefer new
  commits over force-pushes once review has started.
- A branch that only exists for a test on hardware (e.g. a test version in
  `manifest.json`) is never opened as a PR.
