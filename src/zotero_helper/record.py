"""Bibliographic records. A record's `item` uses Zotero's field names, so the same dict
can be checked, sent to Zotero, and written as BibTeX or RIS."""

from __future__ import annotations

import html
import re
from typing import TypedDict

from .ids import clean_doi, find_ids


class _Record(TypedDict):
    item: dict  # Zotero's own field names
    source: str  # who described the paper: crossref, datacite, jalc, arxiv, europepmc, openalex, landing page
    filled: dict[str, str]  # field -> source, for fields the main source left empty
    warnings: list[str]


class Record(_Record, total=False):
    """What a lookup returns."""

    published_doi: str  # the published version of a preprint
    missing_fields: list[str]  # still empty; set by the lookup command
    similarity: float  # to the title searched for; only for candidates


CONTAINER = {
    "journalArticle": "publicationTitle",
    "magazineArticle": "publicationTitle",
    "newspaperArticle": "publicationTitle",
    "conferencePaper": "proceedingsTitle",
    "bookSection": "bookTitle",
    "preprint": "repository",
    "thesis": "university",
    "report": "institution",
    "book": "publisher",
}
# Types whose Zotero schema has a DOI field in every supported version; others keep it in Extra
DOI_TYPES = {"journalArticle", "conferencePaper", "preprint", "dataset"}


def container(item: dict) -> str:
    value = item.get(CONTAINER.get(item.get("itemType", ""), "publicationTitle"), "")
    if not value and item.get("itemType") == "conferencePaper":
        value = item.get("conferenceName", "")
    return value or ""


def extra_field(item: dict, *names: str) -> str:
    for name in names:
        if match := re.search(rf"^{re.escape(name)}\s*:\s*(\S.*)$", item.get("extra") or "", re.I | re.M):
            return match.group(1).strip()
    return ""


def item_doi(item: dict) -> str:
    """The DOI as the record spells it."""
    value = item.get("DOI") or extra_field(item, "DOI")
    value = re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", value.strip(), flags=re.I)
    return value if clean_doi(value) else ""


def item_arxiv(item: dict) -> str:
    """The arXiv id from the archive ID or the URL, each read by itself: a bare number only counts alone."""
    return next(filter(None, (find_ids(item.get(field)).get("arxiv") for field in ("archiveID", "url"))), "")


def set_doi(item: dict, doi: str) -> None:
    if item["itemType"] in DOI_TYPES:
        item["DOI"] = doi
    else:
        item["extra"] = "\n".join(filter(None, [item.get("extra", ""), f"DOI: {doi}"]))


def year(item: dict) -> str:
    match = re.search(r"\b(1[5-9]\d{2}|20\d{2})\b", item.get("date") or "")
    return match.group(1) if match else ""


def clean_text(value: str | None, keep_markup: bool = False) -> str:
    """Collapse whitespace, decode entities, and drop markup Zotero cannot show."""
    text = value or ""
    for _ in range(2):  # some publishers deposit doubly escaped entities
        text = html.unescape(text)
    text = re.sub(r"<(/?)(?:jats:)?italic\b[^>]*>", r"<\1i>", text)
    text = re.sub(r"<(/?)(?:jats:)?bold\b[^>]*>", r"<\1b>", text)
    text = re.sub(r"<(/?)jats:(su[bp])\b[^>]*>", r"<\1\2>", text)
    allowed = r"(?!/?(?:i|b|sub|sup)>)" if keep_markup else ""
    text = re.sub(rf"<{allowed}/?[a-zA-Z][^<>]*>", "", text)
    return re.sub(r"\s+", " ", text).strip()


def missing_fields(item: dict) -> tuple[list[str], list[str]]:
    """(required, recommended) fields that are empty, by reader-facing name."""
    kind = item.get("itemType", "")
    required, recommended = [], []
    if not item.get("title"):
        required.append("title")
    if not item.get("creators"):
        required.append("authors")
    if not year(item):
        required.append("year")
    if kind in CONTAINER and not container(item):
        required.append(CONTAINER[kind])
    if kind == "journalArticle":
        recommended += [f for f in ("volume", "pages") if not item.get(f)]
    elif kind in {"conferencePaper", "bookSection"} and not item.get("pages"):
        recommended.append("pages")
    return required, recommended


def summary(item: dict) -> dict:
    """The few fields needed to tell papers apart."""
    creators = item.get("creators") or []
    names = [c.get("name") or " ".join(filter(None, [c.get("firstName"), c.get("lastName")])) for c in creators]
    return {
        "type": item.get("itemType", ""), "title": item.get("title", ""), "authors": names[:3] + (["et al."] if len(names) > 3 else []),
        "year": year(item), "container": container(item), "doi": item_doi(item), "url": item.get("url", ""),
    }  # fmt: skip
