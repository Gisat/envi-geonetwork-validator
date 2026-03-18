#!/usr/bin/env python3
r"""
Validate an XML document against a Schematron (.sch) rules file.

Example:
    python validate_xml_schematron.py --xml C:\path\to\file.xml

By default, this script auto-detects metadata profile from the XML root namespace:
- ISO 19139: uses the ISO 19139 Schematron .sch and XSD paths below.
- ISO 19115-3.2018: uses the ISO 19115-3.2018 Schematron .sch (and .xsl fallback)
    and XSD paths below.
"""

from __future__ import annotations

import argparse
import importlib
import re
import sys
import tempfile
from pathlib import Path
from typing import Optional, Set, Tuple, Union

try:
    from lxml import etree
    from lxml import isoschematron
except ImportError:
    print("ERROR: Missing dependency 'lxml'. Install it with: pip install lxml")
    sys.exit(2)


SCRIPT_DIR = Path(__file__).resolve().parent
RESOURCE_ROOT = SCRIPT_DIR / "geonetwork_resources"

DEFAULT_ISO19139_SCHEMATRON_PATH = (
    str(
        RESOURCE_ROOT
        / "WEB-INF"
        / "data"
        / "config"
        / "schema_plugins"
        / "iso19139"
        / "schematron"
        / "schematron-rules-iso.sch"
    )
)
DEFAULT_UTILS_XSL_PATH = (
    str(RESOURCE_ROOT / "xsl" / "utils-fn.xsl")
)
DEFAULT_ISO19139_XSD_PATH = (
    str(
        RESOURCE_ROOT
        / "WEB-INF"
        / "data"
        / "config"
        / "schema_plugins"
        / "iso19139"
        / "schema.xsd"
    )
)
DEFAULT_ISO19115_3_SCHEMATRON_PATH = (
    str(
        RESOURCE_ROOT
        / "WEB-INF"
        / "data"
        / "config"
        / "schema_plugins"
        / "iso19115-3.2018"
        / "schematron"
        / "schematron-rules-iso.sch"
    )
)
DEFAULT_ISO19115_3_XSL_PATH = (
    str(
        RESOURCE_ROOT
        / "WEB-INF"
        / "data"
        / "config"
        / "schema_plugins"
        / "iso19115-3.2018"
        / "schematron"
        / "schematron-rules-iso.xsl"
    )
)
DEFAULT_ISO19115_3_XSD_PATH = (
    str(
        RESOURCE_ROOT
        / "WEB-INF"
        / "data"
        / "config"
        / "schema_plugins"
        / "iso19115-3.2018"
        / "schema.xsd"
    )
)
SVRL_NS = {"svrl": "http://purl.oclc.org/dsdl/svrl"}
_LOCAL_NAME_RE = re.compile(r"\*\[local-name\(\)='([^']+)'\]")


def _simplify_location(location: str) -> str:
    """Replace *[local-name()='X'] with X for readability."""
    return _LOCAL_NAME_RE.sub(r"\1", location)


def _rule_label(node: etree._Element) -> str:
    """Return 'id' or 'context' from the nearest preceding fired-rule element."""
    fired = node.xpath("preceding-sibling::svrl:fired-rule[1]", namespaces=SVRL_NS)
    if not fired:
        return ""
    rule_id = fired[0].get("id", "").strip()
    context = _simplify_location(fired[0].get("context", "").strip())
    return rule_id if rule_id else context


def _normalize_lang(lang: str) -> str:
    """Normalize language codes for matching xml:lang values in diagnostics."""
    value = (lang or "").strip().lower()
    mapping = {
        "eng": "en",
        "fre": "fr",
        "fra": "fr",
    }
    if value in mapping:
        return mapping[value]
    if len(value) >= 2:
        return value[:2]
    return value


