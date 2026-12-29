---
name: zotero-helper
description: Turn a paper list into one folder or zip with renamed PDFs and BibTeX, and complete the user's Zotero library on the way. Use for requests like “按这份清单把 PDF 和 bib 打包给我”, “这几篇在 Zotero 吗”, “把库里缺的补齐”, “能拿到的先拿，缺的我来”.
---

# Turn a paper list into a folder

The `zotero-helper` commands print facts as JSON; you decide what they mean. Use them instead of writing scripts. Run them in a new `works/YYYYMMDD-HHMMSS/` of the current project; the finished folder and zip go to `exports/` under the same timestamp. Neither belongs in Git. Keep the list's order and labels, and reply in the user's language.

1. **Find.** Put one DOI, arXiv ID, PMID, or title per line in `queries.txt`: `zotero-helper find -f queries.txt`. When an ID misses, search by title too, and compare authors and year before accepting a match. If the user only asked what they have, stop here.
2. **Look up.** `zotero-helper lookup -f queries.txt -o new`. For a title, choose a candidate and look up its DOI. Check that the record is the listed paper, and read `missing_fields` and `warnings`. Never invent a value. Repeat queries with `"retry": true`.
   **Prefer the published version.** For a preprint, take its `published_doi`; without one, look up the title, since authors often do not register it. If the authors match, look up the published DOI and use that record from here on. Keep the preprint only when nothing has been published or the list asks for it in words; an arXiv ID alone does not. If Zotero holds only the preprint, show the user both and ask; do not change that item.
3. **Get missing PDFs.** Look for an open copy of the published version. For papers kept as arXiv preprints: `zotero-helper pdf ID -o pdfs`. Check title, ID, and version on the first page. If the published PDF is out of reach, keep its citation, leave the PDF out, and give the user the link; never put the preprint in its place. Do not fight sites that refuse.
4. **Write `list.json`,** in the list's order. `key` is the Zotero item, `id` its record in `new.json`; give both for an item found by title. PDFs and citations are named after the citation key in Zotero; `name` is for papers without one.

   ```json
   [{"key": "ABCD1234", "id": "10.1021/acs.jcim.2c01073"},
    {"id": "10.1038/s41467-023-41948-6", "pdf": "pdfs/deng.pdf", "name": "deng2023"}]
   ```

   Leave `pdf` out when there is no file. If `add` or `export` answers with `problems`, nothing was written: fix those rows and run it again. A paper with several `keys` was skipped because Zotero has copies of it: compare them, put one as `key` in the list, and ask the user when unsure.

5. **Complete Zotero,** only if the user wants that. Show the preview, get a yes, then run it without `--dry-run`. New papers go to the collection `Inbox` unless the user names another with `-c`:
   `zotero-helper add new.json -f list.json --fill --dry-run`
6. **Package.** `zotero-helper export -f list.json -r new.json -o ../../exports/YYYYMMDD-HHMMSS --zip`. Zotero stays as it is; `--fill` completes the exported citations from `new.json`. Check that every paper has one PDF and one citation, and look at `other_pdfs` when a `pdf` is missing. Supplements stay out.
7. **Report** the path, the count, and each gap with its link and the reason. When the user supplies files, add them to `list.json` and export under a new timestamp.
