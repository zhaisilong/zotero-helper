# Changelog

Format: `## vX.Y.Z - YYYY-MM-DD`, newest first. Start each entry with Added, Changed, Fixed, or Removed, and describe behavior and impact rather than implementation details.

## v0.1.1 - 2026-12-29

- Added: `pdf` downloads papers from arXiv, and `add --arxiv-pdf` attaches them to the items it adds.
- Changed: `export` lists PDFs that Zotero has but could not be read in `pdf_errors`, with `reason` `not_on_this_computer` or `unreadable`; they looked like missing PDFs before.
- Changed: `add` marks a paper that occurs twice in the file as `repeated`, also with `--dry-run`, whose count was too high. Preview and import follow the same plan. One item that fails no longer hides the result of the others, and its repetition is not reported as present.
- Fixed: `add` could return the key of another item with the same title when both were saved at the same time.
- Changed: when OpenAlex cannot be asked for missing fields, for example because of a wrong key, the record says so in `warnings`.
- Added: how metadata is found, in the architecture page, and where to put an OpenAlex key, in the installation page.
- Fixed: DOIs copied from a URL with `%3C` or `%2F` in them were reported as not registered.
- Fixed: volumes that a publisher deposits as `Volume 12` are now `12`.
- Fixed: `add` failed on Zotero 7.
- Fixed: PDFs whose citation keys differ only in punctuation or case overwrote each other in an export.
- Fixed: installation commands pointed to a tag that does not exist; they now install `main`.

## v0.1.0 - 2026-12-29

- Added: `lookup` turns DOIs, arXiv ids, and PMIDs into BibTeX and RIS, and returns candidates for titles.
- Added: `find` looks for papers in Zotero, `add` adds the missing ones without duplicating identifiers, `export` writes citations and PDFs to a folder, `doctor` checks the connection.
- Added: a workflow for agents in the guide.
- Added: installation instructions for zotero-helper and zotero-mcp, with supported versions and a warning about the malicious zotero-mcp-server 0.18.1.
