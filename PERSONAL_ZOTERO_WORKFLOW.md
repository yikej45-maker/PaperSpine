# Personal Zotero Workflow

This repository uses two long-lived local branches:

- `main`: clean upstream-tracking branch.
- `feature/zotero-workflow`: personal Zotero integration.

## Daily Use

Install the personal branch into Codex:

```powershell
git switch feature/zotero-workflow
python src/scripts/sync_local_installs.py --dist-only
.\install.ps1 -Target codex
```

Restart Codex after installation.

## Receive Upstream Updates

Do not reclone the repository. Update and merge:

```powershell
git switch main
git fetch upstream
git merge --ff-only upstream/main
git push origin main

git switch feature/zotero-workflow
git merge main
python src/scripts/sync_local_installs.py --dist-only
python -m unittest discover -s tests
.\install.ps1 -Target codex
```

Resolve merge conflicts on `feature/zotero-workflow`; keep `main` free of
personal modifications.

## Update-Skill Warning

The bundled `paper-spine-update` skill follows the official upstream release
archive. Running it can replace the installed personal build with the official
build. For this personal branch, prefer the merge-and-reinstall sequence above.

## Per-Article Zotero Flow

1. Export the article collection or new references from Zotero/CNKI as RIS or
   BibTeX.
2. Run `zotero_bridge.py` with the same collection name and output directory.
3. Import `zotero/references.ris` into the matching Zotero collection.
4. Attach PDFs listed as missing in `pdf_attachment_map.csv`.
5. Insert real citations with the Zotero Word plugin.
6. Save the field-bearing document as `final_paper/paper_zotero.docx`.
7. Run `zotero_guard.py --require-fields` before PaperSpine edits.
8. Preserve the field-bearing document and make local edits only.
