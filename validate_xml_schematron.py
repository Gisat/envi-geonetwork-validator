#!/usr/bin/env python3
"""Compatibility wrapper for local script execution."""

from __future__ import annotations

import sys
from pathlib import Path


# Allow running from source checkout without installing the package.
PROJECT_SRC = Path(__file__).resolve().parent / "src"
if str(PROJECT_SRC) not in sys.path:
    sys.path.insert(0, str(PROJECT_SRC))

from geonetwork_validator.validate_xml_schematron import main


if __name__ == "__main__":
    raise SystemExit(main())
