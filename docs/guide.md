# zotero-helper guide

For the agent (or person) running the commands. The commands return facts; you decide what they mean.

## Process a paper list

Start with a list in any form: Markdown, CSV, pasted text. End with every paper in Zotero and one export folder.

**1. Read the list yourself.** Write one query per line to a file: the DOI, arXiv id, or `PMID:123` when the list gives one, otherwise the title alone, without authors, journal, or year. Keep track of which line belongs to which entry.

**2. Check the library.**

```sh
zotero-helper doctor
zotero-helper find -f queries.txt
```

- A match on `doi`, `arxiv`, or `pmid` is the same record.
- A match on `title` is only a candidate. Compare authors, year, and container before you call it the same paper. Corrections, replies, and reviews repeat the original title.
- No match for an identifier does not prove the paper is absent: the library may hold the preprint, or an item without a DOI. After step 3, run `find` again with the title.

**3. Look up what is missing.**

```sh
zotero-helper lookup -f missing.txt -o new
```

- For a title you get `candidates`. Pick by authors and year from the list, then look up the chosen DOI. If nothing fits, try fewer words: every word must occur in the title.
- For an identifier you get a `record`. Compare its title with the list; lists do contain wrong DOIs.
- `published_doi` means the preprint has a published version. Ask the user which one they want, unless they already said.
- `missing_fields`, `filled`, and `warnings` say how far to trust a record. Complete or correct the `item` in `new.json` when you have a source for the value; never invent one.
- `"retry": true` means the service did not answer, not that the paper does not exist. Run that query again.

**4. Add, after the user agrees.**

```sh
zotero-helper add new.json -c "Projects/Reading" --dry-run
zotero-helper add new.json -c "Projects/Reading"
```

`add` adds every record in the file, so look up only what should be added. It skips identifiers already in the library (`exists`) or earlier in the file (`repeated`) and is safe to repeat. Keep the returned `key` values. A `failed` item does not stop the others; look in Zotero before trying it again. A `repeated` item names the first one in `same_as` and has no key if that one failed. Records without any identifier cannot be recognized, so each run adds them again.

Add `--arxiv-pdf` to attach the PDF of records with an arXiv id. A published paper found by its DOI has no arXiv id in its record, even if a preprint exists.

**5. Other PDFs.** For an arXiv paper that was already in Zotero without a PDF, download it with `zotero-helper pdf 1706.03762 -o pdfs` and attach the returned `path` with zotero-mcp's `zotero_attach_file`. For everything else, tell the user which items have no PDF. In Zotero they select them and choose "Find Full Text", or drag files onto the items.

**6. Export.** Pass the keys from steps 2 and 4.

```sh
zotero-helper export ABCD1234 EFGH5678 -o refs
```

Report entries whose `pdfs` is empty, entries with `pdf_errors` (Zotero lists the PDF; `not_on_this_computer` means it has to be synced first, `unreadable` that Zotero did not hand it over), entries with `missing_fields`, and list entries you could not settle.

## Get BibTeX or RIS for DOIs only

```sh
zotero-helper lookup 10.1021/acs.jmedchem.9b01279 10.1093/nar/gkaa1100 -o refs
```

Zotero does not need to run. `refs.bib` and `refs.ris` hold the records that were found; the printed JSON lists the ones that were not.

## Use it next to zotero-mcp

[zotero-mcp](https://github.com/54yyyu/zotero-mcp) is for talking to the library: reading PDFs, notes, annotations, semantic search, editing an item. Use zotero-helper for lists: many papers in one call, a JSON answer, and adding on versions before Zotero 10, where zotero-mcp cannot write locally.
