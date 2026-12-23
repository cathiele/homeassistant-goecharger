# AGENTS.md

Instructions for AI coding agents (and humans) working on this repository.
Explicit instructions of the user in the chat take precedence.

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

## Commands

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements_test.txt        # latest Home Assistant
pip install -r requirements_test_min.txt    # or: lowest supported version
pytest                                      # unit tests
ruff check custom_components tests e2e      # lint (no new findings)
pip install -r requirements_mypy.txt        # with the latest Home Assistant
python -m mypy                              # strict type check (mypy.ini)
```

End-to-end test (a real Home Assistant with two simulated chargers); it also
needs the frontend, see `.github/workflows/e2e.yaml`:

```bash
PY="$(which python)" e2e/run.sh
```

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

### Supported Home Assistant versions

- From the version in `hacs.json` (`homeassistant`) to the latest release.
  The code must work on all of them; for a changed API use a way that works
  on old and new versions.
- Rule of thumb for the lowest version: the current release minus about
  six months (in 2026.12 the lowest is 2026.6).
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
- `aiogoecharger` is pinned with `==` to a release on PyPI. A Git commit is
  only used in a branch for a test on hardware.
- Settings: how the charger is reached (address, API) in "Reconfigure";
  everything else in the options.
- Values that only the API v2 has: create the entity only with the API v2
  (and if the charger reports the value), remove it otherwise.
- Docs follow the code in the same change: README, translations (en, de),
  `quality_scale.yaml` and this file.
- README and translations are for users: plain language.
- Code, comments, commits, PRs and docs are in English.

## Code

- Comments are short and explain why, not what.
- Keep `try` blocks small: only the call that can fail.
- No `# pragma: no cover`: remove code that cannot be reached, test the rest.
- Strict types: `python -m mypy` passes (with the latest Home Assistant).
  The code still runs on the lowest supported version: import types that
  older versions lack only under `TYPE_CHECKING`.

## Security and privacy

- Never commit secrets or personal data (serial number, SSID, MAC, IP,
  RFID cards, cloud tokens).
- Test data (fixtures) is recorded from real chargers and anonymized, never
  invented; note when and from which firmware and hardware version it was
  recorded (check the hardware, e.g. `typ` in the API v2). A test may change
  single values of a fixture to reach a case.
- Diagnostics redact personal data; a test checks it.
- Check user input in flows and services; report errors with
  `ServiceValidationError` or `HomeAssistantError`, translated.

## Layout

- `custom_components/goecharger/`
  - `coordinator.py`: polling, writes, API selection
  - `config_flow.py`: setup, discovery, reconfigure, options, YAML import
  - `repairs.py`, `diagnostics.py`, `quality_scale.yaml`
  - one file per platform: `sensor.py`, `number.py`, `select.py`, `switch.py`, ...
  - `translations/`, `icons.json`
- `tests/`: unit tests with recorded charger fixtures
- `e2e/`: end-to-end test, a real Home Assistant with simulated chargers

## Testing

- **Test in Home Assistant and read its log.** Every change runs in a real
  Home Assistant (`e2e/run.sh`, or on hardware). Errors and warnings in the
  log are fixed or explained in the PR, never ignored.
- Every fix and feature gets a test that fails without the change; check
  that it does.
- Tests guard against breaking things. Change an existing test only when the
  change makes it fail on purpose, and say so in the commit. Never delete,
  skip or weaken a test to get green.
- Think of the edge cases: charger unreachable or answering later, API v1
  and v2, missing or `None` values, unknown values of newer firmware,
  entries created by older versions, YAML setup, reload, reconfigure,
  options and removal, update from the last release.
- No branches in tests: split them or use `pytest.mark.parametrize`.
- Where it makes sense, extend the end-to-end test too.
- Coverage: every module above 95 %, the config flow at 100 %, including
  error paths.
- When a change affects a quality scale rule, update its status in
  `quality_scale.yaml` in the same PR.

## Contributions

- AI agents do not open PRs or issues and do not post comments on their
  own: they prepare the branch and the text, a human reviews and sends it.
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
