"""Recognize paper identifiers by their syntax, and compare titles character by character."""

from __future__ import annotations

import html
import re
import unicodedata
from difflib import SequenceMatcher
from urllib.parse import unquote

# SICI DOIs from the 1990s contain <page::code>, so allow angle brackets only in that shape
DOI_RE = re.compile(r"\b10\.\d{4,9}/(?:[^\s\"'<>|，。；、（）【】《》]|<[^<>\s]*::[^<>\s]*>)+", re.I)
ARXIV_ID = r"(\d{4}\.\d{4,5}|[a-z-]+(?:\.[A-Z]{2})?/\d{7})(?:v\d+)?"
ARXIV_RE = re.compile(rf"(?:arxiv\.org/(?:abs|pdf|html)/|arxiv\s*:\s*){ARXIV_ID}", re.I)
PMID_RE = re.compile(r"(?:pubmed\.ncbi\.nlm\.nih\.gov/|\bPMID\s*:?\s*)(\d{1,9})\b", re.I)


def clean_doi(text: str | None) -> str | None:
    """The first DOI in the text, bare and lower case."""
    text = text or ""
    if re.search(r"10\.\d{4,9}(?:/|%2f)\S*%[0-9a-f]{2}|10\.\d{4,9}%2f", text, re.I):
        text = unquote(text)  # copied from a URL
    match = DOI_RE.search(text)
    if not match:
        return None
    doi = match.group(0).lower()
    if re.search(r"https?://(?!(?:dx\.)?doi\.org/)\S*$", text[: match.start()], re.I):
        # A publisher URL goes on after the DOI
        doi = re.sub(r"/(?:full|abstract|pdf|epdf|meta)$", "", re.split(r"[?#]", doi)[0])
        if doi.startswith(("10.1101/", "10.64898/")):
            doi = re.sub(r"v\d+(?:\.full(?:-text)?|\.abstract)?(?:\.pdf)?$", "", doi)
    while True:
        shorter = doi.rstrip(".,;:*_`~")
        for opening, closing in ("()", "[]", "{}"):
            if shorter.endswith(closing) and shorter.count(closing) > shorter.count(opening):
                shorter = shorter[:-1]
        if shorter == doi:
            return doi
        doi = shorter


def find_ids(text: str | None) -> dict[str, str]:
    """{"doi" | "arxiv" | "pmid": value} for identifiers written in the text."""
    text = (text or "").strip()
    if bare := re.fullmatch(ARXIV_ID, text):
        return {"arxiv": bare.group(1)}
    if doi := clean_doi(text):
        if doi.startswith("10.48550/arxiv."):
            return {"arxiv": re.sub(r"v\d+$", "", doi.removeprefix("10.48550/arxiv."))}
        return {"doi": doi}
    if match := ARXIV_RE.search(text):
        return {"arxiv": match.group(1)}
    if match := PMID_RE.search(text):
        return {"pmid": match.group(1)}
    return {}


def norm(text: str | None) -> str:
    """Letters and digits only, lower case: survives markup, punctuation, and dashes."""
    text = html.unescape(re.sub(r"<[^>]+>", "", text or ""))
    return "".join(c for c in unicodedata.normalize("NFKD", text).casefold() if c.isalnum())


def similarity(a: str | None, b: str | None) -> float:
    """0 to 1 for two titles, ignoring case, markup, and punctuation."""
    a, b = norm(a), norm(b)
    return round(SequenceMatcher(None, a, b, autojunk=False).ratio(), 3) if a and b else 0.0


def closeness(a: str | None, b: str | None) -> float:
    """Sort key for title hits: similarity, but a title cut short still ranks with near matches."""
    x, y = norm(a), norm(b)
    contained = min(len(x), len(y)) >= 10 and (x in y or y in x)
    return max(similarity(a, b), 0.9 if contained else 0.0)
