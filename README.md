# zotero-helper

**English** · [简体中文](README.zh-CN.md)

Command-line tools that let an agent (Codex, Claude Code) take a paper list, see what is already in Zotero, get correct metadata for the rest, add it, and export a folder with BibTeX, RIS, and PDFs.

The tools report facts as JSON. Reading the list, deciding whether two titles are the same paper, and choosing a version are left to the agent, which follows [the workflow in the guide](docs/guide.md).

## Quick start

You need [uv](https://docs.astral.sh/uv/) and Zotero 7 or newer. In Zotero, turn on Settings > Advanced > "Allow other applications on this computer to communicate with Zotero", and keep it running.

```sh
uv tool install git+https://github.com/zhaisilong/zotero-helper
zotero-helper doctor
```

`doctor` prints the Zotero version, the number of items, and your collections. For zotero-mcp, supported versions, and connecting Codex or Claude, see [Installation](docs/installations.md). Then tell your agent:

> Read docs/guide.md in zotero-helper, then process papers.md: add what I don't have to the collection "Reading" and export everything to refs/.

## Entry points

| Command | What it does | Zotero |
| --- | --- | --- |
| `zotero-helper doctor` | Zotero version, item count, collections | reads |
| `zotero-helper find QUERY...` | matching items in My Library | reads |
| `zotero-helper lookup QUERY... -o STEM` | metadata into `STEM.json`, `STEM.bib`, `STEM.ris` | not needed |
| `zotero-helper add STEM.json -c COLLECTION` | adds those records; `--arxiv-pdf` attaches arXiv PDFs | writes |
| `zotero-helper pdf ID... -o DIR` | downloads PDFs from arXiv | not needed |
| `zotero-helper export KEY... -o DIR` | `references.bib`, `references.ris`, `pdfs/`, `manifest.json` | reads |

A query is a DOI, an arXiv id, `PMID:123`, a URL containing one of them, or a title. `-f FILE` reads one query per line. Every command prints one JSON object; a problem that stops the command is `{"error": ...}` with exit code 1.

## Features

### DOI to BibTeX and RIS

```sh
zotero-helper lookup 10.1038/s41586-021-03819-2 -o refs
```

Metadata comes from doi.org, which asks the agency that registered the DOI. OpenAlex helps out: it searches titles, fills fields the registry left empty, and stands in when the registry gives no answer. Each record names its `source`, the fields that were `filled`, and the `missing_fields`. Both files are written from the same record, so they always agree. [How metadata is found](ARCHITECTURE.md#how-metadata-is-found) has the details.

### Adding to Zotero

`add` works with Zotero 7, 8, 9, and later, and needs no API key. An item whose DOI, arXiv id, or PMID is already in My Library is reported as `exists` and not added again; one that occurs twice in the file is `repeated`. `--dry-run` shows what would happen.

### PDFs from arXiv

`add --arxiv-pdf` downloads and attaches the PDF of every added record that has an arXiv id. `pdf` only saves files, for example for items that are already in Zotero. Both get the latest version. A PDF that fails is reported as `pdf_error`; the item is added anyway. Attaching needs Zotero 7.0.20 or newer.

### Export

PDFs are the ones Zotero already has, renamed to the citation key. A citation key set in Zotero is kept. PDFs that Zotero lists but that could not be read are in `pdf_errors`, so an item without a PDF and an unreadable file are not confused.

### Settings

Both are optional environment variables; [Installation](docs/installations.md#4-set-an-openalex-key-optional) says where to put them.

| Variable | Use |
| --- | --- |
| `ZOTERO_HELPER_EMAIL` | contact address sent to metadata services, which treat identified clients better |
| `OPENALEX_API_KEY` | free key from openalex.org; without one, title searches have a small daily limit |

## Known issues

- So far tested only against a stand-in for Zotero, not a real library. Try `add` on a test collection first.
- PDFs are downloaded only from arXiv. Get others in Zotero, where your institution's access applies, then export. See [ideas for later](docs/future.md).
- Only My Library is used, not group libraries.
- Collections must exist before `add`.
- An existing item cannot be corrected from here. Edit it in Zotero or through [zotero-mcp](https://github.com/54yyyu/zotero-mcp).
- DOIs registered with CNKI often come with only a title and authors.
- A title search needs every word to occur in the title, so a typo in the list can hide a paper. Try again with fewer words.

## Docs

[Architecture](ARCHITECTURE.md) · [Installation](docs/installations.md) · [Guide](docs/guide.md) · [Plan](docs/plan.md) · [Changelog](CHANGELOG.md)
