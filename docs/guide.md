# zotero-helper guide

What each command takes and what its answer means. The workflow is in the [skill](../skills/zotero-helper/SKILL.md), which any agent can read; [Installation](installations.md#install-the-skill) shows how to install it.

Every command prints one JSON object. A top-level `error` gives exit code 1. For a running import, check the status of each paper before retrying.

## find

`zotero-helper find -f queries.txt`

| Field | Meaning |
| --- | --- |
| `matched_on`: `doi`, `arxiv`, `pmid` | the same record |
| `matched_on`: `title` | only a candidate, with its `similarity`; corrections and replies repeat the original title |

No match for an identifier does not prove that the paper is absent. The library may hold the preprint, or an item without a DOI, so search by title as well.

## lookup

`zotero-helper lookup -f queries.txt -o new` writes `new.json` and `new.bib`. Zotero does not need to run.

| Field | Meaning |
| --- | --- |
| `candidates` | answers to a title; choose one and look up its DOI. Every word must occur in the title, so try fewer words when nothing fits |
| `source`, `filled` | who described the paper, and which fields came from elsewhere |
| `missing_fields` | still empty; complete `new.json` by hand only from a source |
| `warnings` | for example `retracted`, or a registry that gave no answer |
| `published_doi` | the published version of a preprint, if the authors registered it; without it, search by title |
| `retry: true` | the service did not answer; this says nothing about the paper |

## pdf

`zotero-helper pdf 1706.03762 -o pdfs` downloads the latest version from arXiv. Files already there are kept.

## The list file

`add -f` and `export -f` read the same JSON list, in the order you want:

```json
[{"key": "ABCD1234", "name": "ace2022"},
 {"id": "10.1038/s41467-023-41948-6", "pdf": "pdfs/deng.pdf", "name": "deng2023"}]
```

| Field | Meaning |
| --- | --- |
| `key` | an item in Zotero |
| `id` | DOI, arXiv id, or PMID. `export` uses the item in Zotero that has it, otherwise the record in a lookup file |
| both | this record belongs to that item, for example one found by title |
| `pdf` | a local file, as an absolute path or relative to the working directory. `export` takes it instead of the PDF in Zotero. `add` attaches it to a new item, and with `--fill` to one that has none |
| `name` | citation key and file name for a paper that has no citation key in Zotero; without it, one like `jumper2021highly` |

### Before anything is written

`add` (including `--dry-run`) and `export` check the whole list first. If a check fails, the command exits with code 1 and reports `problems`. Each problem includes a `row` of the list counted from 1 (keys on the command line count on after it), a `reason`, and an `error`. No item, collection, folder or zip is created.

- For a `conflict`, check the identifiers. Those of one paper belong to different Zotero items (`keys`), or two lookup records of one paper disagree on a cited field. A key cannot override a contradictory identifier.
- `not_found`, `unreadable`, or `not_a_pdf` (often a saved error page): correct the path. Leave `pdf` out if you have no file.
- A paper listed twice is handled once, at its first position, with a PDF from any of its rows. Two files with different contents are a `conflict`; `rows` names the earlier rows.

A paper that is in Zotero more than once does not stop the batch. Only that paper is skipped, and its copies are listed in `keys`. Compare them and name one as `key` in the list.

Once writing has started, a failed download or an error in Zotero affects only that paper. Its row in `results` says what happened.

## add

`zotero-helper add new.json --dry-run` shows what adding every record in the file would do; without `--dry-run` it does it. New papers go to the top-level collection `Inbox`, which is created if needed (`creates_collection`), or to the one named with `-c "Projects/Reading"`, which must exist. With `-f list.json` it takes only the listed papers and attaches their PDFs. `--arxiv-pdf` gets missing PDFs from arXiv.

`--fill` also completes items that are already there. It fills fields that are empty and attaches a PDF if the item has none. It never changes a value, replaces a PDF, or moves an item. It needs Zotero 10 or newer and [zotero-mcp](installations.md#3-install-zotero-mcp) with permission to write.

| `status` | Meaning |
| --- | --- |
| `would_add`, `added` | new; `pdf` says whether a PDF was attached, `pdf_error` why not |
| `exists` | already there, in the listed `collections`. With `--fill`: `fields` are the values filled in, `pdf` and `pdf_from` the attached PDF, `fill_error` what went wrong |
| `exists`, no `key` | Zotero has several copies, listed in `keys`; nothing was changed |
| `repeated` | same paper as entry `same_as`, counted from 0; no `key` if that one failed |
| `unfinished` | saved, but maybe without its collection or tags. Look in Zotero; do not add it again |
| `failed` | not saved; the others were still tried |

Running it again adds nothing twice. Records without any identifier are the exception.

## export

One paper gives one PDF and one citation. The PDF, the BibTeX entry, and `cite_key` share one name: the citation key in Zotero, else `name`.

`zotero-helper export -f list.json -r new.json -o refs --zip`, or `zotero-helper export KEY... -o refs` for items in Zotero.

```
refs/pdfs/deng2023.pdf   references.bib   manifest.json
refs.zip                 the same folder
```

The directory must be new or empty.

The citation of an item in Zotero is taken from there as it is. With `--fill`, its empty citation fields (authors, year, journal, volume, issue, pages, and the like) are filled from the lookup file given with `-r`. This changes the export only: nothing is written to Zotero, and existing values, citation keys, and file names stay. It needs the same DOI, arXiv id, or PMID and the same item type on both sides; a matching title is not enough, and different versions are not mixed.

The answer and `manifest.json` have these fields:

| Field | Meaning |
| --- | --- |
| `pdf` | the paper's PDF, or null |
| `pdf_error` | why the PDF in Zotero could not be used: `not_on_this_computer` (Zotero has to sync it first) or `unreadable`. Null together with `pdf` means that there is no PDF |
| `other_pdfs` | PDFs of the item that were left out: supplements, recognized by their names, and further copies. If the paper itself is among them, name it as `pdf` in the list |
| `filled` | with `--fill`: the added fields and where each came from |
| `missing_fields` | citation fields that are still empty |
| `skipped` | Zotero has this paper more than once, see `keys`. It has no PDF and no citation in this export |
| `same_as` | the paper was listed before, at this position counted from 0. With `keys`, two copies of it were named and the first was used |

## Next to zotero-mcp

Use zotero-helper for lists: many papers in one call. Use [zotero-mcp](https://github.com/54yyyu/zotero-mcp) to talk to the library: read PDFs, notes, and annotations, search by meaning, or change one item.
