---
name: paper-spine-humanize
description: Reduces AI detection rates via tiered stylistic constraints mapped to real AIGC detection dimensions. Produces a teaching humanize_matrix.md. (internal /paperspine step)
---

# PaperSpine Humanize

**Self-contained skill** — can be used standalone on any academic text, or as
part of the PaperSpine suite.  Applies tier-specific writing constraints based
on real AIGC detection dimensions and produces a teaching matrix that documents
every change.

## When To Use

- In PaperSpine: auto-invoked by rewrite/build when `humanize_tier` is not `none`
- Standalone: invoke directly on any academic text that needs AI detection reduction

## Configuration

Read `paper_spine_config.json` for `humanize_tier` (none/light/medium/heavy)
and `output_language` (zh/en).  When used standalone, default to `medium` / `zh`
if no config found.

## Required Output: humanize_matrix.md

This is the **primary deliverable** — produce `paper_rewriting_output/humanize_matrix.md`.
Every humanization change must be recorded, not applied silently:

| Row ID | Manuscript Unit | AI Pattern Found | Detection Dim | Severity | Applied Change | Expected Effect | Teaching Note |
|--------|----------------|------------------|---------------|----------|---------------|-----------------|---------------|

- **Manuscript Unit**: paragraph number or section name
- **AI Pattern Found**: specific AI feature detected
- **Detection Dim**: D1-D5 (see reference document)
- **Severity**: High (>50% contribution to detection) / Medium (20-50%) / Low (<20%)
- **Applied Change**: what specific change was made
- **Expected Effect**: which dimension this reduces
- **Teaching Note**: why detectors flag this pattern

### Matrix Rules

- Write rows **during writing**, one per unit processed — not after the fact
- At least one row per writing unit for D1 (sentence length)
- At least one row per paragraph for D2 (paragraph structure)
- At least one row per connector replaced (D4)
- At least one row per density adjustment (D3, medium+)
- At least one row per term substitution (D5, heavy only)
- Fill all 8 columns for every row — no empty cells

## Instructions

Read `references/humanize-tiers-{output_language}.md` for the complete
tier-specific directives mapped to the 5 detection dimensions:
D1-Sentence Length / D2-Paragraph Structure / D3-Information Density /
D4-Connector Frequency / D5-Term-Context Matching.

For Chinese academic writing, also enforce these structural rules:

- Do not put ordinary words in Chinese quotation marks merely for emphasis.
  Preserve genuine direct quotations, formally defined terms, titles, and
  necessary names. Rewrite the sentence naturally instead of mechanically
  deleting punctuation.
- A normal body paragraph shorter than 80 Chinese characters should normally
  be merged with the preceding/following argument or developed into a complete
  reasoning unit. Exempt headings, captions, tables, formulas, keywords,
  author metadata, references, block quotations, and necessary short
  figure/table lead-ins.
- Introduce a figure or table before it by explaining why the reader needs it.
  After a framework or process figure, do not start a separate paragraph with
  `图X所示`, `图X展示`, `表X表明`, or a node-by-node restatement. Keep only a
  new inference or transition after the figure/table.
- Avoid explanatory Chinese colons in body prose. Do not use a colon to launch
  a list, causal explanation, or reformulation; connect the clauses as complete
  sentences instead. Colons in formulas, tables, metadata, and references are
  exempt.
- Avoid rhetorical or problem-framing questions such as `需要回答`, `能否`,
  `如何`, and sentences ending in a question mark. State the teaching goal,
  design basis, research task, or conclusion directly.
- Treat a sentence with two or more dunhao marks (`、`) as an enumeration
  sentence. Do not place two such sentences next to each other unless the
  classification is indispensable. Across the full manuscript, retain no more
  than two adjacent enumeration pairs.

## Verification

```bash
python scripts/humanize_check.py paper_rewriting_output --markdown --write
```

Produces `paper_rewriting_output/humanize_report.md`. Checks matrix coverage,
sentence-length distribution, connector density, short Chinese body
paragraphs, possible emphasis-only quotation marks, and figure/table
restatements. It also checks explanatory Chinese colons, question-style
wording, and adjacent dunhao-enumeration pairs. Findings include source line
numbers when available.

## Integration

In PaperSpine: called internally by rewrite and build.  Standalone: place this
skill directory under `~/.claude/skills/` and invoke directly.
