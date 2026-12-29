"""A small stand-in for the Zotero app, following server_connector.js and server_localAPI.js."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit


class FakeZotero:
    def __init__(self):
        self.items: dict[str, dict] = {}
        self.children: dict[str, list[dict]] = {}
        self.files: dict[str, str] = {}
        self.sessions: dict[str, list[str]] = {}
        self.attached: dict[str, bytes] = {}
        self.before_reply = lambda: None  # what somebody else does right after an item is saved
        self.stores_files = True
        self.cannot_file = False
        self.api_enabled = True
        self.targets = [
            {"id": "L1", "name": "My Library", "level": 0},
            {"id": "C1", "name": "Projects", "level": 1},
            {"id": "C2", "name": "Reading", "level": 2},
            {"id": "C3", "name": "Reading", "level": 1},
            {"id": "C4", "name": "Inbox", "level": 1},
            {"id": "L2", "name": "Lab group", "level": 0},
            {"id": "C9", "name": "Shared", "level": 1},
        ]
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def reply(self, status, body=b"", kind="application/json"):
                body = body if isinstance(body, bytes) else json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Type", kind)
                self.send_header("X-Zotero-Version", "9.0.6")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                url = urlsplit(self.path)
                query = {k: v[0] for k, v in parse_qs(url.query).items()}
                if url.path == "/connector/ping":
                    return self.reply(200, b"Zotero is running", "text/html")
                if not fake.api_enabled:
                    return self.reply(403, b"Local API is not enabled", "text/plain")
                if url.path == "/api/itemTypeFields":
                    fields = {"document": ["title", "date", "url", "abstractNote"]}.get(
                        query["itemType"], ["title", "date", "url", "DOI", "volume", "pages"]
                    )
                    return self.reply(200, [{"field": f, "localized": f} for f in fields])
                if url.path == "/api/users/0/collections":  # here a collection's key is its target id
                    paths = {"C1": ("Projects", False), "C2": ("Reading", "C1"), "C3": ("Reading", False)}
                    return self.reply(200, [{"key": k, "data": {"name": n, "parentCollection": p}} for k, (n, p) in paths.items()])
                parts = url.path.removeprefix("/api/users/0/items/").split("/")
                if parts == ["top"]:
                    items = [i for i in fake.items.values() if query.get("tag") in (None, *(t["tag"] for t in i["data"].get("tags", [])))]
                    return self.reply(200, items)
                if parts[0] in fake.items and parts[1:] == ["children"]:
                    return self.reply(200, fake.children.get(parts[0], []))
                if parts[0] in fake.items:
                    pdfs = [c["key"] for c in fake.children.get(parts[0], [])]  # Zotero opens the oldest PDF
                    links = {"attachment": {"href": f"http://localhost/api/users/0/items/{pdfs[0]}"}} if pdfs else {}
                    return self.reply(200, {**fake.items[parts[0]], "links": links})
                if parts[1:] == ["file", "view", "url"] and parts[0] in fake.files:
                    return self.reply(200, fake.files[parts[0]].encode(), "text/plain")
                return self.reply(404, b"Not found", "text/plain")

            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                if self.path == "/connector/saveAttachment":
                    metadata = json.loads(self.headers["X-Metadata"])
                    if metadata["sessionID"] not in fake.sessions or not metadata["url"]:
                        return self.reply(400, {"error": "SESSION_NOT_FOUND"})
                    if not fake.stores_files:
                        return self.reply(200, b"Library files are not editable.", "text/plain")
                    fake.attached[fake.sessions[metadata["parentItemID"]][0]] = body
                    return self.reply(201)
                data = json.loads(body)
                if self.path == "/connector/getSelectedCollection":
                    return self.reply(200, {"targets": fake.targets})
                if self.path == "/connector/saveItems":
                    if data["sessionID"] in fake.sessions:
                        return self.reply(409, {"error": "SESSION_EXISTS"})
                    keys = []
                    for item in data["items"]:
                        key = f"NEW{len(fake.items):05d}"
                        drop = {"id", "attachments", "notes"}
                        fake.put(key, **{k: v for k, v in item.items() if k not in drop}, collections=["selected"])
                        keys.append(key)
                    fake.sessions[data["sessionID"]] = keys
                    fake.before_reply()
                    return self.reply(201)
                if self.path == "/connector/updateSession" and fake.cannot_file:
                    return self.reply(503, {"error": "simulated outage"})
                if self.path == "/connector/updateSession":
                    tags = [{"tag": t} for t in data["tags"].split(",") if t]  # Zotero 7 fails on a list
                    for key in fake.sessions[data["sessionID"]]:
                        fake.items[key]["data"].update(collections=[data["target"]], tags=tags)
                    return self.reply(200, {})
                return self.reply(404)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def put(self, key, **data):
        self.items[key] = {"key": key, "data": {"key": key, "itemType": "journalArticle", **data}}

    def attach(self, parent, key, path, **data):
        child = {"itemType": "attachment", "contentType": "application/pdf", "linkMode": "imported_file", "filename": path.name, **data}
        self.children.setdefault(parent, []).append({"key": key, "data": child})
        self.files[key] = path.as_uri()