def _svrl_text(node: etree._Element, lang: str = "eng") -> str:
    """Collect message text from SVRL, preferring svrl:text then diagnostics."""
    parts = node.xpath("./svrl:text//text()", namespaces=SVRL_NS)
    message = " ".join(part.strip() for part in parts if part.strip())
    if message:
        return message

    diagnostics = node.xpath("./svrl:diagnostic-reference", namespaces=SVRL_NS)
    if diagnostics:
        preferred_lang = _normalize_lang(lang)
        selected = None
        if preferred_lang:
            for diag in diagnostics:
                diag_lang = _normalize_lang(
                    diag.get("{http://www.w3.org/XML/1998/namespace}lang", "")
                )
                if diag_lang == preferred_lang:
                    selected = diag
                    break

        if selected is None:
            selected = diagnostics[0]

        diag_parts = selected.xpath(".//text()")
        diag_message = " ".join(part.strip() for part in diag_parts if part.strip())
        if diag_message:
            return diag_message

    test_expr = node.get("test", "").strip()
    if test_expr:
        return f"(no message; test={test_expr})"

    return "(no message)"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Validate XML against a Schematron (.sch) file."
    )
    parser.add_argument(
        "--xml",
        required=True,
        help="Path to the XML file to validate.",
    )
    parser.add_argument(
        "--schematron",
        default=None,
        help=(
            "Path to the Schematron .sch file. "
            "If omitted, an ISO profile-specific default is used."
        ),
    )
    parser.add_argument(
        "--profile",
        choices=("auto", "iso19139", "iso19115-3.2018"),
        default="auto",
        help=(
            "Metadata profile to use (default: auto detection from XML namespaces)."
        ),
    )
    parser.add_argument(
        "--show-report",
        action="store_true",
        help="Print Schematron validation report details when validation fails.",
    )
    parser.add_argument(
        "--engine",
        choices=("auto", "lxml", "saxon"),
        default="auto",
        help="Validation engine to use (default: auto).",
    )
    parser.add_argument(
        "--xsl",
        help=(
            "Optional path to compiled Schematron XSL (used by --engine saxon). "
            "If omitted, profile defaults are applied."
        ),
    )
    parser.add_argument(
        "--lang",
        default="eng",
        help="Language code for GeoNetwork XSL validation (default: eng).",
    )
    parser.add_argument(
        "--rule",
        help="Rule name for GeoNetwork XSL validation (default: schematron file stem).",
    )
    parser.add_argument(
        "--xsd",
        default="auto",
        help=(
            "Path to the XSD schema file for pre-validation "
            "(default: auto by detected ISO profile). Pass 'none' to skip XSD validation."
        ),
    )
    parser.add_argument(
        "--utils-xsl",
        default=DEFAULT_UTILS_XSL_PATH,
        help=(
            "Path to GeoNetwork utils-fn.xsl used by some compiled Schematron XSL files "
            f"(default: {DEFAULT_UTILS_XSL_PATH})."
        ),
    )
    return parser.parse_args()


def _ensure_file(path: Path, label: str) -> None:
    if not path.exists():
        print(f"ERROR: {label} not found: {path}")
        sys.exit(2)
    if not path.is_file():
        print(f"ERROR: {label} is not a file: {path}")
        sys.exit(2)


def validate_with_xsd(xml_path: Path, xsd_path: Path) -> bool:
    xsd_doc = etree.parse(str(xsd_path))
    schema = etree.XMLSchema(xsd_doc)
    xml_doc = etree.parse(str(xml_path))
    is_valid = schema.validate(xml_doc)

    if is_valid:
        print(f"[XSD] VALID: '{xml_path}' is valid against '{xsd_path}'.")
        return True

    print(f"[XSD] INVALID: '{xml_path}' failed XSD validation against '{xsd_path}'.")
    for error in schema.error_log:
        print(f"  line {error.line}: {error.message}")
    return False


def _build_lxml_schematron(sch_doc: etree._ElementTree):
    try:
        # Prefer ISO Schematron support.
        return isoschematron.Schematron(sch_doc, store_report=True)
    except TypeError:
        return isoschematron.Schematron(sch_doc)
    except Exception:
        # Fallback to legacy Schematron support from libxml2.
        return etree.Schematron(sch_doc)


def validate_with_lxml(xml_path: Path, sch_path: Path, show_report: bool = False) -> bool:
    sch_doc = etree.parse(str(sch_path))
    schematron = _build_lxml_schematron(sch_doc)

    xml_doc = etree.parse(str(xml_path))
    try:
        is_valid = schematron.validate(xml_doc)
    except Exception as exc:
        raise RuntimeError(
            "lxml Schematron backend failed while evaluating rules"
        ) from exc

    if is_valid:
        print(f"VALID: '{xml_path}' satisfies Schematron rules in '{sch_path}' (lxml).")
        return True

    print(f"INVALID: '{xml_path}' violates Schematron rules in '{sch_path}' (lxml).")

    if schematron.error_log:
        print("\nSchematron error log:")
        for entry in schematron.error_log:
            print(
                f"- line {entry.line}, column {entry.column}, "
                f"level={entry.level_name}, message={entry.message}"
            )

    validation_report = getattr(schematron, "validation_report", None)
    if show_report and validation_report is not None:
        print("\nSchematron validation report:")
        report_text = etree.tostring(
            validation_report,
            pretty_print=True,
            encoding="unicode",
        )
        print(report_text)
    elif show_report:
        print("\nNote: Validation report is unavailable with this lxml version.")

    return False


def _default_xsl_path(sch_path: Path) -> Path:
    return sch_path.with_suffix(".xsl")


def _root_namespace(xml_path: Path) -> str:
    """Extract root element namespace URI from XML."""
    for _, root in etree.iterparse(str(xml_path), events=("start",)):
        tag = root.tag
        if isinstance(tag, str) and tag.startswith("{") and "}" in tag:
            return tag[1 : tag.index("}")]
        return ""
    return ""


