"""Resolve a whole paper list before add or export can have side effects."""

from __future__ import annotations

import filecmp
import re
import stat
from collections import defaultdict
from pathlib import Path

from . import HelperError
from .ids import find_ids
from .record import CONTAINER, extra_field, item_arxiv, item_doi

# Two lookups of one paper may differ in their notes, but not in what is cited
CITED = {"itemType", "title", "creators", "date", "volume", "issue", "pages", "versionNumber", *CONTAINER.values()}


class InvalidPlan(HelperError):
    """A complete list of input problems, with one-based row numbers."""

    def __init__(self, problems: list[dict]):
        self.problems = problems
        super().__init__("; ".join(f"Entry {p['row']}: {p['error']}" for p in problems))


def id_pairs(ids: dict[str, str]) -> set[tuple[str, str]]:
    """Identifiers in the one form used to decide whether two papers are the same record."""
    return {(kind, value.casefold()) for kind, value in ids.items()}


def identifiers(data: dict) -> dict[str, str]:
    """DOI, arXiv id, and PMID of an item, wherever Zotero keeps them."""
    found = find_ids(item_doi(data))
    if "arxiv" not in found:
        arxiv = item_arxiv(data) or re.sub(r"\s.*|v\d+$", "", extra_field(data, "arXiv"))
        if arxiv:
            found["arxiv"] = arxiv
    # A field of its own in newer versions of Zotero, a line in Extra before
    if pmid := re.match(r"\d+", data.get("PMID") or extra_field(data, "PMID")):
        found["pmid"] = pmid.group()
    return found


def _index(items: dict) -> dict:
    index = defaultdict(list)
    for key, item in items.items():
        for pair in id_pairs(identifiers(item)):
            index[pair].append(key)
    return index


def _matches(pairs: set, index: dict) -> list:
    return list(dict.fromkeys(key for pair in sorted(pairs) for key in index.get(pair, ())))


def _conflicting(pairs: set) -> bool:
    """Two different values for the same kind of identifier."""
    return len(dict(pairs)) != len(pairs)


def _same_record(items: list[dict]) -> bool:
    """Whether no cited field and no identifier has two different values."""
    values = [{repr(item[field]) for item in items if item.get(field)} for field in CITED]
    return all(len(v) <= 1 for v in values) and not _conflicting(set().union(*(id_pairs(identifiers(item)) for item in items)))


def _resolve(entry: dict, record: dict | None, records: list[dict], library: dict, lookup: dict, held: dict) -> dict:
    """A key can select among copies of a paper, but cannot override a different DOI."""
    key = entry.get("key")
    if key and key not in library:
        return {"reason": "unknown_key", "error": f"{key} is not in My Library"}
    stored = id_pairs(identifiers(library[key])) if key else set()
    query = entry.get("id")
    requested = id_pairs(find_ids(query)) if query else set()
    if query and not requested:
        return {"reason": "unknown_id", "error": f"{query} is neither in Zotero nor in a lookup file"}

    if record is None:
        matches = _matches(requested or stored, lookup)
        if matches:
            found = [records[i] for i in matches]
            record = max(found, key=lambda r: sum(map(bool, r["item"].values())))  # the fullest, or else the first
            if not _same_record([r["item"] for r in found]):
                return {"reason": "conflict", "error": f"Several lookup records match {query or key}", "records": matches}
    pairs = requested | (id_pairs(identifiers(record["item"])) if record else set())
    candidates = _matches(pairs, held)
    if not key and len(candidates) > 1:
        if any(set(candidates) <= set(held.get(pair, ())) for pair in pairs):
            # Copies of one paper. Which one is meant is not ours to say, so this paper is left alone.
            return {"key": None, "copies": candidates, "record": record, "ids": pairs, "name": entry.get("name")}
        return {
            "reason": "conflict",
            "keys": candidates,
            "id": query,
            "error": f"The identifiers of {query or sorted(pairs)} belong to different Zotero items",
        }
    if not key and candidates:
        key = candidates[0]
        stored = id_pairs(identifiers(library[key]))
    if _conflicting(pairs | stored) or any(key not in held[pair] for pair in pairs if pair in held):
        return {
            "reason": "conflict",
            "keys": candidates,
            "key": key,
            "id": query,
            "error": f"Conflicting identifiers or ambiguous Zotero items for {query or key or sorted(pairs)}",
        }
    if not key and not record:
        return {"reason": "unknown_id", "error": f"{query} is neither in Zotero nor in a lookup file"}
    return {"key": key, "record": record, "ids": pairs | stored, "name": entry.get("name")}


