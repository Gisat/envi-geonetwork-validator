# GeoNetwork XML Schematron Validator

Validate XML metadata against GeoNetwork Schematron rules and XSD schemas.

The package supports automatic profile detection for:

- ISO 19139
- ISO 19115-3.2018

Resources are bundled in the package under `geonetwork_resources`.

## Minimum Prerequisites

- Python 3.11 or newer
- `pip` (or `uv`)
- Git (optional, for cloning)

Important:

- `saxonche` (SaxonC) is required in most cases.
- The validator tries lxml first in `auto` mode, but GeoNetwork Schematron `.sch` files often need the compiled `.xsl` fallback executed by SaxonC.
- `lxml`-only setups may fail on Schematron parsing/processing for many profiles/rulesets.

**Quick install:** `pip install .`

## Install

### With uv

From this project directory:

```bash
uv sync
```

Or install as a package:

```bash
uv pip install .
```

### Without uv (pip + venv)

Create and activate a virtual environment:

```bash
python -m venv .venv
```

Windows PowerShell:

```bash
.\.venv\Scripts\Activate.ps1
```

Linux/macOS:

```bash
source .venv/bin/activate
```

Install the package:

```bash
pip install .
```

## CLI Usage

Primary command:

```bash
uv run geonetwork-validate --xml .\CLMS_UA_LCUC_valid.xml
```

Without uv:

```bash
geonetwork-validate --xml .\CLMS_UA_LCUC_valid.xml
```

Common options:

- `--profile auto|iso19139|iso19115-3.2018`
- `--engine auto|lxml|saxon`
- `--xsd auto|none|<path>`
- `--show-report`
- `--lang <code>`
- `--schematron <path>`
- `--xsl <path>`
- `--utils-xsl <path>`

Examples:

```bash
uv run geonetwork-validate --xml .\CLMS_UA_LCUC_C2021-2024_V010ha_ES021L2_ALICANTE-ALACANT_03035_V01_R00_20260206.xml
```

```bash
uv run geonetwork-validate --xml .\CLMS_UA_LCUC_C2021-2024_V010ha_ES021L2_ALICANTE-ALACANT_03035_V01_R00_20260206.xml --xsd none
```

```bash
uv run geonetwork-validate --xml .\CLMS_UA_LCUC_C2021-2024_V010ha_ES021L2_ALICANTE-ALACANT_03035_V01_R00_20260206.xml --profile iso19115-3.2018 --engine saxon
```

## Backward-Compatible Script

The legacy script entry still works:

```bash
uv run validate_xml_schematron.py --xml .\CLMS_UA_LCUC_valid.xml
```

Without uv:

```bash
python validate_xml_schematron.py --xml .\CLMS_UA_LCUC_valid.xml
```

## Notes

- In `auto` engine mode, the validator tries lxml first when a `.sch` is available.
- If lxml cannot process the Schematron, it falls back to SaxonC with compiled `.xsl`.
- Exit codes: `0` valid, `1` invalid, `2` error.

## Release

Build source and wheel artifacts:

```bash
uv build
```

Without uv:

```bash
python -m pip install --upgrade build
python -m build
```

Artifacts are created in `dist/`.

Install from a built wheel (example):

```bash
uv pip install .\dist\geonetwork-0.1.0-py3-none-any.whl
```

Without uv:

```bash
pip install .\dist\geonetwork-0.1.0-py3-none-any.whl
```

Install from source distribution (example):

```bash
uv pip install .\dist\geonetwork-0.1.0.tar.gz
```

Without uv:

```bash
pip install .\dist\geonetwork-0.1.0.tar.gz
```

Smoke test after install:

```bash
uv run geonetwork-validate --xml .\CLMS_UA_LCUC_valid.xml
```

Without uv:

```bash
geonetwork-validate --xml .\CLMS_UA_LCUC_valid.xml
```

Version-bump checklist:

1. Update `version` in `pyproject.toml`.
2. Rebuild artifacts: `uv build`.
3. Verify install from wheel in `dist/`.
4. Run smoke test with `geonetwork-validate`.
5. Commit changes and create a git tag matching the release version.
