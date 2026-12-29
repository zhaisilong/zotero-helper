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
import shutil
import subprocess
from pathlib import Path
from urllib.parse import unquote, urlsplit
from urllib.request import url2pathname

import requests

from . import HelperError, __version__
from .cite import SKIP_TYPES
from .ids import closeness, find_ids, norm, similarity
from .record import extra_field, item_arxiv, item_doi, summary

DEFAULT_URL = "http://127.0.0.1:23119"
ENABLE_API = (
    "Zotero's local API is off. Turn on Settings > Advanced > “Allow other applications on this computer to communicate with Zotero”."
)
INBOX = "Inbox"
MIN_SIMILARITY = 0.7  # in a library of 2,365 items, unrelated titles reached 0.63 and the right ones began at 0.91


class Unfinished(HelperError):
    """The item was saved, but a later step failed. It is in Zotero without its collection or tags."""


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

    def main_pdf(self, key: str) -> tuple[Path | None, dict | None, list[str]]:
        """(the paper's PDF, why it could not be read, names of the other PDFs).

        Supplements are set aside by name. Of the rest, it is the one Zotero opens for the item.
        """
        item = self.item(key)
        found = [
            c for c in self._api(f"/items/{key}/children")
            if c["data"].get("contentType") == "application/pdf" and c["data"].get("linkMode") != "linked_url"
        ]  # fmt: skip
        papers = [c for c in found if not is_supplement(_file_name(c), item["data"].get("title"))]
        opened = ((item.get("links") or {}).get("attachment") or {}).get("href", "").rsplit("/", 1)[-1]
        chosen = min(papers, key=lambda c: (c["key"] != opened, c["data"].get("dateAdded", "")), default=None)
        others = [_file_name(c) for c in found if c is not chosen]
        if not chosen:
            return None, None, others
        try:
            url = self._request("GET", f"/api/users/0/items/{chosen['key']}/file/view/url").text.strip()
        except HelperError as error:
            return None, {"attachment": chosen["key"], "reason": "unreadable", "error": str(error)}, others
        path = Path(url2pathname(urlsplit(url).path) if os.name == "nt" else unquote(urlsplit(url).path))
        if not path.is_file():
            return None, {"attachment": chosen["key"], "reason": "not_on_this_computer", "error": str(path)}, others
        return path, None, others

    def collections(self) -> dict[str, str]:
        """Collection key -> path."""
        found = {c["key"]: c["data"] for c in self._api("/collections")}

        def path(key: str) -> str:
            data = found[key]
            parent = data.get("parentCollection")
            return f"{path(parent)}/{data['name']}" if parent in found else data["name"]

        return {key: path(key) for key in found}

    def gaps(self, data: dict, record: dict) -> dict:
        """Fields that are empty in this item, exist for its type, and have a value in the record."""
        if not hasattr(self, "_fields"):
            self._fields: dict[str, set[str]] = {}
        kind = data["itemType"]
        if kind not in self._fields:
            answer = self._request("GET", "/api/itemTypeFields", params={"itemType": kind}).json()
            self._fields[kind] = {f["field"] for f in answer} | {"creators"}
        return {f: v for f, v in record.items() if v and not data.get(f) and f in self._fields[kind] - {"extra"}}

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

    def inbox(self) -> dict | None:
        """The top-level collection for papers without a stated place, however its name is capitalized."""
        return next((t for t in self.targets()[1:] if t["path"].casefold() == INBOX.casefold()), None)

    def create_inbox(self) -> str:
        try:
            zotero_cli("collections", "create", INBOX)
        except HelperError as error:
            raise HelperError(f"Create a collection named {INBOX} in Zotero, or name one with -c. Creating it failed: {error}") from error
        if not (inbox := self.inbox()):
            raise HelperError(f"Create a collection named {INBOX} in Zotero, or name one with -c.")
        return inbox["id"]

    def target_id(self, collection: str) -> str:
        targets = self.targets()
        named = [t for t in targets[1:] if collection in (t["path"], t["name"])]
        exact = [t for t in named if t["path"] == collection]
        if len(exact or named) == 1:
            return (exact or named)[0]["id"]
        if named:
            raise HelperError(f"Several collections are named {collection!r}; use a path: " + ", ".join(t["path"] for t in named))
        raise HelperError(f"No collection {collection!r} in My Library. Create it in Zotero first.")

    def add(self, item: dict, target: str, tags: list[str], pdf: tuple[bytes, str] | None = None) -> tuple[str, str]:
        """Save one item, with a PDF given as (content, URL). Returns (key, why the PDF was not attached)."""
        session = secrets.token_hex(8)
        payload = {**item, "id": session, "tags": [], "attachments": [], "notes": []}
        self._request("POST", "/connector/saveItems", json={"sessionID": session, "uri": item.get("url", ""), "items": [payload]})
        # Zotero does not return the new key, and titles are not unique. Mark this one item with a
        # tag, look it up by that tag, and set the real tags, which replaces the mark.
        # Zotero also saves to whatever is selected in its window, so this names the target as well.
        mark = f"zotero-helper-{session}"
        try:
            self._update(session, target, [*tags, mark])
            saved = self.items(tag=mark)
            self._update(session, target, tags)
        except HelperError as error:
            raise Unfinished(f"saved in Zotero, but maybe not in the asked collection or with the asked tags: {error}") from error
        if len(saved) != 1:
            raise Unfinished("Zotero accepted the item, but it does not show up in My Library")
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
        title = "Preprint PDF" if "arxiv.org/" in url else "Full Text PDF"
        metadata = {"sessionID": session, "parentItemID": session, "title": title, "url": url}
        response = self._request(
            "POST", "/connector/saveAttachment", data=content,
            headers={"Content-Type": "application/pdf", "X-Metadata": json.dumps(metadata)},
        )  # fmt: skip
        if response.status_code != 201:
            raise HelperError(f"Zotero did not store the PDF: {response.text[:200]}")

    def fill(self, key: str, fields: dict) -> None:
        """Set fields of an existing item. The caller passes empty ones only."""
        arguments = [part for f, v in fields.items() if f != "creators" for part in ("--field", f"{f}={v}")]
        if "creators" in fields:
            arguments += ["--creators", json.dumps(fields["creators"], ensure_ascii=False)]
        zotero_cli("edit", key, *arguments)
        after = self.item(key)["data"]
        if empty := [f for f in fields if not after.get(f)]:
            raise HelperError(f"still empty after writing: {', '.join(empty)}")

    def attach(self, key: str, path: Path, name: str) -> None:
        """Attach a PDF to an existing item."""
        zotero_cli("attach", key, "--file", str(path), "--filename", name)
        if self.main_pdf(key)[:2] == (None, None):
            raise HelperError("no PDF on the item after attaching it")