def _local_pdf(name: str) -> Path:
    path = Path(name).expanduser()
    if not stat.S_ISREG(path.stat().st_mode):
        raise OSError(f"{path} is not a regular file")
    with path.open("rb") as handle:
        header = handle.read(1024)
    if b"%PDF-" not in header or header.lstrip().lower().startswith((b"<!doctype html", b"<html")):
        raise ValueError(f"{path} is not a PDF")
    return path


def _merge(first: dict, later: dict) -> str | None:
    """Keep the first occurrence, including a single file supplied on any row."""
    if _conflicting(first["ids"] | later["ids"]):
        return "Conflicting identifiers for repeated paper"
    a, b = first["pdf"], later["pdf"]
    if a and b and a != b and not filecmp.cmp(a, b, shallow=False):
        return "Different PDFs supplied for one paper"
    first["ids"].update(later["ids"])
    for field in ("key", "record", "pdf", "name"):
        first[field] = first[field] or later[field]
    if first["key"]:
        first.pop("copies", None)  # a later row says which copy is meant
    return None


def prepare(entries: list[dict] | None, records: list[dict], library: dict[str, dict]) -> list[dict]:
    """Plan explicit list rows or, without a list, all records in lookup order."""
    held = _index(library)
    lookup = _index({i: r["item"] for i, r in enumerate(records)}) if entries is not None else {}
    rows = entries if entries is not None else [{} for _ in records]
    problems: list[dict] = []
    steps: list[dict] = [{} for _ in rows]  # Preserve original row numbers even after an error.
    first: dict[tuple[str, str], int] = {}
    for pos, entry in enumerate(rows):
        row = pos + 1
        if entries is not None and (
            not isinstance(entry, dict)
            or not (entry.get("key") or entry.get("id"))
            or set(entry) - {"id", "key", "name", "pdf"}
            or not all(isinstance(v, str) and v.strip() for v in entry.values())
        ):
            problems.append(
                {"row": row, "reason": "invalid_entry", "error": "Entry needs key or id, and may have pdf and name, all nonempty strings"}
            )
            continue
        step = _resolve(entry, records[pos] if entries is None else None, records, library, lookup, held)
        if "error" in step:
            problems.append({"row": row, **step})
        try:
            step["pdf"] = _local_pdf(entry["pdf"]) if "pdf" in entry else None
        except (ValueError, OSError, RuntimeError) as exc:
            reason = "not_found" if isinstance(exc, FileNotFoundError) else "not_a_pdf" if isinstance(exc, ValueError) else "unreadable"
            problems.append({"row": row, "reason": reason, "path": entry["pdf"], "error": str(exc)})
            step["pdf"] = None
        if "error" in step:
            continue
        aliases = step["ids"] | ({("key", step["key"])} if step["key"] else set())
        previous = sorted({first[a] for a in aliases if a in first})
        if previous:
            prior = previous[0]
            try:
                error = "Identifiers match separate earlier papers" if len(previous) > 1 else _merge(steps[prior], step)
            except OSError as exc:
                error = str(exc)
            if error:
                keys = [k for k in dict.fromkeys([*(steps[p]["key"] for p in previous), step["key"]]) if k]
                problems.append({"row": row, "reason": "conflict", "rows": [p + 1 for p in previous], "keys": keys, "error": error})
                continue
            copies = [steps[prior]["key"], step["key"]]
            step = {"same_as": prior, **({"keys": copies} if all(copies) and copies[0] != copies[1] else {})}
        for alias in aliases:
            first[alias] = previous[0] if previous else pos
        steps[pos] = step
    if problems:
        raise InvalidPlan(problems)
    return steps
