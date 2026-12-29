"""Write records as BibTeX and RIS from the same fields, so the two files always agree."""

from __future__ import annotations

import re
import unicodedata

from .record import container, extra_field, item_doi, year

STOP = {"a", "an", "the", "on", "in", "of", "for", "and", "to", "with", "from", "by", "at", "is", "are"}
BIB_TYPES = {
    "journalArticle": "article", "magazineArticle": "article", "newspaperArticle": "article",
    "conferencePaper": "inproceedings", "bookSection": "incollection", "book": "book",
    "thesis": "phdthesis", "report": "techreport",
}  # fmt: skip
RIS_TYPES = {
    "journalArticle": "JOUR", "magazineArticle": "MGZN", "newspaperArticle": "NEWS", "conferencePaper": "CPAPER",
    "bookSection": "CHAP", "book": "BOOK", "thesis": "THES", "report": "RPRT", "preprint": "UNPB",
    "dataset": "DATA", "computerProgram": "COMP", "webpage": "ELEC", "blogPost": "BLOG", "patent": "PAT",
}  # fmt: skip
LATEX = {
    "\\": r"\textbackslash{}", "&": r"\&", "%": r"\%", "$": r"\$", "#": r"\#", "_": r"\_",
    "{": r"\{", "}": r"\}", "~": r"\textasciitilde{}", "^": r"\textasciicircum{}",
}  # fmt: skip
MARKUP = {"i": r"\textit", "b": r"\textbf", "sub": r"\textsubscript", "sup": r"\textsuperscript"}
# Capitals a style must not lower: AlphaFold, RNA, SARS-CoV-2, N3, the T in "T cell"
NAME_LIKE = re.compile(r"\w[^\s]*[A-Z]|[A-Z][^\s]*\d|^[B-Z]$")
SKIP_TYPES = {"attachment", "note", "annotation"}


def _latex(text: str) -> str:
    return "".join(LATEX.get(c, c) for c in text)


def _latex_title(text: str) -> str:
    """Escape, keep italics and sub/superscripts, and brace words BibTeX styles would lower-case."""
    out = []
    for piece in re.split(r"(</?(?:i|b|sub|sup)>)", text):
        if tag := re.fullmatch(r"<(/?)(i|b|sub|sup)>", piece):
            out.append("}" if tag.group(1) else MARKUP[tag.group(2)] + "{")
            continue
        for token in re.split(r"(\s+)", piece):
            escaped = _latex(token)
            out.append("{" + escaped + "}" if NAME_LIKE.search(token) else escaped)
    result = "".join(out)
    return (
        result
        if result.count("{") - result.count(r"\{") == result.count("}") - result.count(r"\}")
        else _latex(re.sub(r"</?\w+>", "", text))
    )


def _ascii(text: str) -> str:
    text = text.translate(str.maketrans({"ø": "o", "Ø": "O", "ł": "l", "Ł": "L", "ß": "ss", "æ": "ae", "đ": "d", "ı": "i"}))
    text = unicodedata.normalize("NFKD", text)
    return re.sub(r"[^a-z0-9]", "", text.encode("ascii", "ignore").decode().lower())


def cite_keys(items: list[dict]) -> list[str]:
    """Stable, unique keys. A key set in Zotero wins; else jumper2021highly."""
    keys: list[str] = []
    used: set[str] = set()
    for item in items:
        key = item.get("citationKey") or extra_field(item, "Citation Key")
        if not key:
            creators = item.get("creators") or [{}]
            lead = _ascii(creators[0].get("lastName") or creators[0].get("name") or "")
            title = re.sub(r"<[^>]+>", "", item.get("title") or "")
            word = next((w for w in map(_ascii, re.split(r"[\s–—:/]+", title)) if w and w not in STOP), "")
            doi = _ascii(item_doi(item).split("/")[-1])
            key = f"{lead or 'ref'}{year(item)}{word or doi}"
        base, n = key, 0
        while key.lower() in used:
            n += 1
            key = f"{base}{chr(96 + n)}" if n <= 26 else f"{base}{n}"
        used.add(key.lower())
        keys.append(key)
    return keys


def _bib_name(creator: dict) -> str:
    if name := creator.get("name"):
        return "{" + _latex(name) + "}"
    last, first = creator.get("lastName", ""), creator.get("firstName", "")
    if not first:
        return "{" + _latex(last) + "}"
    if suffix := re.fullmatch(r"(.+), (Jr\.?|Sr\.?|I{2,3}|IV)", first):
        return f"{_latex(last)}, {suffix.group(2)}, {_latex(suffix.group(1))}"
    return f"{_latex(last)}, {_latex(first)}"


def _people(item: dict, *roles: str) -> list[dict]:
    return [c for c in item.get("creators") or [] if c.get("creatorType", "author") in roles]


