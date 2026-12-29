# zotero-helper architecture

## Structure

| File | Responsibility |
| --- | --- |
| `cli.py` | the five commands; each prints one JSON object |
| `ids.py` | recognize identifiers by syntax, compare titles by characters |
| `web.py` | HTTP to metadata services: pacing, retries, "not found" versus "no answer" |
| `metadata.py` | look up by DOI, arXiv id, PMID, or title |
| `record.py` | what a record looks like and which fields it lacks |
| `cite.py` | write BibTeX and RIS |
| `zotero.py` | read from and add to the running Zotero app |

## Data flow

A record is a dict with Zotero's own field names. `lookup` builds it, `add` sends it to Zotero, `export` reads the same shape back, and `cite.py` writes either one. No command keeps state: the files `lookup` writes and Zotero itself are the state.

```
DOI ──> doi.org ──> registration agency ──┐
         OpenAlex (titles, empty fields) ─┴─> record ──> new.json / .bib / .ris ──> Zotero ──> export folder
```

## Interfaces

- **Metadata, main source:** `https://doi.org/<doi>` with `Accept: application/vnd.citationstyles.csl+json`. doi.org is run by the DOI Foundation and passes the request to the agency that registered the DOI. arXiv ids go to the arXiv API, PMIDs to Europe PMC for their DOI.
- **Metadata, auxiliary source:** OpenAlex, by exact DOI or by title words.
- **Zotero, reading:** the local API at `127.0.0.1:23119/api/`, Zotero 7+.
- **Zotero, writing:** `/connector/saveItems` and `/connector/updateSession`, the endpoints of Zotero's browser connector.

## Key trade-offs

- **Tools report, agents decide.** Titles that look alike, versions of one work, and wrong DOIs in a list need understanding. Rules for them grow without end and fail silently, so commands return candidates with a similarity and never choose.
- **Structured metadata instead of ready-made BibTeX.** The BibTeX that doi.org hands out has line breaks inside titles and unprotected names (`AlphaFold` becomes `alphafold`), JaLC offers none, and ISTIC and CNKI return a web page with status 200.
- **Status 200 is not success.** The content type is checked, and an article page is accepted only if its tags do not name another DOI.
- **Chapters and proceedings are read again from Crossref's own API.** CSL JSON keeps only the first container title, which for a book series is the series and not the book.
- **One auxiliary source.** OpenAlex ranked the right paper first for 10 of 10 test titles in December 2026; Crossref's title search missed or misplaced several and limits requests harder.
- **Writing through the connector endpoints.** The local API accepts writes only from Zotero 10. The connector's endpoints need no key and work since Zotero 7, but cannot create collections or change existing items.
- **`add` refuses known identifiers.** This is the one check that is not left to the agent, because duplicates in a library are tedious to undo.
