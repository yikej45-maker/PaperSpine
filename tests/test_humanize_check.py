"""Tests for humanize_check.py."""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src" / "scripts"))
from humanize_check import (
    HumanizeCheckResult,
    check_matrix,
    count_connectors,
    decorative_dash_separator,
    adjacent_enumeration_pairs,
    emphasis_quote_paragraphs,
    explanatory_colon_paragraphs,
    figure_table_restatements,
    question_style_paragraphs,
    short_body_paragraphs,
    to_markdown,
)


class HumanizeCheckTests(unittest.TestCase):
    def _make_out_dir(self, **files: str) -> Path:
        tmp = Path(tempfile.mkdtemp())
        (tmp / "paper_spine_config.json").write_text('{"output_language": "zh"}', encoding="utf-8")
        (tmp / "final_paper").mkdir()
        for name, content in files.items():
            (tmp / name).parent.mkdir(parents=True, exist_ok=True)
            (tmp / name).write_text(content, encoding="utf-8")
        return tmp

    def test_missing_matrix(self) -> None:
        out = self._make_out_dir()
        result = check_matrix(out / "humanize_matrix.md", "", "zh")
        self.assertFalse(result.ok)
        self.assertIn("not found", result.findings[0])

    def test_low_coverage(self) -> None:
        out = self._make_out_dir(**{
            "humanize_matrix.md": (
                "| Row ID | Manuscript Unit | AI Pattern Found | Detection Dim | Severity | Applied Change | Expected Effect | Teaching Note |\n"
                "|---|---|---|---|---|---|---|---|\n"
                "| 1 | P1 | uniform length | sentence structure | High | varied | lower | why |\n"
            ),
            "final_paper/main.tex": "par one." + "x " * 80 + "\n\npar two." + "y " * 80 + "\n\npar three." + "z " * 80,
        })
        result = check_matrix(out / "humanize_matrix.md", (out / "final_paper/main.tex").read_text(), "zh")
        self.assertTrue(any("Coverage" in f for f in result.findings))

    def test_missing_dimensions(self) -> None:
        out = self._make_out_dir(**{
            "humanize_matrix.md": (
                "| Row ID | Unit | AI Pattern Found | Detection Dim | Severity | Applied Change | Expected Effect | Teaching Note |\n"
                "|---|---|---|---|---|---|---|---|\n"
                "| 1 | P1 | uniform | sentence structure | High | varied | lower | why |\n"
            ),
        })
        result = check_matrix(out / "humanize_matrix.md", "", "zh")
        self.assertTrue(any("not covered" in f for f in result.findings))

    def test_count_connectors_zh(self) -> None:
        cnt = count_connectors("首先，此外，综上所述，", "zh")
        self.assertGreaterEqual(cnt, 2)

    def test_to_markdown(self) -> None:
        result = HumanizeCheckResult("test.md", True)
        result.matrix_rows = 5
        result.manuscript_paragraphs = 10
        md = to_markdown(result)
        self.assertIn("PASS", md)
        self.assertIn("Short body paragraphs", md)

    def test_short_chinese_body_paragraph_is_flagged(self) -> None:
        text = "这是一个不足八十字、且没有与前后论证合并的普通正文段落。"
        findings = short_body_paragraphs(text, "zh")
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0].line, 1)

    def test_short_format_blocks_are_exempt(self) -> None:
        text = (
            "# 标题\n\n"
            "**关键词：** 教学改革；Python\n\n"
            "**图1 教学流程**\n\n"
            "| 列1 | 列2 |\n|---|---|\n| A | B |\n\n"
            "**参考文献**\n\n[1] 示例文献。"
        )
        self.assertEqual(short_body_paragraphs(text, "zh"), [])

    def test_necessary_short_figure_lead_is_exempt(self) -> None:
        text = "课程资源之间的关系见图1。\n\n![图1](figure.png)\n\n**图1 课程资源关系**"
        self.assertEqual(short_body_paragraphs(text, "zh"), [])

    def test_emphasis_quotes_are_flagged_but_definition_is_exempt(self) -> None:
        text = (
            "课程目标不能只写成“掌握知识”，还应转换为可观察的学习产出。\n\n"
            "本文将“过程证据”定义为任务实施中形成的代码、日志和中间结果。"
        )
        findings = emphasis_quote_paragraphs(text, "zh")
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0].line, 1)

    def test_figure_restatement_after_caption_is_flagged(self) -> None:
        text = (
            "![图1](figure.png)\n\n"
            "**图1 课程实施流程**\n\n"
            "图1展示了问题导入、数据处理、代码实践和评价反馈之间的关系。"
        )
        findings = figure_table_restatements(text, "zh")
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0].line, 5)

    def test_markdown_table_separator_is_not_a_decorative_dash(self) -> None:
        text = "| 列1 | 列2 |\n|---|---|\n| A | B |"
        self.assertIsNone(decorative_dash_separator(text))

    def test_decorative_em_dash_is_detected(self) -> None:
        self.assertIsNotNone(decorative_dash_separator("正文\n\n————\n\n下一段"))

    def test_explanatory_colon_in_body_is_flagged_but_metadata_is_exempt(self) -> None:
        text = (
            "六类产出并非彼此独立：知识理解支撑方法选择，数据处理保证过程复现。\n\n"
            "**关键词：** 教学改革；Python"
        )
        findings = explanatory_colon_paragraphs(text, "zh")
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0].line, 1)

    def test_question_style_wording_is_flagged(self) -> None:
        text = (
            "课程实践需要回答学生能够形成什么能力，以及教师能否获得有效证据。\n\n"
            "本文直接说明课程目标、任务设计和评价依据。"
        )
        findings = question_style_paragraphs(text, "zh")
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0].line, 1)

    def test_adjacent_dunhao_enumerations_are_counted(self) -> None:
        text = (
            "课程资源包括数据、脚本、案例和模板。"
            "学生提交代码、日志、图件和报告。"
            "教师据此判断学习产出。"
        )
        findings = adjacent_enumeration_pairs(text, "zh")
        self.assertEqual(len(findings), 1)
        self.assertIn("课程资源", findings[0][1])

    def test_single_dunhao_sentence_is_not_an_adjacent_pair(self) -> None:
        text = "课程资源包括数据、脚本、案例和模板。学生提交综合报告。"
        self.assertEqual(adjacent_enumeration_pairs(text, "zh"), [])

    def test_json_output(self) -> None:
        import json
        result = HumanizeCheckResult("test.md", False)
        result.findings = ["gap"]
        output = json.dumps({"ok": result.ok, "findings": result.findings})
        data = json.loads(output)
        self.assertFalse(data["ok"])


if __name__ == "__main__":
    unittest.main()