def _declared_namespaces(xml_path: Path) -> Set[str]:
    """Collect namespace URIs declared in the XML document."""
    namespaces: Set[str] = set()
    for _, ns_uri in etree.iterparse(str(xml_path), events=("start-ns",)):
        if ns_uri:
            namespaces.add(ns_uri)
    return namespaces


def _detect_profile(xml_path: Path) -> str:
    """Detect metadata profile from namespaces, preferring ISO 19115-3 when present."""
    namespace = _root_namespace(xml_path)
    if "iso/19115/-3" in namespace:
        return "iso19115-3.2018"

    for ns in _declared_namespaces(xml_path):
        if "iso/19115/-3" in ns:
            return "iso19115-3.2018"

    return "iso19139"


def _resolve_inputs(
    args: argparse.Namespace, xml_path: Path
) -> Tuple[str, Optional[Path], Optional[Path], Optional[Path]]:
    """Resolve profile and effective schematron/xsl/xsd paths."""
    profile = _detect_profile(xml_path) if args.profile == "auto" else args.profile

    sch_path = Path(args.schematron) if args.schematron else None
    xsl_path = Path(args.xsl) if args.xsl else None

    if args.xsd.lower() == "none":
        xsd_path: Optional[Path] = None
    elif args.xsd.lower() == "auto":
        xsd_path = (
            Path(DEFAULT_ISO19115_3_XSD_PATH)
            if profile == "iso19115-3.2018"
            else Path(DEFAULT_ISO19139_XSD_PATH)
        )
    else:
        xsd_path = Path(args.xsd)

    if sch_path is None and xsl_path is None:
        if profile == "iso19115-3.2018":
            sch_path = Path(DEFAULT_ISO19115_3_SCHEMATRON_PATH)
        else:
            sch_path = Path(DEFAULT_ISO19139_SCHEMATRON_PATH)

    if xsl_path is None and sch_path is not None:
        xsl_path = _default_xsl_path(sch_path)

    return profile, sch_path, xsl_path, xsd_path


def _prepare_saxon_xsl(xsl_path: Path, utils_xsl_path: Path) -> Tuple[Path, Optional[Path]]:
    """Return XSL path to compile, optionally rewriting include href for utils-fn.xsl."""
    xsl_text = xsl_path.read_text(encoding="utf-8")

    include_target = "../../../xsl/utils-fn.xsl"
    if include_target not in xsl_text:
        return xsl_path, None

    if not utils_xsl_path.exists():
        raise RuntimeError(
            f"utils-fn.xsl not found at '{utils_xsl_path}'. Pass a valid path with --utils-xsl."
        )

    patched_text = xsl_text.replace(include_target, str(utils_xsl_path).replace("\\", "/"))
    with tempfile.NamedTemporaryFile(
        mode="w",
        suffix=".xsl",
        delete=False,
        encoding="utf-8",
        dir=str(xsl_path.parent),
    ) as tmp:
        tmp.write(patched_text)
        temp_path = Path(tmp.name)

    return temp_path, temp_path


def validate_with_saxon(
    xml_path: Path,
    xsl_path: Path,
    utils_xsl_path: Path,
    show_report: bool = False,
    lang: str = "eng",
    rule: Optional[str] = None,
) -> bool:
    try:
        saxonche = importlib.import_module("saxonche")
    except ImportError as exc:
        raise RuntimeError(
            "SaxonC is required for this validator. Install it with: pip install saxonche"
        ) from exc

    effective_rule = rule or xsl_path.stem

    compile_xsl_path, temp_xsl_path = _prepare_saxon_xsl(xsl_path, utils_xsl_path)
    try:
        with saxonche.PySaxonProcessor(license=False) as proc:
            xslt30 = proc.new_xslt30_processor()
            executable = xslt30.compile_stylesheet(stylesheet_file=str(compile_xsl_path))
            executable.set_parameter("lang", proc.make_string_value(lang))
            executable.set_parameter("rule", proc.make_string_value(effective_rule))
            executable.set_parameter("thesaurusDir", proc.make_string_value(""))
            report_xml = executable.transform_to_string(source_file=str(xml_path))
    finally:
        if temp_xsl_path is not None:
            try:
                temp_xsl_path.unlink(missing_ok=True)
            except OSError:
                pass

    if report_xml is None:
        raise RuntimeError("SaxonC returned an empty validation report")

    report_doc = etree.fromstring(report_xml.encode("utf-8"))
    failed_nodes = report_doc.xpath("//svrl:failed-assert", namespaces=SVRL_NS)
    satisfied_nodes = report_doc.xpath("//svrl:successful-report", namespaces=SVRL_NS)

    # Print satisfied rules.
    if satisfied_nodes:
        print(f"\nSatisfied rules ({len(satisfied_nodes)}):")
        for node in satisfied_nodes:
            location = _simplify_location(node.get("location", "(unknown location)"))
            rule = _rule_label(node)
            text = _svrl_text(node, lang=lang)
            rule_str = f" [{rule}]" if rule else ""
            print(f"  [OK]{rule_str} {location}: {text}")

    if not failed_nodes:
        print(f"\nVALID: '{xml_path}' satisfies rules in '{xsl_path}' (saxon).")
        return True

    print(f"\nINVALID: '{xml_path}' violates rules in '{xsl_path}' (saxon).")
    print(f"Failed assertions: {len(failed_nodes)}")
    for node in failed_nodes[:20]:
        location = _simplify_location(node.get("location", "(unknown location)"))
        rule = _rule_label(node)
        text = _svrl_text(node, lang=lang)
        rule_str = f" [{rule}]" if rule else ""
        print(f"  [FAIL]{rule_str} {location}: {text}")

    if len(failed_nodes) > 20:
        print(f"... and {len(failed_nodes) - 20} more failed assertions")

    if show_report:
        print("\nSchematron validation report:")
        print(report_xml)

    return False