# How publishers and authors name supporting information: ja5c22620_si_001, advs73503-sup-0001-suppmat,
# 41586_2021_3819_MOESM1_ESM, anie202213362-s1-afranking_supporting_information, AlphaFold2-supplementary
SUPPLEMENT = re.compile(
    r"(?<![a-z])(?:si|esi|(?:mo)?esm|sup(?=[\W_]*\d)|suppl?|supps|suppmat|supplement(?:s|al|ary)?|supporting[\W_]*info[a-z]*)\d*(?![a-z])",
    re.I,
)


def is_supplement(name: str, title: str | None) -> bool:
    """Whether a file is named like supporting information, and not after the paper itself."""
    start = norm(title)[:20]
    return bool(SUPPLEMENT.search(name)) and not (start and start in norm(name))


def _file_name(attachment: dict) -> str:
    return attachment["data"].get("filename") or attachment["data"].get("title") or attachment["key"]


def zotero_cli(*arguments: str) -> None:
    """Existing items are changed through zotero-mcp's command line, which the user has already
    given permission to write. It says what went wrong; the caller checks that the change is there."""
    tool = shutil.which("zotero-cli")
    if not tool:
        raise HelperError("changing existing items needs zotero-cli, which comes with zotero-mcp; see docs/installations.md")
    try:
        done = subprocess.run(
            [tool, "--json", *arguments], capture_output=True, text=True, timeout=300, env={**os.environ, "ZOTERO_LOCAL": "true"}
        )
        answer = json.loads(done.stdout)
    except (OSError, subprocess.TimeoutExpired, ValueError) as error:
        raise HelperError(f"zotero-cli {arguments[0]} gave no usable answer: {type(error).__name__}") from error
    if not answer.get("ok"):
        raise HelperError(f"zotero-cli: {(answer.get('error') or {}).get('message', 'failed')}")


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

    `would_add`; `exists`, with its key; `conflict`, when the identifiers of one item belong to
    different items in the library; or `repeated`, where `same_as` is the position of the first
    item with the same identifier. Preview and import both follow this plan.
    """
    held: dict[tuple[str, str], list[str]] = {}
    for entry in library:
        for pair in id_pairs(identifiers(entry["data"])):
            held.setdefault(pair, []).append(entry["key"])
    planned: dict[tuple[str, str], int] = {}
    steps: list[dict] = []
    for position, item in enumerate(items):
        pairs = sorted(id_pairs(identifiers(item)))
        hits = [held[p] for p in pairs if p in held]
        keys = list(dict.fromkeys(key for hit in hits for key in hit))
        first = next((planned[p] for p in pairs if p in planned), None)
        if hits:
            common = [key for key in keys if all(key in hit for hit in hits)]
            step: dict = {"status": "exists", "key": common[0]} if common else {"status": "conflict", "key": None}
            steps.append({**step, "keys": keys} if len(keys) > 1 else step)
        elif first is not None:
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
        arxiv = item_arxiv(data) or re.sub(r"\s.*|v\d+$", "", extra_field(data, "arXiv"))
        if arxiv:
            found["arxiv"] = arxiv
    if pmid := extra_field(data, "PMID"):
        found["pmid"] = pmid
    return found
