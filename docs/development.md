# For developers

## Structure

| Path | What |
|---|---|
| `custom_components/gardena_sileno_local/api.py` | Gateway client (WebSocket) and turning on the local API. No Home Assistant imports. |
| `…/decode.py` | Pure functions that decode the mower's values. No Home Assistant imports. |
| `…/__init__.py` | Setup, coordinator, reconnecting, winter mode |
| `…/config_flow.py` | Setup wizard, reconfigure, reauth, options |
| `…/entity.py` | Base entity: availability and mower commands |
| `…/sensor.py`, `switch.py`, … | One file per platform |
| `tests/` | Automated tests, with a simulated gateway |
| `tools/capture.py` | Read-only logger for a real gateway |

## Tests

```bash
python3.14 -m venv .venv
.venv/bin/pip install -r requirements_test.txt
.venv/bin/pytest
```

Home Assistant's test tools need Linux or macOS (on Windows: WSL). GitHub Actions
runs the tests on the oldest supported and a current Home Assistant, plus
`hassfest` and the HACS validation, on every push and once a week.

No test talks to a real gateway. Anything that moves the mower must also be tried
on hardware, with someone watching it, before [verified.md](verified.md) says ✅.

## Plans

Features, hardware tests and known problems are
[GitHub issues](https://github.com/Synt3x/ha-gardena-smart-system-silo_53988/issues).

## Releasing

Every push to `main` is released automatically once *Validate* passes
(`.github/workflows/release.yml`, using `.github/release.py`):

- **Version:** the patch number goes up (0.7.0 → 0.7.1). For a minor or major
  version, set it in `manifest.json` yourself in the push; an untagged version
  there is used as it is.
- **Changelog:** write changes under `## Unreleased` in `CHANGELOG.md`. The
  release renames that section to the version and uses it as the release notes.
  Left empty, the commit titles are used instead.
- The workflow commits `release: <version>` to `main`, tags `v<version>` and
  publishes a normal GitHub release (not a pre-release, which HACS hides), so
  HACS shows the version. A push that fails *Validate* isn't released.
- **Pull before your next push:** the release commit lands on `main` after yours.

Keep [decisions.md](decisions.md) and [verified.md](verified.md) up to date in
the same push as the change they describe.

Texts live in `strings.json`, with the same content in `translations/en.json`
(English is the only language); a test checks they match. Texts the
code puts together itself (start zone labels, schedule weekdays) live there too,
under the entity's `state`, and are loaded at setup.
