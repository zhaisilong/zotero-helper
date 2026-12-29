# zotero-helper guide

What each command takes and what its answer means. The workflow is in the [skill](../skills/zotero-helper/SKILL.md), which any agent can read; [Installation](installations.md#install-the-skill) shows how to install it.

Every command prints one JSON object. `{"error": ...}` with exit code 1 means that nothing was done.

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
| `published_doi` | the published version of a preprint |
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
| `pdf` | a local file; for `export` it replaces the PDF in Zotero |
| `name` | citation key and file name for a paper that has no citation key in Zotero; without it, one like `jumper2021highly` |

## add

`zotero-helper add new.json --dry-run` shows what adding every record in the file would do; without `--dry-run` it does it. New papers go to the top-level collection `Inbox`, which is created if needed (`creates_collection`), or to the one named with `-c "Projects/Reading"`, which must exist. With `-f list.json` it takes only the listed papers and attaches their PDFs. `--arxiv-pdf` gets missing PDFs from arXiv.

`--fill` also completes items that are already there. It fills fields that are empty and attaches a PDF if the item has none. It never changes a value, replaces a PDF, or moves an item. It needs Zotero 10 or newer and [zotero-mcp](installations.md#3-install-zotero-mcp) with permission to write.

| `status` | Meaning |
| --- | --- |
| `would_add`, `added` | new; `pdf` says whether a PDF was attached, `pdf_error` why not |
| `exists` | already there, in the listed `collections`. With `--fill`: `fields` are the values filled in, `pdf` and `pdf_from` the attached PDF, `fill_error` what went wrong |
| `repeated` | same paper as entry `same_as`, counted from 0; no `key` if that one failed |
| `conflict` | its identifiers belong to different items, listed in `keys`; nothing was added |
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

| Field | Meaning |
| --- | --- |
| `pdf` | the paper's PDF, or null |
| `pdf_error` | why a PDF could not be used; `reason` is `not_on_this_computer` (Zotero has to sync it first), `unreadable`, `not_found`, or `not_a_pdf`, which is often a saved error page. Null together with `pdf` means that there is no PDF |
| `other_pdfs` | PDFs of the item that were left out: supplements, recognized by their names, and further copies. If the paper itself is among them, name it as `pdf` in the list |
| `same_as` | the paper was listed before, at this position counted from 0 |

## Next to zotero-mcp

Use zotero-helper for lists: many papers in one call. Use [zotero-mcp](https://github.com/54yyyu/zotero-mcp) to talk to the library: read PDFs, notes, and annotations, search by meaning, or change one item.
