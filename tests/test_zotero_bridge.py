from __future__ import annotations

import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from src.scripts.zotero_bridge import build_package
from src.scripts.zotero_guard import inspect_docx


class ZoteroBridgeTests(unittest.TestCase):
    def test_build_package_merges_duplicates_and_maps_pdf(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bib = root / "refs.bib"
            ris = root / "refs.ris"
            pdf_dir = root / "pdf"
            pdf_dir.mkdir()
            bib.write_text(
                "@article{smith2024,\n"
                " title={Traffic GIS Teaching Reform},\n"
                " author={Smith, Alex}, year={2024}, journal={Journal A},\n"
                " doi={10.1000/example}\n}\n",
                encoding="utf-8",
            )
            ris.write_text(
                "TY  - JOUR\nTI  - Traffic GIS Teaching Reform\n"
                "AU  - Smith, Alex\nPY  - 2024\nJO  - Journal A\n"
                "DO  - https://doi.org/10.1000/example\nER  -\n",
                encoding="utf-8",
            )
            (pdf_dir / "Traffic GIS Teaching Reform.pdf").write_bytes(b"%PDF")
            result = build_package(root / "out", "Article Collection", [bib, ris], [pdf_dir])
            self.assertEqual(result["total"], 1)
            self.assertEqual(result["duplicates_merged"], 1)
            self.assertEqual(result["pdf_matched"], 1)
            package = root / "out" / "zotero"
            for name in (
                "references.ris", "references.bib", "references.json",
                "citation_map.json", "pdf_attachment_map.csv",
                "missing_metadata.csv", "zotero_import_guide.md",
                "zotero_update_report.md",
            ):
                self.assertTrue((package / name).exists(), name)

    def test_incremental_run_reports_only_new_items(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            first = root / "first.bib"
            second = root / "second.bib"
            first.write_text("@article{a2023,title={First},author={A},year={2023},journal={J}}\n", encoding="utf-8")
            second.write_text("@article{b2024,title={Second},author={B},year={2024},journal={J}}\n", encoding="utf-8")
            output = root / "out"
            one = build_package(output, "Article", [first], [])
            two = build_package(output, "Article", [second], [])
            self.assertEqual(one["added"], 1)
            self.assertEqual(two["total"], 2)
            self.assertEqual(two["added"], 1)

    def test_citation_map_reads_latex_keys(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bib = root / "refs.bib"
            tex = root / "main.tex"
            bib.write_text("@article{k1,title={One},author={A},year={2024},journal={J}}\n", encoding="utf-8")
            tex.write_text("Text \\cite{k1}.", encoding="utf-8")
            build_package(root / "out", "Article", [bib], [], tex)
            data = json.loads((root / "out" / "zotero" / "citation_map.json").read_text(encoding="utf-8"))
            self.assertEqual(data["used_keys"], ["k1"])


class ZoteroGuardTests(unittest.TestCase):
    def make_docx(self, path: Path, field_text: str) -> None:
        xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            f"<w:body><w:p><w:r><w:instrText>{field_text}</w:instrText></w:r></w:p></w:body></w:document>"
        )
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("[Content_Types].xml", "<Types/>")
            archive.writestr("word/document.xml", xml)

    def test_detects_zotero_fields(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            docx = Path(tmp) / "paper.docx"
            self.make_docx(docx, "ADDIN ZOTERO_ITEM CSL_CITATION")
            report = inspect_docx(docx)
            self.assertTrue(report.has_zotero_fields)
            self.assertFalse(report.safe_to_rebuild)

    def test_static_docx_is_safe_to_rebuild(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            docx = Path(tmp) / "paper.docx"
            self.make_docx(docx, "PAGE")
            report = inspect_docx(docx)
            self.assertFalse(report.has_zotero_fields)
            self.assertTrue(report.safe_to_rebuild)


if __name__ == "__main__":
    unittest.main()
