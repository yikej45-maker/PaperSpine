#!/usr/bin/env python3
"""Build an article-scoped Zotero exchange package from RIS/BibTeX inputs."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import unicodedata
from dataclasses import asdict, dataclass, field
from pathlib import Path


@dataclass
class Reference:
    citation_key: str = ""
    item_type: str = "journalArticle"
    title: str = ""
    authors: list[str] = field(default_factory=list)
    year: str = ""
    journal: str = ""
    volume: str = ""
    issue: str = ""
    pages: str = ""
    doi: str = ""
    url: str = ""
    source_files: list[str] = field(default_factory=list)
    pdf_path: str = ""


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build a Zotero-ready exchange package.")
    parser.add_argument("output_dir", type=Path, help="PaperSpine output directory.")
    parser.add_argument("--collection", required=True, help="Article-level Zotero collection name.")
    parser.add_argument("--import-path", type=Path, action="append", default=[])
    parser.add_argument("--pdf-dir", type=Path, action="append", default=[])
    parser.add_argument("--manuscript", type=Path, help="Optional Markdown/LaTeX manuscript for citation-key mapping.")
    parser.add_argument("--json", action="store_true")
    return parser.parse_args()


def clean(value: str) -> str:
    value = value.strip().strip("{}").strip()
    return re.sub(r"\s+", " ", value)


def normalize_title(value: str) -> str:
    value = unicodedata.normalize("NFKC", value).lower()
    return "".join(ch for ch in value if ch.isalnum())


def normalize_doi(value: str) -> str:
    value = value.strip().lower()
    value = re.sub(r"^https?://(?:dx\.)?doi\.org/", "", value)
    return value.removeprefix("doi:").strip().rstrip(".")


def split_bibtex_entries(text: str) -> list[tuple[str, str, str]]:
    entries: list[tuple[str, str, str]] = []
    pos = 0
    header = re.compile(r"@(\w+)\s*\{\s*([^,\s]+)\s*,", re.I)
    while match := header.search(text, pos):
        depth = 1
        cursor = match.end()
        quoted = False
        escaped = False
        while cursor < len(text) and depth:
            ch = text[cursor]
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                quoted = not quoted
            elif not quoted and ch == "{":
                depth += 1
            elif not quoted and ch == "}":
                depth -= 1
            cursor += 1
        entries.append((match.group(1), match.group(2), text[match.end():cursor - 1]))
        pos = cursor
    return entries


def parse_bibtex_fields(body: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    pattern = re.compile(r"(\w+)\s*=\s*", re.I)
    pos = 0
    while match := pattern.search(body, pos):
        key = match.group(1).lower()
        cursor = match.end()
        if cursor >= len(body):
            break
        if body[cursor] == "{":
            depth = 1
            end = cursor + 1
            while end < len(body) and depth:
                if body[end] == "{":
                    depth += 1
                elif body[end] == "}":
                    depth -= 1
                end += 1
            value = body[cursor + 1:end - 1]
        elif body[cursor] == '"':
            end = cursor + 1
            while end < len(body):
                if body[end] == '"' and body[end - 1] != "\\":
                    break
                end += 1
            value = body[cursor + 1:end]
            end += 1
        else:
            end = body.find(",", cursor)
            if end < 0:
                end = len(body)
            value = body[cursor:end]
        fields[key] = clean(value)
        pos = end
    return fields


def parse_bibtex(path: Path) -> list[Reference]:
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    result: list[Reference] = []
    for entry_type, key, body in split_bibtex_entries(text):
        fields = parse_bibtex_fields(body)
        authors = [clean(v) for v in re.split(r"\s+and\s+", fields.get("author", ""), flags=re.I) if clean(v)]
        result.append(Reference(
            citation_key=key,
            item_type="journalArticle" if entry_type.lower() == "article" else entry_type,
            title=fields.get("title", ""),
            authors=authors,
            year=fields.get("year", ""),
            journal=fields.get("journal", fields.get("journaltitle", "")),
            volume=fields.get("volume", ""),
            issue=fields.get("number", fields.get("issue", "")),
            pages=fields.get("pages", ""),
            doi=normalize_doi(fields.get("doi", "")),
            url=fields.get("url", ""),
            source_files=[str(path)],
        ))
    return result


RIS_MAP = {
    "TI": "title", "T1": "title", "JO": "journal", "JF": "journal",
    "JA": "journal", "VL": "volume", "IS": "issue", "SP": "start_page",
    "EP": "end_page", "DO": "doi", "UR": "url", "PY": "year", "Y1": "year",
}


def parse_ris(path: Path) -> list[Reference]:
    records: list[dict[str, object]] = []
    current: dict[str, object] = {"authors": []}
    for raw in path.read_text(encoding="utf-8-sig", errors="replace").splitlines():
        match = re.match(r"^([A-Z0-9]{2})\s{2}-\s?(.*)$", raw)
        if not match:
            continue
        tag, value = match.groups()
        if tag == "TY":
            current = {"authors": [], "item_type": value}
        elif tag in {"AU", "A1"}:
            current.setdefault("authors", []).append(clean(value))
        elif tag == "ER":
            records.append(current)
            current = {"authors": []}
        elif tag in RIS_MAP:
            current[RIS_MAP[tag]] = clean(value)
    result: list[Reference] = []
    for record in records:
        start = str(record.get("start_page", ""))
        end = str(record.get("end_page", ""))
        result.append(Reference(
            item_type=str(record.get("item_type", "JOUR")),
            title=str(record.get("title", "")),
            authors=list(record.get("authors", [])),
            year=str(record.get("year", ""))[:4],
            journal=str(record.get("journal", "")),
            volume=str(record.get("volume", "")),
            issue=str(record.get("issue", "")),
            pages=f"{start}-{end}".strip("-"),
            doi=normalize_doi(str(record.get("doi", ""))),
            url=str(record.get("url", "")),
            source_files=[str(path)],
        ))
    return result


def parse_reference_file(path: Path) -> list[Reference]:
    suffix = path.suffix.lower()
    if suffix == ".bib":
        return parse_bibtex(path)
    if suffix == ".ris":
        return parse_ris(path)
    raise ValueError(f"Unsupported reference format: {path}")


def identity(reference: Reference) -> str:
    if reference.doi:
        return f"doi:{reference.doi}"
    if reference.citation_key:
        return f"key:{reference.citation_key.lower()}"
    normalized = normalize_title(reference.title)
    if normalized:
        return f"title:{normalized}:{reference.year}"
    return "hash:" + hashlib.sha1(json.dumps(asdict(reference), ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def merge_reference(existing: Reference, incoming: Reference) -> Reference:
    for name in ("citation_key", "item_type", "title", "year", "journal", "volume", "issue", "pages", "doi", "url", "pdf_path"):
        if not getattr(existing, name) and getattr(incoming, name):
            setattr(existing, name, getattr(incoming, name))
    for author in incoming.authors:
        if author not in existing.authors:
            existing.authors.append(author)
    for source in incoming.source_files:
        if source not in existing.source_files:
            existing.source_files.append(source)
    return existing


def merge_references(references: list[Reference]) -> tuple[list[Reference], int]:
    merged: dict[str, Reference] = {}
    duplicates = 0
    for reference in references:
        key = identity(reference)
        if key in merged:
            merge_reference(merged[key], reference)
            duplicates += 1
        else:
            merged[key] = reference
    return list(merged.values()), duplicates


def pdf_candidates(pdf_dirs: list[Path]) -> list[Path]:
    files: list[Path] = []
    for directory in pdf_dirs:
        if directory.exists():
            files.extend(directory.rglob("*.pdf"))
    return files


def attach_pdfs(references: list[Reference], pdf_dirs: list[Path]) -> None:
    candidates = pdf_candidates(pdf_dirs)
    normalized_files = [(path, normalize_title(path.stem)) for path in candidates]
    for reference in references:
        title = normalize_title(reference.title)
        if not title:
            continue
        scored = [(len(set(title) & set(stem)) / max(1, len(set(title))), path) for path, stem in normalized_files]
        if scored:
            score, path = max(scored, key=lambda item: item[0])
            if score >= 0.55:
                reference.pdf_path = str(path.resolve())


def generated_key(reference: Reference, index: int) -> str:
    if reference.citation_key:
        return reference.citation_key
    surname = "ref"
    if reference.authors:
        surname = re.sub(r"\W+", "", reference.authors[0].split(",")[0].split()[-1], flags=re.UNICODE) or "ref"
    year = reference.year or "nd"
    return f"{surname}{year}_{index:03d}"


def escape_bib(value: str) -> str:
    return value.replace("\\", "\\\\").replace("{", "\\{").replace("}", "\\}")


def write_bib(path: Path, references: list[Reference]) -> None:
    blocks = []
    for index, ref in enumerate(references, 1):
        ref.citation_key = generated_key(ref, index)
        fields = [
            ("title", ref.title),
            ("author", " and ".join(ref.authors)),
            ("journal", ref.journal),
            ("year", ref.year),
            ("volume", ref.volume),
            ("number", ref.issue),
            ("pages", ref.pages),
            ("doi", ref.doi),
            ("url", ref.url),
        ]
        rendered = ",\n".join(f"  {name} = {{{escape_bib(value)}}}" for name, value in fields if value)
        blocks.append(f"@article{{{ref.citation_key},\n{rendered}\n}}")
    path.write_text("\n\n".join(blocks) + "\n", encoding="utf-8")


def write_ris(path: Path, references: list[Reference]) -> None:
    lines: list[str] = []
    for ref in references:
        lines.append("TY  - JOUR")
        lines.append(f"TI  - {ref.title}")
        lines.extend(f"AU  - {author}" for author in ref.authors)
        for tag, value in (
            ("JO", ref.journal), ("PY", ref.year), ("VL", ref.volume),
            ("IS", ref.issue), ("DO", ref.doi), ("UR", ref.url),
        ):
            if value:
                lines.append(f"{tag}  - {value}")
        if ref.pages:
            start, _, end = ref.pages.partition("-")
            lines.append(f"SP  - {start}")
            if end:
                lines.append(f"EP  - {end}")
        lines.extend(("ER  -", ""))
    path.write_text("\n".join(lines), encoding="utf-8")


def manuscript_keys(path: Path | None) -> list[str]:
    if not path or not path.exists():
        return []
    text = path.read_text(encoding="utf-8", errors="ignore")
    keys: list[str] = []
    for match in re.finditer(r"\\cite\w*\{([^}]+)\}|\[@([^\]]+)\]", text):
        raw = match.group(1) or match.group(2)
        for key in re.findall(r"@?([\w:.\-]+)", raw):
            if key not in keys:
                keys.append(key)
    return keys


def build_package(
    output_dir: Path,
    collection: str,
    import_paths: list[Path],
    pdf_dirs: list[Path],
    manuscript: Path | None = None,
) -> dict[str, object]:
    package = output_dir / "zotero"
    package.mkdir(parents=True, exist_ok=True)
    previous_path = package / "references.json"
    previous: list[Reference] = []
    if previous_path.exists():
        previous = [Reference(**item) for item in json.loads(previous_path.read_text(encoding="utf-8"))]

    collected = list(previous)
    for path in import_paths:
        collected.extend(parse_reference_file(path))
    references, duplicate_count = merge_references(collected)
    attach_pdfs(references, pdf_dirs)
    references.sort(key=lambda ref: (ref.year, ref.title))
    for index, reference in enumerate(references, 1):
        reference.citation_key = generated_key(reference, index)

    previous_ids = {identity(item) for item in previous}
    current_ids = {identity(item) for item in references}
    added = [ref for ref in references if identity(ref) not in previous_ids]
    removed = [ref for ref in previous if identity(ref) not in current_ids]

    previous_path.write_text(
        json.dumps([asdict(ref) for ref in references], ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    write_bib(package / "references.bib", references)
    write_ris(package / "references.ris", references)

    used_keys = manuscript_keys(manuscript)
    citation_map = {
        "collection": collection,
        "style": "china-national-standard-gb-t-7714-2015-numeric",
        "manuscript": str(manuscript) if manuscript else "",
        "used_keys": used_keys,
        "references": {ref.citation_key: asdict(ref) for ref in references},
    }
    (package / "citation_map.json").write_text(
        json.dumps(citation_map, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    with (package / "pdf_attachment_map.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(("citation_key", "title", "doi", "pdf_path", "status"))
        for ref in references:
            writer.writerow((ref.citation_key, ref.title, ref.doi, ref.pdf_path, "matched" if ref.pdf_path else "missing"))

    with (package / "missing_metadata.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(("citation_key", "title", "missing_fields"))
        for ref in references:
            missing = [name for name in ("title", "authors", "year", "journal") if not getattr(ref, name)]
            if missing:
                writer.writerow((ref.citation_key, ref.title, ";".join(missing)))

    report = [
        "# Zotero Update Report", "",
        f"- Collection: `{collection}`",
        f"- Total references: {len(references)}",
        f"- Added this run: {len(added)}",
        f"- Removed this run: {len(removed)}",
        f"- Duplicate records merged: {duplicate_count}",
        f"- PDF attachments matched: {sum(bool(ref.pdf_path) for ref in references)}",
        "",
        "## Added", "",
    ]
    report.extend(f"- {ref.citation_key}: {ref.title}" for ref in added)
    if not added:
        report.append("- None")
    report.extend(("", "## Import Order", "",
                   "1. In Zotero, create or select the article-level collection shown above.",
                   "2. Import `references.ris` into that collection.",
                   "3. Use `pdf_attachment_map.csv` to attach any unmatched PDFs.",
                   "4. In Word, choose China National Standard GB/T 7714-2015 (numeric).",
                   "5. Insert citations with Zotero Add/Edit Citation, then Refresh.",
                   ""))
    (package / "zotero_update_report.md").write_text("\n".join(report), encoding="utf-8")
    (package / "zotero_import_guide.md").write_text(
        "# Zotero Import Guide\n\n"
        f"Target collection: `{collection}`\n\n"
        "Import `references.ris`; Zotero stores structured metadata, while PDFs remain optional attachments. "
        "Do not edit `paper_zotero.docx` by rebuilding it after Zotero fields are inserted. "
        "Use `zotero_guard.py` before and after document edits.\n",
        encoding="utf-8",
    )
    return {
        "collection": collection,
        "total": len(references),
        "added": len(added),
        "removed": len(removed),
        "duplicates_merged": duplicate_count,
        "pdf_matched": sum(bool(ref.pdf_path) for ref in references),
        "package_dir": str(package),
    }


def main() -> int:
    args = parse_args()
    result = build_package(
        args.output_dir,
        args.collection,
        args.import_path,
        args.pdf_dir,
        args.manuscript,
    )
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(f"Zotero package: {result['package_dir']}")
        print(f"References: {result['total']} | Added: {result['added']} | PDFs: {result['pdf_matched']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
