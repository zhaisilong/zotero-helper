"""Look up a record by DOI, arXiv id, or PMID, and candidates by title.

One main and one auxiliary source per DOI. The main source is doi.org, run by the DOI Foundation:
it passes the request to the agency that registered the DOI (Crossref, DataCite, mEDRA, JaLC),
which answers with CSL JSON. ISTIC and CNKI answer with a web page and status 200, so its meta
tags are read instead. The auxiliary source, OpenAlex, searches by title, fills fields the
registry left empty, and stands in when the registry gives no answer. Every record says where
it came from.
Ready-made BibTeX from these services is not used: see ARCHITECTURE.md.
"""

from __future__ import annotations

import os
import re
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from urllib.parse import quote, urlsplit

from .ids import clean_doi, closeness, norm, similarity
from .record import CONTAINER, Record, clean_text, item_doi, missing_fields, set_doi
from .web import NotFound, Unavailable, Web

CSL_JSON = "application/vnd.citationstyles.csl+json"
TYPES = {
    "journal-article": "journalArticle", "article-journal": "journalArticle",
    "proceedings-article": "conferencePaper", "paper-conference": "conferencePaper",
    "book-chapter": "bookSection", "chapter": "bookSection", "book-section": "bookSection", "reference-entry": "bookSection",
    "book": "book", "monograph": "book", "edited-book": "book", "reference-book": "book",
    "posted-content": "preprint", "article": "preprint",
    "dissertation": "thesis", "thesis": "thesis",
    "report": "report", "report-component": "report",
    "dataset": "dataset", "software": "computerProgram",
}  # fmt: skip
AGENCIES = {"crossref": "crossref", "datacite": "datacite", "crosscite": "datacite", "medra": "medra", "japanlinkcenter": "jalc"}


def _first(value):
    return (value[0] if value else "") if isinstance(value, list) else (value or "")


def _date(value: dict | None) -> str:
    parts = ((value or {}).get("date-parts") or [[]])[0]
    parts = [int(p) for p in parts if p]
    return "-".join(f"{p:04d}" if i == 0 else f"{p:02d}" for i, p in enumerate(parts))


def _fix_caps(name: str) -> str:
    return name.title() if len(name) > 3 and name.isupper() else name


def _creators(people: list[dict], role: str = "author") -> list[dict]:
    creators = []
    for person in people or []:
        family = clean_text(person.get("family"))
        given = clean_text(person.get("given"))
        name = clean_text(person.get("name") or person.get("literal"))
        if family and given:
            particle = person.get("non-dropping-particle")
            family = " ".join(filter(None, [particle, _fix_caps(family)]))
            if suffix := clean_text(person.get("suffix")):
                given = f"{given}, {suffix}"
            creators.append({"creatorType": role, "firstName": _fix_caps(given), "lastName": family})
        elif re.fullmatch(r"[^\W\d_]+, ?[^\W\d_]+", family or given or name) and not (family or given or name).isascii():
            last, first = re.split(r", ?", family or given or name)  # JaLC puts "北本, 朝展" in one field
            creators.append({"creatorType": role, "firstName": first, "lastName": last})
        elif name or family or given:
            creators.append({"creatorType": role, "name": name or family or given})
    return creators