def main() -> int:
    args = parse_args()

    xml_path = Path(args.xml)
    utils_xsl_path = Path(args.utils_xsl)

    _ensure_file(xml_path, "XML file")

    profile, sch_path, xsl_path, xsd_path = _resolve_inputs(args, xml_path)

    print(f"Detected profile: {profile}")

    if sch_path is not None:
        _ensure_file(sch_path, "Schematron file")
    if xsl_path is not None and args.engine == "saxon":
        _ensure_file(xsl_path, "Schematron XSL file")
    if xsd_path is not None:
        _ensure_file(xsd_path, "XSD file")

    try:
        # XSD validation.
        if xsd_path is not None:
            xsd_ok = validate_with_xsd(xml_path, xsd_path)
            if not xsd_ok:
                return 1
        print()
        if args.engine == "lxml":
            if sch_path is None:
                raise RuntimeError(
                    "lxml engine requires a Schematron .sch file. "
                    "Use --schematron or switch to --engine saxon."
                )
            ok = validate_with_lxml(xml_path, sch_path, show_report=args.show_report)
        elif args.engine == "saxon":
            if xsl_path is None:
                raise RuntimeError(
                    "No Schematron XSL path is available for saxon engine. "
                    "Pass --xsl explicitly."
                )
            _ensure_file(xsl_path, "Schematron XSL file")
            ok = validate_with_saxon(
                xml_path,
                xsl_path,
                utils_xsl_path,
                show_report=args.show_report,
                lang=args.lang,
                rule=args.rule,
            )
        else:
            if sch_path is not None:
                try:
                    ok = validate_with_lxml(xml_path, sch_path, show_report=args.show_report)
                except (
                    RuntimeError,
                    etree.SchematronParseError,
                    etree.XSLTParseError,
                    etree.XMLSyntaxError,
                ) as lxml_error:
                    if xsl_path is None or not xsl_path.exists():
                        raise RuntimeError(
                            f"{lxml_error}. Also no fallback XSL found at '{xsl_path}'."
                        ) from lxml_error

                    print(
                        "INFO: lxml Schematron processing failed; trying GeoNetwork XSL fallback with SaxonC."
                    )
                    ok = validate_with_saxon(
                        xml_path,
                        xsl_path,
                        utils_xsl_path,
                        show_report=args.show_report,
                        lang=args.lang,
                        rule=args.rule,
                    )
            else:
                if xsl_path is None:
                    raise RuntimeError(
                        "No Schematron source was resolved. "
                        "Provide --schematron or --xsl."
                    )
                print("INFO: No .sch file resolved; using SaxonC with compiled Schematron XSL.")
                _ensure_file(xsl_path, "Schematron XSL file")
                ok = validate_with_saxon(
                    xml_path,
                    xsl_path,
                    utils_xsl_path,
                    show_report=args.show_report,
                    lang=args.lang,
                    rule=args.rule,
                )

        return 0 if ok else 1
    except etree.XMLSyntaxError as exc:
        print(f"ERROR: XML syntax issue: {exc}")
        return 2
    except etree.SchematronParseError as exc:
        print(f"ERROR: Could not parse Schematron file: {exc}")
        return 2
    except etree.XSLTParseError as exc:
        print(f"ERROR: XSLT parse issue while compiling Schematron: {exc}")
        return 2
    except OSError as exc:
        print(f"ERROR: File access problem: {exc}")
        return 2
    except RuntimeError as exc:
        print(f"ERROR: {exc}")
        return 2
    except Exception as exc:
        print(f"ERROR: Unexpected failure: {exc}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