def _authors(item: dict) -> list[dict]:
    # Programmers, inventors, and presenters are the authors of their item types
    return [c for c in item.get("creators") or [] if c.get("creatorType") not in {"editor", "seriesEditor", "translator", "reviewedAuthor"}]


def bibtex_entry(item: dict, key: str) -> str:
    kind = BIB_TYPES.get(item.get("itemType", ""), "misc")
    place = container(item)
    pages = re.sub(r"\s*[-–—]+\s*", "--", item.get("pages") or "")
    fields: list[tuple[str, str]] = [
        ("title", _latex_title(item.get("title") or "")),
        ("author", " and ".join(map(_bib_name, _authors(item)))),
        ("editor", " and ".join(map(_bib_name, _people(item, "editor")))),
    ]
    if kind == "article":
        fields.append(("journal", _latex(place)))
    elif kind in {"inproceedings", "incollection"}:
        fields += [("booktitle", _latex(place)), ("series", _latex(item.get("series") or ""))]
    elif kind == "phdthesis":
        fields.append(("school", _latex(place)))
    elif kind == "techreport":
        fields.append(("institution", _latex(place)))
    elif item.get("itemType") == "preprint":
        fields.append(("howpublished", _latex(place)))
        if match := re.fullmatch(r"arXiv:\s*(\S+)", item.get("archiveID") or "", re.I):
            fields += [("eprint", match.group(1)), ("archiveprefix", "arXiv")]
    else:
        fields.append(("howpublished", _latex(item.get("repository") or item.get("company") or item.get("websiteTitle") or "")))
    fields += [
        ("year", year(item)),
        ("volume", _latex(item.get("volume") or "")),
        ("number", _latex(item.get("issue") or item.get("reportNumber") or item.get("patentNumber") or "")),
        ("pages", _latex(pages)),
        ("version", _latex(item.get("versionNumber") or "")),
        ("publisher", _latex(item.get("publisher") or "") if kind in {"book", "incollection", "inproceedings"} else ""),
        ("address", _latex(item.get("place") or "")),
        ("isbn", item.get("ISBN") or ""),
        ("issn", item.get("ISSN") or ""),
        ("doi", item_doi(item)),
        ("url", item.get("url") or ""),
    ]
    body = ",\n".join(f"  {name} = {{{value}}}" for name, value in fields if value)
    return f"@{kind}{{{key},\n{body}\n}}\n"


def ris_entry(item: dict, key: str) -> str:
    kind = RIS_TYPES.get(item.get("itemType", ""), "GEN")
    date = re.match(r"(\d{4})(?:-(\d{2}))?(?:-(\d{2}))?", item.get("date") or "")
    first, _, last = re.sub(r"\s*[-–—]+\s*", "-", item.get("pages") or "").partition("-")
    lines: list[tuple[str, str]] = [("TY", kind), ("ID", key), ("TI", re.sub(r"</?(?:i|b|sub|sup)>", "", item.get("title") or ""))]

    def name(c: dict) -> str:
        return c.get("name") or ", ".join(filter(None, [c.get("lastName"), c.get("firstName")]))

    lines += [("AU", name(c)) for c in _authors(item)]
    lines += [("A2" if kind in {"CHAP", "CPAPER", "CONF"} else "ED", name(c)) for c in _people(item, "editor")]
    place = container(item)
    if kind in {"THES", "RPRT", "UNPB"}:
        lines.append(("PB", place))
    elif kind != "BOOK":
        lines += [("T2", place), ("PB", item.get("publisher") or item.get("repository") or item.get("company") or "")]
    else:
        lines.append(("PB", item.get("publisher") or ""))
    lines += [
        ("T3", item.get("series") or ""),
        ("J2", item.get("journalAbbreviation") or ""),
        ("PY", year(item)),
        ("DA", "/".join([*(p or "" for p in date.groups()), ""]) if date else ""),
        ("VL", item.get("volume") or ""),
        ("IS", item.get("issue") or ""),
        ("SP", first),
        ("EP", last),
        ("CY", item.get("place") or ""),
        ("ET", item.get("versionNumber") or ""),
        ("SN", item.get("ISBN") or item.get("ISSN") or ""),
        ("M1", item.get("archiveID") or ""),
        ("LA", item.get("language") or ""),
        ("DO", item_doi(item)),
        ("UR", item.get("url") or ""),
        ("AB", item.get("abstractNote") or ""),
    ]
    body = [f"{tag}  - {' '.join(str(value).split())}" for tag, value in lines if value]
    return "\n".join([*body, "ER  - ", ""])


def bibtex(items: list[dict], keys: list[str] | None = None) -> str:
    return "\n".join(bibtex_entry(i, k) for i, k in zip(items, keys or cite_keys(items)))


def ris(items: list[dict], keys: list[str] | None = None) -> str:
    return "\n".join(ris_entry(i, k) for i, k in zip(items, keys or cite_keys(items)))