def from_csl(data: dict, source: str) -> Record:
    """Map a Crossref message or CSL JSON to a record."""
    kind = TYPES.get(data.get("type", ""))
    containers = (
        [clean_text(c) for c in data.get("container-title") or [] if c]
        if isinstance(data.get("container-title"), list)
        else [clean_text(data.get("container-title"))]
    )
    containers = [c for c in containers if c]
    if kind is None or (kind == "preprint" and data.get("type") == "article" and containers and data.get("volume")):
        kind = "journalArticle" if containers else "document"
    title = clean_text(_first(data.get("title")), keep_markup=True)
    subtitle = clean_text(_first(data.get("subtitle")), keep_markup=True)
    if subtitle and norm(subtitle) not in norm(title):
        title = f"{title.rstrip(':')}: {subtitle}"
    item: dict = {"itemType": kind, "title": title, "creators": _creators(data.get("author"))}
    editors = _creators(data.get("editor"), "editor")
    if kind in {"book", "bookSection", "conferencePaper"}:
        item["creators"] += editors
    # Citations use the issue date; the online date is often the year before
    item["date"] = next(filter(None, (_date(data.get(k)) for k in ("published-print", "issued", "published", "posted"))), "")
    publisher = clean_text(data.get("publisher"))
    if kind == "preprint":
        institution = _first(data.get("institution"))
        item["repository"] = clean_text(institution.get("name") if isinstance(institution, dict) else institution) or publisher
        item["genre"] = "Preprint"
    elif kind in {"thesis", "report"}:
        institution = _first(data.get("institution"))
        item[CONTAINER[kind]] = clean_text(institution.get("name") if isinstance(institution, dict) else "") or publisher
    elif kind == "dataset":
        item["repository"] = publisher
    elif kind == "computerProgram":
        item["company"] = publisher
        item["versionNumber"] = clean_text(data.get("version"))
    elif publisher and kind != "document":
        item["publisher"] = publisher
    if kind in {"journalArticle", "conferencePaper", "bookSection"} and containers:
        # Books in a series list the series first and the book last
        item[CONTAINER[kind]] = containers[-1]
        if kind != "journalArticle" and len(containers) > 1:
            item["series"] = containers[0]
    if kind == "conferencePaper" and isinstance(data.get("event"), dict):
        item["conferenceName"] = clean_text(data["event"].get("name"))
    if kind == "journalArticle":
        item["journalAbbreviation"] = clean_text(_first(data.get("short-container-title")) or data.get("container-title-short"))
        item["ISSN"] = ", ".join(data["ISSN"]) if isinstance(data.get("ISSN"), list) else data.get("ISSN", "")
        item["issue"] = str(data.get("issue") or "")
    if kind in {"journalArticle", "conferencePaper", "bookSection"}:
        item["volume"] = re.sub(r"^vol(?:ume|\.)?\s*(?=\d)", "", str(data.get("volume") or ""), flags=re.I)
        item["pages"] = str(data.get("page") or data.get("article-number") or data.get("number") or "")
    if kind in {"book", "bookSection", "conferencePaper"}:
        item["ISBN"] = str(_first(data.get("ISBN")))
        item["place"] = clean_text(data.get("publisher-location") or data.get("publisher-place"))
    item["abstractNote"] = re.sub(r"^(?:Abstract|ABSTRACT)[\s:.]*", "", clean_text(data.get("abstract")))
    item["language"] = data.get("language") or ""
    doi = data.get("DOI") or ""
    if doi:
        doi = doi.lower() if doi.isupper() or source != "crossref" else doi
        set_doi(item, doi)
        item["url"] = f"https://doi.org/{doi}"
    record: Record = {"item": {k: v for k, v in item.items() if v}, "source": source, "filled": {}, "warnings": []}
    relation = (data.get("relation") or {}).get("is-preprint-of") or []
    if relation and (published := clean_doi(relation[0].get("id"))):
        record["published_doi"] = published
    if any(u.get("type") in {"retraction", "withdrawal"} for u in data.get("updated-by") or []):
        record["warnings"].append("retracted")
    return record


