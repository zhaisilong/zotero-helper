# zotero-helper architecture

## Structure

| File | Responsibility |
| --- | --- |
| `cli.py` | the six commands; each prints one JSON object |
| `ids.py` | recognize identifiers by syntax, compare titles by characters |
| `web.py` | HTTP to metadata services: pacing, retries, "not found" versus "no answer" |
| `metadata.py` | look up by DOI, arXiv id, PMID, or title |
| `record.py` | what a record looks like and which fields it lacks |
| `plan.py` | match list rows to Zotero and lookup records, check local PDFs and merge repeats before writing |
| `cite.py` | choose citation keys, fill empty fields in export copies and write BibTeX |
| `pdf.py` | download PDFs from arXiv |
| `zotero.py` | read from and add to the running Zotero app |

## Data flow

A record is a dict with Zotero's own field names. `lookup` builds it, `add` sends it to Zotero, `export` reads the same shape back, and `cite.py` writes either one. No command keeps state: the files `lookup` writes and Zotero itself are the state.

```
DOI ──> doi.org ──> registration agency ──┐
         OpenAlex (titles, empty fields) ─┴─> record ──> new.json / new.bib ──> Zotero ──> export folder
```

## Changing the library

- **New items** are saved through the endpoints of Zotero's browser connector, with their PDF. This needs no key and works since Zotero 7.
- **Existing items** are changed, and the collection `Inbox` is created, by `zotero-cli`, which comes with zotero-mcp and holds the user's permission to write. zotero-helper decides what is empty, passes only that, and reads the item again afterwards. It does not trust the program's word.

## How metadata is found

Metadata comes from registries and open APIs. A web page is read in one case only, described below. What can be known for certain is fetched, what needs judgement goes to the agent as candidates, and what cannot be found is reported.

| Input | Main source | If it gives nothing |
| --- | --- | --- |
| DOI | doi.org, which passes the request to the agency that registered the DOI | citation tags of the article page, then OpenAlex |
| arXiv id | arXiv API | the arXiv record at DataCite |
| PMID | Europe PMC for the DOI, then as for a DOI | the Europe PMC record, when there is no DOI |
| title | OpenAlex, the five closest candidates | nothing is chosen; the agent compares authors and year |

For a DOI:

1. Ask `https://doi.org/<doi>` for `application/vnd.citationstyles.csl+json`. doi.org is run by the DOI Foundation; Crossref, DataCite, mEDRA, and JaLC answer through it.
2. For a chapter or proceedings paper, read the full record from Crossref's own API.
3. If the answer is a web page, or the agency's service is down, read the page's citation tags (Highwire, Dublin Core, PRISM). This is mostly for Chinese DOIs registered with ISTIC or CNKI. Tags that name another DOI are refused.
4. If a journal article lacks authors, date, journal, volume, issue, or pages, fill only those from the OpenAlex record of the same DOI. Nothing is overwritten.
5. Write BibTeX from the record.

Every record can be traced: `source`, `filled` (field and where it came from), `missing_fields`, `warnings`, and `published_doi` when a preprint names its published version. "Not registered" and "no answer" are different errors; the second has `"retry": true`.

Requests go out one at a time. Pauses per host: doi.org 0.5 s, Crossref 1 s, arXiv API 3 s, arXiv PDFs 1 s, others 0.1 s. Rate limits and server errors are tried four times with doubling waits. Paywalls and CAPTCHAs are not worked around.

## Interfaces

- **Metadata:** see above.
- **Zotero, reading:** the local API at `127.0.0.1:23119/api/`, Zotero 7+.
- **Zotero, writing:** `/connector/saveItems`, `/connector/updateSession`, and `/connector/saveAttachment` (Zotero 7.0.20 or newer), the endpoints of Zotero's browser connector.

## Key trade-offs

- **Tools report, agents decide.** Titles that look alike, versions of one work, and wrong DOIs in a list need understanding. Rules for them grow without end and fail silently, so commands return candidates with a similarity and never choose.
- **Structured metadata instead of ready-made BibTeX.** The BibTeX that doi.org hands out has line breaks inside titles and unprotected names (`AlphaFold` becomes `alphafold`), JaLC offers none, and ISTIC and CNKI return a web page with status 200.
- **The registry leads, OpenAlex helps.** 64 drug-research papers from 1998 to 2025 were compared with PubMed in December 2026 on title, year, volume, pages, first author, and number of authors. All six agreed for 60 papers from doi.org and for 50 from OpenAlex. Of the four differences from doi.org, two were notation and two were chapters with missing fields. OpenAlex gave the online year instead of the issue year for nine papers and has names only as one string, which splits some wrongly. Publishers feed PubMed too, so this shows consistency, not truth; Chinese DOIs and proceedings were not in the sample. [Report](docs/reports/2026-12-29-metadata-sources.md), in Chinese.
- **Status 200 is not success.** The content type is checked, and an article page is accepted only if its tags do not name another DOI.
- **Chapters and proceedings are read again from Crossref's own API.** CSL JSON keeps only the first container title, which for a book series is the series and not the book.
- **One auxiliary source.** OpenAlex ranked the right paper first for 10 of 10 test titles in December 2026; Crossref's title search missed or misplaced several and limits requests harder.
- **Writing through the connector endpoints.** The local API accepts writes only from Zotero 10. The connector's endpoints need no key and work since Zotero 7, but cannot create collections or change existing items.
- **`zotero-cli` for existing items.** Writing them ourselves would mean a second permission dialog, key storage, and a four-step upload that zotero-mcp already has.
- **One paper, one PDF, one citation.** Zotero knows which attachment it opens for an item, normally the PDF added first. That fails when a supplement came first, so files named like supporting information are set aside before. This is a rule about names, not content; `other_pdfs` shows what it left out.
- **One list check.** `plan.prepare` uses the same identifiers as `find` and runs before `add`, its preview, and `export`. It indexes the library and lookup records once. Contradictory identifiers and invalid local files stop the batch. Copies of one paper in Zotero only skip that paper: choosing one is left to the agent, and one untidy item should not hold up a list. Repeated rows point to the first occurrence, even when a later row supplies the file.
- **Stable citations.** `export` assigns keys before `--fill` can add authors or a date. It fills only a copy of a Zotero item matched by identifier and type. Each new field keeps its lookup source, falling back to the record source and then `lookup`. The manifest and BibTeX use the same copy.
- **New items are found by a one-time tag.** Zotero does not return the key of a saved item, and titles are not unique, so `add` tags the item with a random mark, looks it up, and replaces the mark with the real tags.
- **PDFs only from arXiv.** Every paper there is open, and `export.arxiv.org` is meant for programs. Publishers need access rights and block scripts.
- **Flat modules, no plug-ins for sources.** Two sources do not need a framework. Logic leaves `cli.py` when a second command needs it or when it deserves a test of its own.
