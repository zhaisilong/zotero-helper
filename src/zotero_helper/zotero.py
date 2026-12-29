"""Talk to the running Zotero desktop app.

Reads use the local API (Zotero 7+, must be switched on in settings). Writes use the endpoint
Zotero offers its browser connector: it needs no key and exists in every supported version,
while the local API only accepts writes from Zotero 10 on.
"""

from __future__ import annotations

import os
import re
import secrets
from pathlib import Path
from urllib.parse import unquote, urlsplit
from urllib.request import url2pathname

import requests

from . import HelperError, __version__
from .cite import SKIP_TYPES
from .ids import closeness, find_ids, norm, similarity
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

    def pdfs(self, key: str) -> list[Path]:
        """Local PDF files attached to an item; files not on this disk are left out."""
        paths = []
        for child in self._api(f"/items/{key}/children"):
            data = child["data"]
            if data.get("contentType") != "application/pdf" or data.get("linkMode") == "linked_url":
                continue
            try:
                url = self._request("GET", f"/api/users/0/items/{child['key']}/file/view/url").text.strip()
            except HelperError:
                continue
            path = Path(url2pathname(unquote(urlsplit(url).path)) if os.name == "nt" else unquote(urlsplit(url).path))
            if path.is_file():
                paths.append(path)
        return paths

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

    def add(self, item: dict, target: str, tags: list[str], known: set[str]) -> str:
        """Save one item and return its new key."""
        session = secrets.token_hex(8)
        payload = {**item, "id": session, "tags": [], "attachments": [], "notes": []}
        self._request("POST", "/connector/saveItems", json={"sessionID": session, "uri": item.get("url", ""), "items": [payload]})
        # Zotero saves to whatever is selected in its window; move the item to the asked place
        self._request("POST", "/connector/updateSession", json={"sessionID": session, "target": target, "tags": tags})
        wanted = norm(item.get("title"))
        for params in ({"sort": "dateAdded", "direction": "desc", "limit": 20}, {}):
            for saved in self.items(**params):
                if saved["key"] not in known and norm(saved["data"].get("title")) == wanted:
                    return saved["key"]
        raise HelperError(
            f"Zotero accepted “{item.get('title')}” but it does not show up in My Library. Check Zotero before importing again."
        )


def find(items: list[dict], query: str, limit: int = 5) -> list[dict]:
    """Items carrying the identifier in the query, or else those with the most similar titles."""
    ids = find_ids(query)
    if ids:
        ((kind, value),) = ids.items()
        hits = [(kind, None, i) for i in items if identifiers(i["data"]).get(kind, "").lower() == value.lower()]
    else:
        scored = sorted(((closeness(query, i["data"].get("title")), i) for i in items), key=lambda x: -x[0])[:limit]
        hits = [("title", similarity(query, i["data"].get("title")), i) for s, i in scored if s >= MIN_SIMILARITY]
    return [
        {"key": i["key"], "matched_on": how, **({"similarity": s} if s is not None else {}), **summary(i["data"])} for how, s, i in hits
    ]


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
