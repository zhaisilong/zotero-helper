# zotero-helper

**English** · [简体中文](README.zh-CN.md)

Give your agent (Codex, Claude Code) a paper list and get back one folder or zip with renamed PDFs and BibTeX. On the way it can complete your Zotero library: add what is missing, fill empty fields, and attach PDFs.

The tools report facts as JSON. Reading the list, deciding whether two titles are the same paper, and choosing a version are left to the agent, which follows [a short skill](skills/zotero-helper/SKILL.md).

## Quick start

You need [uv](https://docs.astral.sh/uv/) and Zotero 7 or newer. In Zotero, turn on Settings > Advanced > "Allow other applications on this computer to communicate with Zotero", and keep it running.

```sh
uv tool install git+https://github.com/zhaisilong/zotero-helper
zotero-helper doctor
```

`doctor` prints the Zotero version, the number of items, and your collections. [Install the skill](docs/installations.md#install-the-skill) to use it across projects. See [Installation](docs/installations.md) for zotero-mcp and supported versions. Then tell your agent:

> Use the zotero-helper skill on papers.md. Add what I don't have to the collection "Reading", and give me a zip with all PDFs and the bib file.

## Entry points

| Command | What it does | Zotero |
| --- | --- | --- |
| `zotero-helper doctor` | Zotero version, item count, collections | reads |
| `zotero-helper find QUERY...` | matching items in My Library | reads |
| `zotero-helper lookup QUERY... -o STEM` | metadata into `STEM.json` and `STEM.bib` | not needed |
| `zotero-helper add STEM.json [-c COLLECTION]` | adds those records; `--fill` completes items already there | writes |
| `zotero-helper pdf ID... -o DIR` | downloads PDFs from arXiv | not needed |
| `zotero-helper export -f LIST.json -o DIR --zip` | renamed PDFs, `references.bib`, `manifest.json`, and a zip | reads |

A query is a DOI, an arXiv id, `PMID:123`, a URL containing one of them, or a title. `-f FILE` reads one query per line. Every command prints one JSON object; a problem that stops the command is `{"error": ...}` with exit code 1.

## Features

The [guide](docs/guide.md) explains every field of the answers.

### DOI to BibTeX

```sh
zotero-helper lookup 10.1038/s41586-021-03819-2 -o refs
```

Metadata comes from doi.org, which asks the agency that registered the DOI. OpenAlex helps out: it searches titles, fills fields the registry left empty, and stands in when the registry gives no answer. Each record names its `source`, the fields that were `filled`, and the `missing_fields`. [How metadata is found](ARCHITECTURE.md#how-metadata-is-found) has the details.

### Adding to Zotero

`add` works with Zotero 7, 8, 9, and later, and needs no API key. An item whose DOI, arXiv id, or PMID is already in My Library is reported as `exists` and not added again; one that occurs twice in the file is `repeated`. `--dry-run` shows what would happen.

Both `add` and `export` check the whole list before writing. Conflicting identifiers and unusable local PDFs stop the batch, and `problems` names the rows to fix. A paper that is in Zotero more than once is skipped alone, with its copies listed in `keys`.

### Completing the library

`add --fill` fills only fields that are empty and attaches a PDF only to an item that has none. After writing, it reads the item again to make sure the change is there. It works through zotero-mcp's `zotero-cli`, and needs Zotero 10 or newer.

### PDFs from arXiv

`add --arxiv-pdf` downloads and attaches the PDF of every added record that has an arXiv id. `pdf` only saves files, for example for items that are already in Zotero. Both get the latest version. A PDF that fails is reported as `pdf_error`; the item is added anyway. Attaching needs Zotero 7.0.20 or newer.

### Export

A list can mix items in Zotero with papers that are not, and with PDFs from your disk. Each PDF is named after the citation key in Zotero, the same one as in the BibTeX file. Papers without such a key get the name you give in the list. One paper gives one PDF and one citation: supplements and further copies stay in Zotero and are listed in `other_pdfs`. A PDF that could not be read is reported in `pdf_error`, so it is not confused with a missing one.

Citations are taken from Zotero as they are. `zotero-helper export -f list.json -r new.json --fill -o refs --zip` fills their empty fields from the lookup, in the export only: Zotero, the keys, and the file names stay the same. `filled` in `manifest.json` names the source of each added field.

### Settings

Both are optional environment variables; [Installation](docs/installations.md#4-set-an-openalex-key-optional) says where to put them.

| Variable | Use |
| --- | --- |
| `ZOTERO_HELPER_EMAIL` | contact address sent to metadata services, which treat identified clients better |
| `OPENALEX_API_KEY` | free key from openalex.org; without one, title searches have a small daily limit |

## Known issues

- Attaching a PDF to an existing item (`add --fill`) has only been tested with a stand-in for Zotero. Finding, adding, exporting, and filling an empty field have been used on a real library with Zotero 11.
- PDFs are downloaded only from arXiv. Get others in Zotero, where your institution's access applies, then export. See [ideas for later](docs/future.md).
- Only My Library is used, not group libraries.
- `add` creates only the collection `Inbox`, its default; one named with `-c` must exist.
- A wrong value in an existing item is not corrected from here. Edit it in Zotero or through [zotero-mcp](https://github.com/54yyyu/zotero-mcp).
- DOIs registered with CNKI often come with only a title and authors.
- A title search needs every word to occur in the title, so a typo in the list can hide a paper. Try again with fewer words.

## Docs

[Architecture](ARCHITECTURE.md) · [Installation](docs/installations.md) · [Guide](docs/guide.md) · [Plan](docs/plan.md) · [Changelog](CHANGELOG.md)