class _MetaTags(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags: dict[str, list[str]] = {}

    def handle_starttag(self, tag, attrs):
        if tag == "meta":
            attrs = dict(attrs)
            name = (attrs.get("name") or attrs.get("property") or "").lower().replace("dcterms.", "dc.")
            if value := clean_text(attrs.get("content")):
                self.tags.setdefault(name, []).append(value)


def from_landing_page(page: str, doi: str) -> Record:
    """Read Highwire, Dublin Core, and PRISM tags, or CNKI's DOI handler table."""
    parser = _MetaTags()
    parser.feed(page)
    tags = parser.tags

    def pick(*names: str) -> str:
        return next((tags[n][0] for n in names if tags.get(n)), "")

    stated = clean_doi(pick("citation_doi", "prism.doi", "dc.identifier", "dc.identifier.doi"))
    if stated and stated != clean_doi(doi):
        raise Unavailable(f"landing page describes another DOI ({stated})")
    title = pick("citation_title", "dc.title", "prism.title")
    names = tags.get("citation_author") or tags.get("citation_authors") or tags.get("dc.creator") or tags.get("dc.contributor") or []
    if not title:
        table = {k: clean_text(v) for k, v in re.findall(r"<label>\s*(题名|作者|来源|出版年)\s*[:：]\s*</label>(.*?)</td>", page, re.S)}
        title, names = table.get("题名", ""), [table.get("作者", "")]
        tags = {"prism.publicationname": [table.get("来源", "")], "prism.publicationdate": [table.get("出版年", "")]}
    if not title:
        raise Unavailable("landing page has no citation tags")
    people = []
    for name in (n.strip() for entry in names for n in re.split(r"[;；]|(?<=[\u4e00-\u9fff])[,，、]", entry)):
        if not name:
            continue
        if re.fullmatch(r"[\u4e00-\u9fff·]{2,4}", name):
            people.append({"name": name})  # splitting would guess at two-character family names
        elif "," in name:
            family, given = name.split(",", 1)
            people.append({"family": family.strip(), "given": given.strip()})
        elif " " in name:
            given, family = name.rsplit(" ", 1)
            people.append({"family": family, "given": given})
        else:
            people.append({"name": name})
    first = pick("citation_firstpage", "prism.startingpage", "dc.citation.spage")
    last = pick("citation_lastpage", "prism.endingpage", "dc.citation.epage")
    date = re.match(
        r"(\d{4})(?:[-/](\d{1,2}))?(?:[-/](\d{1,2}))?",
        pick("citation_publication_date", "citation_date", "prism.publicationdate", "dc.date", "citation_online_date", "citation_year"),
    )
    data = {
        "type": "journal-article",
        "title": title,
        "author": people,
        "container-title": pick("citation_journal_title", "prism.publicationname", "dc.relation.ispartof", "dc.source"),
        "container-title-short": pick("citation_journal_abbrev"),
        "volume": pick("citation_volume", "prism.volume", "dc.citation.volume"),
        "issue": pick("citation_issue", "prism.number", "prism.issue", "dc.citation.issue"),
        "page": "-".join(dict.fromkeys(filter(None, [first, last]))),
        "issued": {"date-parts": [[p for p in date.groups() if p]]} if date else None,
        "ISSN": pick("citation_issn", "prism.issn"),
        "abstract": pick("citation_abstract", "dc.description"),
        "publisher": pick("citation_publisher", "dc.publisher"),
        "DOI": doi,
    }
    return from_csl(data, "landing page")


def from_openalex(work: dict) -> Record:
    biblio = work.get("biblio") or {}
    source = (work.get("primary_location") or {}).get("source") or {}
    kind = {"article": "journal-article", "review": "journal-article", "letter": "journal-article", "preprint": "posted-content"}.get(
        work.get("type", ""), work.get("type", "")
    )
    if kind == "journal-article" and source.get("type") == "conference":
        kind = "proceedings-article"
    people = []
    for author in work.get("authorships") or []:
        given, _, family = (author.get("raw_author_name") or author["author"]["display_name"]).rpartition(" ")
        people.append({"family": family, "given": given} if given else {"name": family})
    data = {
        "type": kind,
        "title": work.get("title"),
        "author": people,
        "container-title": source.get("display_name"),
        "institution": {"name": source.get("display_name")},
        "ISSN": source.get("issn") or [],
        "volume": biblio.get("volume"),
        "issue": biblio.get("issue"),
        "page": "-".join(dict.fromkeys(filter(None, [biblio.get("first_page"), biblio.get("last_page")]))),
        "issued": {"date-parts": [(work.get("publication_date") or "").split("-")]},
        "DOI": clean_doi(work.get("doi")),
    }
    return from_csl(data, "openalex")


class Resolver:
    def __init__(self, web: Web | None = None):
        self.web = web or Web()

    # -- DOI ---------------------------------------------------------------

    def by_doi(self, doi: str) -> Record:
        doi = clean_doi(doi) or doi
        if doi.startswith("10.48550/arxiv."):
            return self.by_arxiv(re.sub(r"v\d+$", "", doi.removeprefix("10.48550/arxiv.")))
        try:
            record = self._registry(doi)
        except Unavailable as error:
            try:
                record = self._openalex(doi)
            except Unavailable as second:
                raise Unavailable(f"{error}; {second}") from second
            if not record:
                raise
            record["warnings"].append(f"registry gave no metadata ({error})")
            return record
        found = clean_doi(item_doi(record["item"]))
        if found and found != doi:
            record["warnings"].append(f"registered under {found}, not {doi}")
        item = record["item"]
        if item["itemType"] == "journalArticle" and any(missing_fields(item)):
            try:
                other = self._openalex(doi) or {"item": {}}
            except Unavailable as error:
                other = {"item": {}}
                record["warnings"].append(f"empty fields were not looked up elsewhere ({error})")
            for field in ("creators", "date", "publicationTitle", "volume", "issue", "pages"):
                if not item.get(field) and other["item"].get(field):
                    item[field] = other["item"][field]
                    record["filled"][field] = "openalex"
        return record

    def _registry(self, doi: str) -> Record:
        """Main source: doi.org, which passes the request to the agency that registered the DOI."""
        url = f"https://doi.org/{quote(doi, safe='/')}"
        try:
            response = self.web.get(url, accept=CSL_JSON)
        except NotFound as error:
            if error.host == "doi.org":
                raise NotFound(f"DOI is not registered: {doi}", error.host) from error
            raise Unavailable(f"{error.host} returns no metadata") from error
        except Unavailable:
            # The agency's metadata service is down (often ISTIC's); the article page may still be up
            response = self.web.get(url, accept="text/html")
        # The status is 200 even when the target ignored the Accept header and sent a page
        if "json" not in response.headers.get("Content-Type", ""):
            if (response.encoding or "iso-8859-1").lower() == "iso-8859-1":
                response.encoding = response.apparent_encoding
            return from_landing_page(response.text, doi)
        host = urlsplit(response.url).netloc
        try:
            data = response.json()
        except ValueError as error:
            raise Unavailable(f"{host}: answer is not JSON") from error
        source = next((name for part, name in AGENCIES.items() if part in host), host)
        record = from_csl(data, source)
        if source == "crossref" and record["item"]["itemType"] in {"bookSection", "conferencePaper"}:
            # CSL JSON keeps only the first container title, which for a series is not the book
            try:
                record = from_csl(self.web.json(f"https://api.crossref.org/works/{quote(doi, safe='')}")["message"], source)
            except (NotFound, Unavailable):
                record["warnings"].append("the book title may be the series title")
        return record

    # -- OpenAlex, the auxiliary source --------------------------------------

    def _ask_openalex(self, path: str, **params) -> dict:
        if key := os.environ.get("OPENALEX_API_KEY"):
            params["api_key"] = key
        return self.web.json(f"https://api.openalex.org/works{path}", params=params)

    def _openalex(self, doi: str) -> Record | None:
        """The record of this exact DOI, or None when OpenAlex does not have it."""
        try:
            work = self._ask_openalex(f"/doi:{quote(doi, safe='/')}")
        except NotFound:
            return None
        return from_openalex(work) if clean_doi(work.get("doi")) == doi else None

    def by_title(self, title: str, limit: int = 5) -> list[Record]:
        """Records whose title has these words, closest first. Choosing is up to the caller."""
        plain = " ".join(re.sub(r"[^\w\s]", " ", title).split())  # punctuation is filter syntax there
        records = [
            from_openalex(w) for w in self._ask_openalex("", filter=f"title.search:{plain}", per_page=25)["results"] if w.get("title")
        ]
        for record in records:
            record["similarity"] = similarity(title, record["item"]["title"])
        return sorted(records, key=lambda r: -closeness(title, r["item"]["title"]))[:limit]

    # -- arXiv and PubMed --------------------------------------------------

    def _arxiv(self, params: dict) -> list[Record]:
        text = self.web.get("https://export.arxiv.org/api/query", params=params).content
        ns = {"a": "http://www.w3.org/2005/Atom", "x": "http://arxiv.org/schemas/atom"}
        try:
            entries = ET.fromstring(text).findall("a:entry", ns)
        except ET.ParseError as error:
            raise Unavailable("arXiv: answer is not XML") from error
        records = []
        for entry in entries:
            match = re.search(r"/abs/(.+?)(?:v\d+)?$", entry.findtext("a:id", "", ns))
            if not match:
                continue
            people = []
            for name in entry.findall("a:author/a:name", ns):
                given, _, family = clean_text(name.text).rpartition(" ")
                people.append({"family": family, "given": given} if given else {"name": family})
            arxiv = match.group(1)
            item = {
                "itemType": "preprint",
                "title": clean_text(entry.findtext("a:title", "", ns)),
                "creators": _creators(people),
                "date": entry.findtext("a:published", "", ns)[:10],
                "repository": "arXiv",
                "archiveID": f"arXiv:{arxiv}",
                "DOI": f"10.48550/arXiv.{arxiv}",
                "url": f"https://arxiv.org/abs/{arxiv}",
                "abstractNote": clean_text(entry.findtext("a:summary", "", ns)),
            }
            category = entry.find("x:primary_category", ns)
            if category is not None:
                item["extra"] = f"arXiv category: {category.get('term')}"
            record: Record = {"item": item, "source": "arxiv", "filled": {}, "warnings": []}
            if published := clean_doi(entry.findtext("x:doi", "", ns)):
                record["published_doi"] = published
            records.append(record)
        return records

    def by_arxiv(self, arxiv: str) -> Record:
        try:
            if records := self._arxiv({"id_list": arxiv}):
                return records[0]
        except (NotFound, Unavailable):
            pass
        record = self._registry(f"10.48550/arxiv.{arxiv}")
        record["item"].update(
            itemType="preprint", repository="arXiv", archiveID=f"arXiv:{arxiv}",
            DOI=f"10.48550/arXiv.{arxiv}", url=f"https://arxiv.org/abs/{arxiv}",
        )  # fmt: skip
        return record

    def by_pmid(self, pmid: str) -> Record:
        results = self.web.json(
            "https://www.ebi.ac.uk/europepmc/webservices/rest/search",
            params={"query": f"EXT_ID:{pmid} AND SRC:MED", "format": "json", "resultType": "core"},
        )["resultList"]["result"]
        if not results:
            raise NotFound(f"PMID not found: {pmid}")
        result = results[0]
        if doi := clean_doi(result.get("doi")):
            record = self.by_doi(doi)
        else:
            journal = result.get("journalInfo") or {}
            date = result.get("firstPublicationDate") or str(journal.get("yearOfPublication") or "")
            record = from_csl({
                "type": "journal-article",
                "title": result.get("title", "").rstrip("."),
                "author": [{"family": a.get("lastName"), "given": a.get("firstName") or a.get("initials"), "name": a.get("collectiveName")}
                           for a in (result.get("authorList") or {}).get("author", [])],
                "container-title": (journal.get("journal") or {}).get("title"),
                "container-title-short": (journal.get("journal") or {}).get("medlineAbbreviation"),
                "ISSN": (journal.get("journal") or {}).get("issn") or "",
                "volume": journal.get("volume"), "issue": journal.get("issue"), "page": result.get("pageInfo"),
                "issued": {"date-parts": [date.split("-")]} if date else None,
                "abstract": result.get("abstractText"),
            }, "europepmc")  # fmt: skip
            record["item"]["url"] = f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/"
        item = record["item"]
        item["extra"] = "\n".join(filter(None, [item.get("extra"), f"PMID: {pmid}"]))
        return record
