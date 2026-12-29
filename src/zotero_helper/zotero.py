"""Talk to the running Zotero desktop app.

Reads use the local API (Zotero 7+, must be switched on in settings). Writes use the endpoint
Zotero offers its browser connector: it needs no key and exists in every supported version,
while the local API only accepts writes from Zotero 10 on.
"""

from __future__ import annotations

import json
import os
import re
import secrets
from pathlib import Path
from urllib.parse import unquote, urlsplit
from urllib.request import url2pathname

import requests

from . import HelperError, __version__
from .cite import SKIP_TYPES
from .ids import closeness, find_ids, similarity
from .record import extra_field, item_doi, summary

DEFAULT_URL = "http://127.0.0.1:23119"
ENABLE_API = (
    "Zotero's local API is off. Turn on Settings > Advanced > “Allow other applications on this computer to communicate with Zotero”."
)
MIN_SIMILARITY = 0.5  # below this a title hit is noise


class Zotero:
    def __init__(self, url: str | None = None):
        self.url = (url or os.environ.get("ZOTERO_URL") or DEFAULT_URL).rstrip("/")
        self.session = requests.Session()
        self.session.trust_env = False  # a system proxy must not see localhost traffic
        self.session.headers["User-Agent"] = f"zotero-helper/{__version__}"

    def _request(self, method: str, path: str, **kwargs) -> requests.Response:
        try:
            response = self.session.request(method, self.url + path, timeout=120, **kwargs)
        except requests.ConnectionError as error:
            raise HelperError(f"Zotero is not reachable at {self.url}. Start the Zotero app and try again.") from error
        except requests.RequestException as error:
            raise HelperError(f"Zotero did not answer {path}: {type(error).__name__}") from error
        if response.status_code == 403 and path.startswith("/api/"):
            raise HelperError(ENABLE_API)
        if not response.ok:
            raise HelperError(f"Zotero answered HTTP {response.status_code} to {path}: {response.text[:200]}")
        return response

    def _api(self, path: str, **params):
        return self._request("GET", f"/api/users/0{path}", params=params).json()

    # -- Reading -----------------------------------------------------------

    def version(self) -> str:
        return self._request("GET", "/connector/ping").headers.get("X-Zotero-Version", "unknown")

    def items(self, **params) -> list[dict]:
        """Top-level bibliographic items of My Library, without the trash."""
        return [i for i in self._api("/items/top", **params) if i["data"].get("itemType") not in SKIP_TYPES]

    def item(self, key: str) -> dict:
        return self._api(f"/items/{key}")

    def pdfs(self, key: str) -> tuple[list[Path], list[dict]]:
        """(readable PDF files, PDF attachments that could not be read and why)."""
        paths, errors = [], []
        for child in self._api(f"/items/{key}/children"):
            data = child["data"]
            if data.get("contentType") != "application/pdf" or data.get("linkMode") == "linked_url":
                continue
            try:
                url = self._request("GET", f"/api/users/0/items/{child['key']}/file/view/url").text.strip()
            except HelperError as error:
                errors.append({"attachment": child["key"], "reason": "unreadable", "error": str(error)})
                continue
            path = Path(url2pathname(urlsplit(url).path) if os.name == "nt" else unquote(urlsplit(url).path))
            if path.is_file():
                paths.append(path)
            else:
                errors.append({"attachment": child["key"], "reason": "not_on_this_computer", "error": str(path)})
        return paths, errors

    # -- Writing -----------------------------------------------------------

    def targets(self) -> list[dict]:
        """My Library and its collections, as {id, name, path}."""
        targets = self._request("POST", "/connector/getSelectedCollection", json={}).json().get("targets", [])
        result: list[dict] = []
        trail: list[str] = []
        for target in targets:
            if target["level"] == 0:
                if result:
                    break  # group libraries follow My Library
                result.append({"id": target["id"], "name": target["name"], "path": ""})
                continue
            trail = trail[: target["level"] - 1] + [target["name"]]
            result.append({"id": target["id"], "name": target["name"], "path": "/".join(trail)})
        if not result:
            raise HelperError("Zotero reported no writable library.")
        return result

    def target_id(self, collection: str | None) -> str:
        targets = self.targets()
        if not collection:
            return targets[0]["id"]
        named = [t for t in targets[1:] if collection in (t["path"], t["name"])]
        exact = [t for t in named if t["path"] == collection]
        if len(exact or named) == 1:
            return (exact or named)[0]["id"]
        if named:
            raise HelperError(f"Several collections are named {collection!r}; use a path: " + ", ".join(t["path"] for t in named))
        raise HelperError(
            f"No collection {collection!r} in My Library. Create it in Zotero first; collections cannot be created from here."
        )

    def add(self, item: dict, target: str, tags: list[str], pdf: tuple[bytes, str] | None = None) -> tuple[str, str]:
        """Save one item, with a PDF given as (content, URL). Returns (key, why the PDF was not attached)."""
        session = secrets.token_hex(8)
        payload = {**item, "id": session, "tags": [], "attachments": [], "notes": []}
        self._request("POST", "/connector/saveItems", json={"sessionID": session, "uri": item.get("url", ""), "items": [payload]})
        # Zotero does not return the new key, and titles are not unique. Mark this one item with a
        # tag, look it up by that tag, and set the real tags, which replaces the mark.
        # Zotero also saves to whatever is selected in its window, so this names the target as well.
        mark = f"zotero-helper-{session}"
        self._update(session, target, [*tags, mark])
        saved = self.items(tag=mark)
        self._update(session, target, tags)
        if len(saved) != 1:
            raise HelperError(
                f"Zotero accepted “{item.get('title')}” but it does not show up in My Library. Check Zotero before importing again."
            )
        problem = ""
        if pdf:
            try:
                self._attach(session, *pdf)
            except HelperError as error:
                problem = str(error)
        return saved[0]["key"], problem

    def _update(self, session: str, target: str, tags: list[str]) -> None:
        # Zotero 7 accepts only a string here; later versions take both
        self._request("POST", "/connector/updateSession", json={"sessionID": session, "target": target, "tags": ",".join(tags)})

    def _attach(self, session: str, content: bytes, url: str) -> None:
        metadata = {"sessionID": session, "parentItemID": session, "title": "Preprint PDF", "url": url}
        response = self._request(
            "POST", "/connector/saveAttachment", data=content,
            headers={"Content-Type": "application/pdf", "X-Metadata": json.dumps(metadata)},
        )  # fmt: skip
        if response.status_code != 201:
            raise HelperError(f"Zotero did not store the PDF: {response.text[:200]}")


