#!/usr/bin/env python3
"""Validate PaperSpine humanize_matrix.md and scan for remaining AI patterns.

Self-contained — standard library only, no dependencies on other PaperSpine
modules.  Can be distributed standalone with paper-spine-humanize skill.
"""

from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
from dataclasses import dataclass, field
from pathlib import Path

# --- self-contained table helpers (no _paper_spine_utils import) ---

def _split_table_line(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def _is_sep(cells: list[str]) -> bool:
    return bool(cells) and all(c and set(c) <= {"-", ":", " "} for c in cells)


def _table_rows(text: str) -> tuple[list[str], list[list[str]]]:
    rows: list[list[str]] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not (line.startswith("|") and line.endswith("|")):
            continue
        cells = _split_table_line(line)
        if _is_sep(cells):
            continue
        rows.append(cells)
    return (rows[0], rows[1:]) if rows else ([], [])


def _split_paragraphs(text: str) -> list[str]:
    parts = re.split(r"\n\s*\n+", text)
    return [re.sub(r"\s+", " ", p).strip() for p in parts if len(p.strip()) > MIN_PARAGRAPH_CHARS]


@dataclass
class ManuscriptParagraph:
    line: int
    text: str
    kind: str


def _plain_text(text: str) -> str:
    text = re.sub(r"\[[0-9]+(?:[-—,，、][0-9]+)*\]", "", text)
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", text)
    text = re.sub(r"[#*`>|_~\s]", "", text)
    return text


def _classify_paragraph(lines: list[str], in_references: bool) -> str:
    first = lines[0].strip()
    if in_references or re.match(r"^\[\d+\]", first):
        return "reference"
    if first.startswith("#"):
        return "heading"
    if first.startswith("!["):
        return "image"
    if re.match(r"^\*\*(?:图|表)\s*\d+", first):
        return "caption"
    if all(line.lstrip().startswith("|") for line in lines):
        return "table"
    if first.startswith(">"):
        return "quotation"
    if first.startswith(("作者：", "单位：", "**关键词", "关键词：")):
        return "metadata"
    if first.startswith(("$$", r"\[", r"\begin{equation}", r"\begin{align}")):
        return "formula"
    return "body"


def manuscript_paragraphs(text: str) -> list[ManuscriptParagraph]:
    paragraphs: list[ManuscriptParagraph] = []
    current: list[str] = []
    start_line = 1
    in_references = False

    def flush() -> None:
        nonlocal current
        if not current:
            return
        joined = re.sub(r"\s+", " ", " ".join(current)).strip()
        paragraphs.append(
            ManuscriptParagraph(start_line, joined, _classify_paragraph(current, in_references))
        )
        current = []

    for line_no, raw in enumerate(text.splitlines() + [""], start=1):
        stripped = raw.strip()
        if stripped in {"**参考文献**", "# 参考文献", "## 参考文献", "References"}:
            flush()
            in_references = True
        if stripped:
            if not current:
                start_line = line_no
            current.append(raw)
        else:
            flush()
    return paragraphs


def is_figure_table_lead(paragraph: ManuscriptParagraph, next_paragraph: ManuscriptParagraph | None) -> bool:
    if next_paragraph is None or next_paragraph.kind not in {"image", "caption", "table"}:
        return False
    return bool(re.search(r"(?:见|如|具体.*(?:见|如)|结果.*(?:见|如))\s*(?:图|表)\s*\d+", paragraph.text))


def short_body_paragraphs(text: str, lang: str) -> list[ManuscriptParagraph]:
    if lang != "zh":
        return []
    paragraphs = manuscript_paragraphs(text)
    findings: list[ManuscriptParagraph] = []
    for index, paragraph in enumerate(paragraphs):
        if paragraph.kind != "body":
            continue
        next_paragraph = paragraphs[index + 1] if index + 1 < len(paragraphs) else None
        if is_figure_table_lead(paragraph, next_paragraph):
            continue
        if len(_plain_text(paragraph.text)) < MIN_BODY_PARAGRAPH_CHARS:
            findings.append(paragraph)
    return findings


def emphasis_quote_paragraphs(text: str, lang: str) -> list[ManuscriptParagraph]:
    if lang != "zh":
        return []
    allowed_before = re.compile(
        r"(?:定义为|称为|术语|原文|指出|写道|认为|题为|以下简称|直接引用).{0,12}$"
    )
    allowed_after = re.compile(r"^.{0,8}(?:定义为|称为|这一术语|以下简称)")
    findings: list[ManuscriptParagraph] = []
    for paragraph in manuscript_paragraphs(text):
        if paragraph.kind != "body":
            continue
        suspicious = False
        for match in re.finditer(r"“[^”\n]{1,80}”", paragraph.text):
            before = paragraph.text[:match.start()]
            after = paragraph.text[match.end():]
            if not allowed_before.search(before) and not allowed_after.search(after):
                suspicious = True
                break
        if suspicious:
            findings.append(paragraph)
    return findings


def figure_table_restatements(text: str, lang: str) -> list[ManuscriptParagraph]:
    if lang != "zh":
        return []
    paragraphs = manuscript_paragraphs(text)
    findings: list[ManuscriptParagraph] = []
    pattern = re.compile(r"^(?:图|表)\s*\d+\s*(?:所示|展示|表明|体现|反映|将)")
    for index, paragraph in enumerate(paragraphs):
        if paragraph.kind != "body" or not pattern.search(paragraph.text):
            continue
        previous = paragraphs[index - 1] if index else None
        if previous and previous.kind == "caption":
            findings.append(paragraph)
    return findings


def explanatory_colon_paragraphs(text: str, lang: str) -> list[ManuscriptParagraph]:
    if lang != "zh":
        return []
    findings: list[ManuscriptParagraph] = []
    for paragraph in manuscript_paragraphs(text):
        if paragraph.kind != "body":
            continue
        if "：" in paragraph.text:
            findings.append(paragraph)
    return findings


def question_style_paragraphs(text: str, lang: str) -> list[ManuscriptParagraph]:
    if lang != "zh":
        return []
    question_pattern = re.compile(
        r"[？?]|(?:需要|试图|旨在)(?:回答|讨论).{0,20}(?:如何|为何|什么|是否|能否)|"
        r"回答.{0,40}(?:如何|为何|什么|是否|能否)|"
        r"(?:问题|关键|核心)(?:在于|是).{0,8}(?:如何|为何|什么|是否|能否)|"
        r"(?:如何|为何|能否|是否能够).{0,35}[，。；]"
    )
    return [
        paragraph
        for paragraph in manuscript_paragraphs(text)
        if paragraph.kind == "body" and question_pattern.search(paragraph.text)
    ]


def _sentences_with_lines(text: str) -> list[tuple[int, str]]:
    sentences: list[tuple[int, str]] = []
    for paragraph in manuscript_paragraphs(text):
        if paragraph.kind != "body":
            continue
        offset = 0
        for sentence in re.split(r"(?<=[。！？!?；;])", paragraph.text):
            sentence = sentence.strip()
            if not sentence:
                continue
            line = paragraph.line + paragraph.text[:offset].count("\n")
            sentences.append((line, sentence))
            offset += len(sentence)
    return sentences


def adjacent_enumeration_pairs(text: str, lang: str) -> list[tuple[int, str, str]]:
    if lang != "zh":
        return []
    sentences = _sentences_with_lines(text)
    pairs: list[tuple[int, str, str]] = []
    for (line, first), (_, second) in zip(sentences, sentences[1:]):
        if first.count("、") >= MIN_ENUMERATION_DUNHAO and second.count("、") >= MIN_ENUMERATION_DUNHAO:
            pairs.append((line, first, second))
    return pairs


def decorative_dash_separator(text: str) -> re.Match[str] | None:
    prose_lines: list[str] = []
    for raw in text.splitlines():
        stripped = raw.strip()
        if not stripped:
            continue
        if stripped.startswith("|") and stripped.endswith("|"):
            continue
        if re.fullmatch(r"[-:|\s]+", stripped):
            continue
        prose_lines.append(raw)
    return re.search(r"[—―]{3,}|(?<!-)-{3,}(?!-)", "\n".join(prose_lines))


# --- AI pattern detection ---

AI_CONNECTORS_ZH = [
    "首先", "其次", "再次", "最后", "综上所述", "总而言之", "总的来说",
    "此外", "另外", "不仅如此", "值得注意的是", "需要指出的是", "不容忽视的是",
    "具有重要意义", "具有重要的理论意义", "具有重要的现实意义",
    "为……奠定基础", "在……的过程中",
]
AI_CONNECTORS_EN = [
    "firstly", "secondly", "thirdly", "finally", "in conclusion", "to sum up",
    "furthermore", "moreover", "additionally", "it is worth noting",
    "it should be pointed out", "it cannot be ignored", "plays a crucial role",
    "has significant implications",
]

CNKI_DIMENSIONS = (
    "sentence structure", "paragraph similarity", "information density",
    "connector frequency", "term-context matching",
)

# --- tunable detection thresholds ---
# A paragraph shorter than this many characters is ignored for coverage.
MIN_PARAGRAPH_CHARS = 50
# Chinese body paragraphs below this length should normally be merged or developed.
MIN_BODY_PARAGRAPH_CHARS = 80
# Two or more dunhao marks generally indicate a three-item-or-longer enumeration.
MIN_ENUMERATION_DUNHAO = 2
# At most two adjacent enumeration pairs may remain when technically necessary.
MAX_ADJACENT_ENUMERATION_PAIRS = 2
# Matrix rows must cover at least this fraction of manuscript paragraphs.
MIN_COVERAGE_RATIO = 0.5
# Coverage is only enforced once the manuscript has more than this many paragraphs.
COVERAGE_MIN_PARAGRAPHS = 2
# Sentence-length sampling window (characters).
SENTENCE_MIN_CHARS = 5
SENTENCE_MAX_CHARS = 300
# Below this stddev sentence lengths are too uniform (AI signal).
MIN_SENTENCE_LENGTH_STDDEV = 6
# Connector occurrences per 1k characters above this are an AI signal.
MAX_CONNECTOR_DENSITY = 8


@dataclass
class HumanizeCheckResult:
    path: str
    ok: bool
    matrix_rows: int = 0
    manuscript_paragraphs: int = 0
    coverage_ratio: float = 0.0
    sentence_length_stddev: float = 0.0
    connector_density: float = 0.0
    short_paragraphs: int = 0
    emphasis_quotes: int = 0
    figure_table_restatements: int = 0
    explanatory_colons: int = 0
    question_style_paragraphs: int = 0
    adjacent_enumeration_pairs: int = 0
    findings: list[str] = field(default_factory=list)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Validate PaperSpine humanize_matrix.md")
    parser.add_argument("output_dir", nargs="?", default="paper_rewriting_output")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--markdown", action="store_true")
    parser.add_argument("--write", action="store_true", help="Write humanize_report.md")
    return parser.parse_args()


def sentence_lengths(text: str) -> list[int]:
    sents = re.split(r"[.。!！?？;；\n]+", text)
    return [
        len(s.strip())
        for s in sents
        if SENTENCE_MIN_CHARS < len(s.strip()) < SENTENCE_MAX_CHARS
    ]


def count_connectors(text: str, lang: str) -> int:
    pool = AI_CONNECTORS_ZH if lang == "zh" else AI_CONNECTORS_EN
    return sum(text.count(c) for c in pool)


def check_matrix(matrix_path: Path, manuscript_text: str, lang: str) -> HumanizeCheckResult:
    result = HumanizeCheckResult(str(matrix_path), False)
    if not matrix_path.exists():
        result.findings.append("humanize_matrix.md not found")
        return result

    text = matrix_path.read_text(encoding="utf-8", errors="ignore")
    header, rows = _table_rows(text)
    if not header:
        result.findings.append("humanize_matrix.md has no parseable table")
        return result

    result.matrix_rows = len(rows)
    result.manuscript_paragraphs = len(_split_paragraphs(manuscript_text))
    if result.manuscript_paragraphs > 0:
        result.coverage_ratio = result.matrix_rows / result.manuscript_paragraphs

    if (
        result.coverage_ratio < MIN_COVERAGE_RATIO
        and result.manuscript_paragraphs > COVERAGE_MIN_PARAGRAPHS
    ):
        result.findings.append(
            f"Coverage {result.coverage_ratio:.0%}: {result.matrix_rows} rows for "
            f"{result.manuscript_paragraphs} paragraphs. Minimum {MIN_COVERAGE_RATIO:.0%}."
        )

    header_text = " ".join(c.lower() for c in header)
    for col in ("ai pattern", "detection dim", "severity", "applied change", "teaching"):
        if col not in header_text:
            result.findings.append(f"Missing column: {col}")

    empty_rows = [i for i, row in enumerate(rows, start=1) if any(not c.strip() for c in row)]
    if empty_rows:
        result.findings.append(f"Rows with empty cells: {empty_rows[:8]}")

    severity_counts = {"high": 0, "medium": 0, "low": 0}
    dim_hits: set[str] = set()
    for row in rows:
        joined = " ".join(row).lower()
        for sev in severity_counts:
            if sev in joined:
                severity_counts[sev] += 1
        for dim in CNKI_DIMENSIONS:
            if dim in joined:
                dim_hits.add(dim)
    if result.matrix_rows > 2 and severity_counts["high"] == 0:
        result.findings.append("No high-severity patterns found — matrix may be under-reporting")

    missing_dims = set(CNKI_DIMENSIONS) - dim_hits
    if missing_dims:
        result.findings.append(f"Dimensions not covered: {', '.join(sorted(missing_dims))}")

    lengths = sentence_lengths(manuscript_text)
    if len(lengths) > 2:
        result.sentence_length_stddev = round(statistics.stdev(lengths), 2)
        if result.sentence_length_stddev < MIN_SENTENCE_LENGTH_STDDEV:
            result.findings.append(
                f"Sentence length stddev = {result.sentence_length_stddev} — too uniform. "
                f"AI text typically < {MIN_SENTENCE_LENGTH_STDDEV}; human text > 10."
            )

    char_count = len(manuscript_text)
    conn_count = count_connectors(manuscript_text, lang)
    if char_count > 0:
        result.connector_density = round(conn_count / (char_count / 1000), 2)
        threshold = MAX_CONNECTOR_DENSITY
        if result.connector_density > threshold:
            result.findings.append(
                f"Connector density = {result.connector_density}/1k chars (threshold: {threshold}). "
                "High connector density is a strong AI signal."
            )

    # Check for long dash separators (common AI pattern)
    dash_pattern = decorative_dash_separator(manuscript_text)
    if dash_pattern:
        result.findings.append(
            "Long dash separators detected (e.g. '————'). "
            "These are a strong AI-generation signal — replace with section headings or blank lines."
        )

    short_paragraphs = short_body_paragraphs(manuscript_text, lang)
    result.short_paragraphs = len(short_paragraphs)
    for paragraph in short_paragraphs[:8]:
        result.findings.append(
            f"Short body paragraph at line {paragraph.line}: "
            f"{len(_plain_text(paragraph.text))} chars (< {MIN_BODY_PARAGRAPH_CHARS}). "
            f"Merge or develop it by argument relationship: {paragraph.text[:70]}"
        )

    quote_paragraphs = emphasis_quote_paragraphs(manuscript_text, lang)
    result.emphasis_quotes = len(quote_paragraphs)
    for paragraph in quote_paragraphs[:8]:
        result.findings.append(
            f"Possible emphasis-only Chinese quotes at line {paragraph.line}. "
            f"Rewrite the sentence instead of mechanically deleting punctuation: {paragraph.text[:70]}"
        )

    restatements = figure_table_restatements(manuscript_text, lang)
    result.figure_table_restatements = len(restatements)
    for paragraph in restatements[:8]:
        result.findings.append(
            f"Figure/table restatement after caption at line {paragraph.line}. "
            "Move the reading purpose before the figure/table and keep only a new inference after it."
        )

    colon_paragraphs = explanatory_colon_paragraphs(manuscript_text, lang)
    result.explanatory_colons = len(colon_paragraphs)
    for paragraph in colon_paragraphs[:8]:
        result.findings.append(
            f"Explanatory Chinese colon in body text at line {paragraph.line}. "
            f"Rewrite as naturally connected complete sentences: {paragraph.text[:70]}"
        )

    question_paragraphs = question_style_paragraphs(manuscript_text, lang)
    result.question_style_paragraphs = len(question_paragraphs)
    for paragraph in question_paragraphs[:8]:
        result.findings.append(
            f"Question-style academic wording at line {paragraph.line}. "
            f"State the objective, basis, or conclusion directly: {paragraph.text[:70]}"
        )

    enumeration_pairs = adjacent_enumeration_pairs(manuscript_text, lang)
    result.adjacent_enumeration_pairs = len(enumeration_pairs)
    if len(enumeration_pairs) > MAX_ADJACENT_ENUMERATION_PAIRS:
        for line, first, second in enumeration_pairs[:8]:
            result.findings.append(
                f"Adjacent dunhao enumerations at line {line}: rewrite one sentence into "
                f"priority, causal, or progressive prose. {first[:35]} / {second[:35]}"
            )
        result.findings.append(
            f"Adjacent dunhao-enumeration pairs = {len(enumeration_pairs)} "
            f"(maximum allowed: {MAX_ADJACENT_ENUMERATION_PAIRS})."
        )

    result.ok = not result.findings
    return result


def to_markdown(result: HumanizeCheckResult) -> str:
    lines = [
        "# Humanize Check Report",
        "",
        f"- Matrix path: `{result.path}`",
        f"- Matrix rows: {result.matrix_rows}",
        f"- Manuscript paragraphs: {result.manuscript_paragraphs}",
        f"- Coverage: {result.coverage_ratio:.0%}",
        f"- Sentence length stddev: {result.sentence_length_stddev}",
        f"- Connector density: {result.connector_density}/1k chars",
        f"- Short body paragraphs: {result.short_paragraphs}",
        f"- Possible emphasis-only quotes: {result.emphasis_quotes}",
        f"- Figure/table restatements: {result.figure_table_restatements}",
        f"- Explanatory Chinese colons: {result.explanatory_colons}",
        f"- Question-style paragraphs: {result.question_style_paragraphs}",
        f"- Adjacent dunhao-enumeration pairs: {result.adjacent_enumeration_pairs}",
        f"- Status: {'PASS' if result.ok else 'FAIL'}",
        "",
        "## Findings",
        "",
    ]
    lines.extend(f"- {f}" for f in result.findings) if result.findings else lines.append("- None")
    lines.append("")
    return "\n".join(lines)


def main() -> int:
    args = parse_args()
    out_dir = Path(args.output_dir)
    matrix_path = out_dir / "humanize_matrix.md"

    if not matrix_path.exists():
        print(f"Matrix not found: {matrix_path}", file=sys.stderr)
        return 2

    lang = "zh"
    config_path = out_dir / "paper_spine_config.json"
    if config_path.exists():
        try:
            config = json.loads(config_path.read_text(encoding="utf-8"))
            lang = config.get("output_language", "zh")
        except json.JSONDecodeError:
            pass

    manuscript_text = ""
    final_paper = out_dir / "final_paper"
    if final_paper.is_dir():
        markdown_files = sorted(final_paper.glob("*.md"))
        source_files = markdown_files or sorted(final_paper.glob("*.tex"))
        for f in source_files:
            manuscript_text += f.read_text(encoding="utf-8", errors="ignore") + "\n"

    result = check_matrix(matrix_path, manuscript_text, lang)

    if args.json:
        print(json.dumps({
            "ok": result.ok, "matrix_rows": result.matrix_rows,
            "paragraphs": result.manuscript_paragraphs,
            "coverage": result.coverage_ratio,
            "sentence_stddev": result.sentence_length_stddev,
            "connector_density": result.connector_density,
            "short_paragraphs": result.short_paragraphs,
            "emphasis_quotes": result.emphasis_quotes,
            "figure_table_restatements": result.figure_table_restatements,
            "explanatory_colons": result.explanatory_colons,
            "question_style_paragraphs": result.question_style_paragraphs,
            "adjacent_enumeration_pairs": result.adjacent_enumeration_pairs,
            "findings": result.findings,
        }, ensure_ascii=False, indent=2))
    if args.markdown or not args.json:
        print(to_markdown(result))

    if args.write:
        report_path = out_dir / "humanize_report.md"
        report_path.write_text(to_markdown(result), encoding="utf-8")
        print(f"Wrote {report_path}", file=sys.stderr)

    return 0 if result.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
