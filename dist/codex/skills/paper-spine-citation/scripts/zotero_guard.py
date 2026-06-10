#!/usr/bin/env python3
"""Detect and protect Zotero citation fields in Word documents."""

from __future__ import annotations

import argparse
import json
import zipfile
from dataclasses import asdict, dataclass
from pathlib import Path


@dataclass
class ZoteroFieldReport:
    path: str
    valid_docx: bool
    citation_fields: int
    bibliography_fields: int
    has_zotero_fields: bool
    safe_to_rebuild: bool
    findings: list[str]


def inspect_docx(path: Path) -> ZoteroFieldReport:
    findings: list[str] = []
    if not path.exists():
        return ZoteroFieldReport(str(path), False, 0, 0, False, False, ["file does not exist"])
    try:
        with zipfile.ZipFile(path) as archive:
            xml = b"\n".join(
                archive.read(name)
                for name in archive.namelist()
                if name.startswith("word/") and name.endswith(".xml")
            ).decode("utf-8", errors="ignore")
    except zipfile.BadZipFile:
        return ZoteroFieldReport(str(path), False, 0, 0, False, False, ["not a valid docx"])
    citation_fields = xml.count("ZOTERO_ITEM CSL_CITATION")
    bibliography_fields = xml.count("ZOTERO_BIBL")
    has_fields = citation_fields > 0 or bibliography_fields > 0
    if has_fields:
        findings.append(
            "Zotero dynamic fields detected. Preserve this DOCX and use local Word edits; "
            "do not replace it with a newly generated static document."
        )
    else:
        findings.append(
            "No Zotero dynamic fields detected. The document may contain static citation text only."
        )
    return ZoteroFieldReport(
        str(path), True, citation_fields, bibliography_fields,
        has_fields, not has_fields, findings,
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Inspect Zotero fields in a DOCX.")
    parser.add_argument("docx_path", type=Path)
    parser.add_argument("--require-fields", action="store_true")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--markdown", action="store_true")
    return parser.parse_args()


def markdown(report: ZoteroFieldReport) -> str:
    lines = [
        "# Zotero Field Guard", "",
        f"- Path: `{report.path}`",
        f"- Valid DOCX: {'yes' if report.valid_docx else 'no'}",
        f"- Citation fields: {report.citation_fields}",
        f"- Bibliography fields: {report.bibliography_fields}",
        f"- Safe to rebuild: {'yes' if report.safe_to_rebuild else 'no'}",
        "", "## Findings", "",
    ]
    lines.extend(f"- {item}" for item in report.findings)
    return "\n".join(lines) + "\n"


def main() -> int:
    args = parse_args()
    report = inspect_docx(args.docx_path)
    if args.json:
        print(json.dumps(asdict(report), ensure_ascii=False, indent=2))
    else:
        print(markdown(report), end="")
    if not report.valid_docx:
        return 1
    if args.require_fields and not report.has_zotero_fields:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