def find(items: list[dict], query: str, limit: int = 5) -> list[dict]:
    """Items carrying the identifier in the query, or else those with the most similar titles."""
    if ids := find_ids(query):
        (kind,) = ids
        hits = [(kind, None, i) for i in items if id_pairs(ids) <= id_pairs(identifiers(i["data"]))]
    else:
        scored = sorted(((closeness(query, i["data"].get("title")), i) for i in items), key=lambda x: -x[0])[:limit]
        hits = [("title", similarity(query, i["data"].get("title")), i) for s, i in scored if s >= MIN_SIMILARITY]
    return [
        {"key": i["key"], "matched_on": how, **({"similarity": s} if s is not None else {}), **summary(i["data"])} for how, s, i in hits
    ]


def plan_import(items: list[dict], library: list[dict]) -> list[dict]:
    """What adding these items would do, without doing it: one step per item, in order.

    `would_add`, `exists` (with the key in the library), or `repeated` (`same_as` is the position
    of the first item with the same identifier). Preview and import both follow this plan.
    """
    held = {pair: i["key"] for i in reversed(library) for pair in id_pairs(identifiers(i["data"]))}
    planned: dict[tuple[str, str], int] = {}
    steps = []
    for position, item in enumerate(items):
        pairs = sorted(id_pairs(identifiers(item)))
        if key := next((held[p] for p in pairs if p in held), None):
            steps.append({"status": "exists", "key": key})
        elif (first := next((planned[p] for p in pairs if p in planned), None)) is not None:
            steps.append({"status": "repeated", "key": None, "same_as": first})
        else:
            steps.append({"status": "would_add", "key": None})
            planned.update(dict.fromkeys(pairs, position))
    return steps


def id_pairs(ids: dict[str, str]) -> set[tuple[str, str]]:
    """Identifiers in the one form used to decide whether two papers are the same record."""
    return {(kind, value.casefold()) for kind, value in ids.items()}


def identifiers(data: dict) -> dict[str, str]:
    """DOI, arXiv id, and PMID of an item, wherever Zotero keeps them."""
    found = find_ids(item_doi(data))
    if "arxiv" not in found:
        arxiv = find_ids(" ".join([data.get("archiveID") or "", data.get("url") or ""])).get("arxiv")
        arxiv = arxiv or re.sub(r"\s.*|v\d+$", "", extra_field(data, "arXiv"))
        if arxiv:
            found["arxiv"] = arxiv
    if pmid := extra_field(data, "PMID"):
        found["pmid"] = pmid
    return found
