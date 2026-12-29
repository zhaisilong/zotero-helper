# Changelog

Format: `## vX.Y.Z - YYYY-MM-DD`, newest first. Start each entry with Added, Changed, Fixed, or Removed, and describe behavior and impact rather than implementation details.

## v0.1.0 - 2026-12-29

- Added: `lookup` turns DOIs, arXiv ids, and PMIDs into BibTeX and RIS, and returns candidates for titles.
- Added: `find` looks for papers in Zotero, `add` adds the missing ones without duplicating identifiers, `export` writes citations and PDFs to a folder, `doctor` checks the connection.
- Added: a workflow for agents in the guide.
- Added: installation instructions for zotero-helper and zotero-mcp, with supported versions and a warning about the malicious zotero-mcp-server 0.18.1.
