"""Six stateless commands. Each prints one JSON object with facts; deciding what they mean
(same paper? which version? import it?) is left to the agent or person who called."""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import tempfile
import unicodedata
from pathlib import Path

from . import HelperError, __version__
from .cite import bibtex, cite_keys, own_cite_key
from .ids import find_ids
from .metadata import Resolver
from .pdf import arxiv_pdf, arxiv_url, save_arxiv_pdf
from .record import missing_fields, summary
from .web import Unavailable, Web
from .zotero import INBOX, Unfinished, Zotero, find, id_pairs, identifiers, plan_import


def _queries(args) -> list[str]:
    """Arguments, then the lines of -f FILE ("-" reads standard input)."""
    lines = list(args.queries)
    if args.file:
        lines += (sys.stdin.read() if args.file == "-" else Path(args.file).read_text(encoding="utf-8-sig")).splitlines()
    queries = [line.strip() for line in lines if line.strip()]
    if not queries:
        raise HelperError("Give at least one DOI, arXiv id, PMID, or title, or a file with -f.")
    return queries


def doctor(args) -> dict:
    zotero = Zotero()
    return {
        "zotero_version": zotero.version(),
        "items": len(zotero.items()),
        "collections": [t["path"] for t in zotero.targets()[1:]],
        "env": {name: bool(os.environ.get(name)) for name in ("ZOTERO_HELPER_EMAIL", "OPENALEX_API_KEY")},
    }


def find_(args) -> dict:
    items = Zotero().items()
    return {"results": [{"query": q, "matches": find(items, q, args.limit)} for q in _queries(args)]}


def lookup(args) -> dict:
    resolver, results = Resolver(), []
    for query in _queries(args):
        result: dict = {"query": query}
        try:
            if ids := find_ids(query):
                ((kind, value),) = ids.items()
                record = getattr(resolver, f"by_{kind}")(value)
                required, recommended = missing_fields(record["item"])
                result["record"] = {**record, "missing_fields": required + recommended}
            else:
                result["candidates"] = [
                    {"similarity": r["similarity"], "source": r["source"], **summary(r["item"]),
                     **({"published_doi": r["published_doi"]} if r.get("published_doi") else {})}
                    for r in resolver.by_title(query, args.limit)
                ]  # fmt: skip
        except HelperError as error:
            result.update(error=str(error), retry=isinstance(error, Unavailable))
        results.append(result)
        print(f"{len(results)}: {query[:80]}", file=sys.stderr, flush=True)
    items = [r["record"]["item"] for r in results if "record" in r]
    answer: dict = {"results": results}
    if args.output:
        stem = Path(args.output)
        stem.parent.mkdir(parents=True, exist_ok=True)
        texts = {"json": json.dumps(answer, ensure_ascii=False, indent=1) + "\n", "bib": bibtex(items)}
        for suffix, text in texts.items():
            Path(f"{stem}.{suffix}").write_text(text, encoding="utf-8")
        # The files hold everything; keep what the caller reads short
        short = [
            {**r, "record": {**{k: v for k, v in r["record"].items() if k != "item"}, **summary(r["record"]["item"])}}
            if "record" in r
            else r
            for r in results
        ]
        answer = {"results": short, "files": [f"{stem}.{s}" for s in texts]}
    return answer


def _records(path: str) -> list[dict]:
    """The items of a file written by `lookup -o`."""
    try:
        return [r["record"]["item"] for r in json.loads(Path(path).read_text(encoding="utf-8"))["results"] if "record" in r]
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise HelperError(f"{path} is not a file written by `lookup -o`: {error}") from error


def add(args) -> dict:
    zotero, web = Zotero(), Web()
    records = [item for path in args.records for item in _records(path)]
    entries = _list(args.file) if args.file else [{"item": item} for item in records]
    if not entries:
        raise HelperError("Give a lookup file, a list with -f, or both.")
    library = {i["key"]: i["data"] for i in zotero.items()}
    for entry in entries:
        if "item" not in entry:
            if entry.get("id") and not entry.get("key") and not _held(entry["id"], {str(n): i for n, i in enumerate(records)}):
                entry["key"] = _held(entry["id"], library)  # no record, but maybe a PDF for an item that is there
            entry["item"] = _record_for(entry, records, library)
        if entry.get("key") and entry["key"] not in library:
            raise HelperError(f"{entry['key']} is not in My Library")
    target = zotero.target_id(args.collection) if args.collection else None  # a typo must stop it before anything is written
    plan = plan_import([e["item"] or library[e["key"]] for e in entries], [{"key": k, "data": d} for k, d in library.items()])
    paths = zotero.collections() if library else {}
    answer: dict = {"collection": args.collection}
    if not args.collection:
        inbox = zotero.inbox()
        answer = {"collection": inbox["path"] if inbox else INBOX}
        target = inbox["id"] if inbox else None
        if not inbox and any(step["status"] == "would_add" for step in plan):
            answer["creates_collection"] = True
            if not args.dry_run:
                target = zotero.create_inbox()
    outcome: list[dict] = []
    for entry, planned in zip(entries, plan, strict=True):
        step = {"status": "exists", "key": entry["key"]} if entry.get("key") else planned
        row, item = dict(step), entry["item"]
        if step["status"] == "repeated":
            row["key"] = outcome[step["same_as"]]["key"]  # empty when the first one failed
        elif step["status"] == "exists":
            # It may not be where the caller wants it; moving it is their decision
            row["collections"] = [paths[c] for c in library[step["key"]].get("collections", []) if c in paths]
            if args.fill:
                row.update(_fill(zotero, web, entry, step["key"], args))
        elif step["status"] == "would_add" and not args.dry_run:
            row.update(_import(zotero, web, entry, target, args))
        if not args.dry_run:
            print(f"{len(outcome)}: {row['status']} {row['key'] or ''}", file=sys.stderr, flush=True)
        outcome.append({**row, **summary(item or library[step["key"]])})
    return {**answer, "results": outcome}


def _import(zotero: Zotero, web: Web, entry: dict, target: str, args) -> dict:
    """Add one planned item. Problems are returned, so that the items before and after it are still reported."""
    row: dict = {"status": "added", "key": None, "pdf": False}
    content = None
    try:
        if path := _pdf_path(entry):
            content = path.read_bytes(), entry["item"].get("url") or path.name
        elif args.arxiv_pdf and (arxiv := identifiers(entry["item"]).get("arxiv")):
            content = arxiv_pdf(web, arxiv), arxiv_url(arxiv)
    except (HelperError, OSError) as error:
        row["pdf_error"] = str(error)
    try:
        row["key"], problem = zotero.add(entry["item"], target, args.tag, content)
    except HelperError as error:
        return {**row, "status": "unfinished" if isinstance(error, Unfinished) else "failed", "error": str(error)}
    if problem:
        row["pdf_error"] = problem
    row["pdf"] = bool(content and not problem)
    return row


def _fill(zotero: Zotero, web: Web, entry: dict, key: str, args) -> dict:
    """Complete an existing item: only fields that are empty, and a PDF only when it has none."""
    row: dict = {}
    data = zotero.item(key)["data"]
    record = entry["item"] or {}
    if gaps := zotero.gaps(data, record):
        row["fields"] = gaps
        if not args.dry_run:
            try:
                zotero.fill(key, gaps)
            except HelperError as error:
                row["fill_error"] = str(error)
    if zotero.pdfs(key) != ([], []):
        return row
    arxiv = identifiers({**record, **data}).get("arxiv") if args.arxiv_pdf else None
    if not entry.get("pdf") and not arxiv:
        return row
    row["pdf"] = False
    try:
        path = _pdf_path(entry)
        if args.dry_run:
            return {**row, "pdf_from": str(path or arxiv_url(arxiv))}
        with tempfile.TemporaryDirectory() as scratch:
            path = path or save_arxiv_pdf(web, arxiv, Path(scratch))[0]
            name = cite_keys([{**record, **data}])[0]
            zotero.attach(key, path, _file_names(name, 1, set())[0])
        row["pdf"] = True
    except (HelperError, OSError) as error:
        row["pdf_error"] = str(error)
    return row


def _pdf_path(entry: dict) -> Path | None:
    """The PDF named in the list, checked."""
    if not entry.get("pdf"):
        return None
    paths, errors = _given_pdf(entry["pdf"])
    if errors:
        raise HelperError(f"{errors[0]['reason']}: {errors[0]['error']}")
    return paths[0]


def pdf(args) -> dict:
    web, results = Web(), []
    for query in _queries(args):
        result: dict = {"query": query}
        try:
            if not (arxiv := find_ids(query).get("arxiv")):
                raise HelperError("not an arXiv id; only arXiv is supported")
            path, downloaded = save_arxiv_pdf(web, arxiv, Path(args.output))
            result.update(arxiv=arxiv, path=str(path.resolve()), downloaded=downloaded)
        except HelperError as error:
            result.update(error=str(error), retry=isinstance(error, Unavailable))
        results.append(result)
        print(f"{len(results)}: {query[:80]}", file=sys.stderr, flush=True)
    return {"results": results}


def _file_names(cite_key: str, count: int, taken: set[str]) -> list[str]:
    """PDF names from a citation key. Cleaning can make two keys alike, and macOS and Windows
    ignore case, so a number is added until the name is free."""
    stem = "".join(c if c.isalnum() or c in "._-" else "_" for c in cite_key)
    names: list[str] = []
    number = 1
    while len(names) < count:
        name = f"{stem}{f'-{number}' if number > 1 else ''}.pdf"
        number += 1
        folded = unicodedata.normalize("NFC", name).casefold()
        if folded not in taken:
            taken.add(folded)
            names.append(name)
    return names


def _list(path: str) -> list[dict]:
    """Papers in order. Each has a Zotero "key", or an "id" that finds its record in a lookup file, or
    both, which says that this record belongs to that item. "pdf" and "name" are optional."""
    try:
        entries = json.loads(Path(path).read_text(encoding="utf-8-sig"))
        assert isinstance(entries, list) and all(isinstance(e, dict) for e in entries)
    except (OSError, ValueError, AssertionError) as error:
        raise HelperError(f"{path} is not a JSON list of objects: {error}") from error
    for number, entry in enumerate(entries, 1):
        if not (entry.get("key") or entry.get("id")) or set(entry) - {"key", "id", "pdf", "name"}:
            raise HelperError(f"Entry {number} needs key or id, and may have pdf and name: {entry}")
    return entries


def _record_for(entry: dict, records: list[dict], library: dict[str, dict]) -> dict | None:
    """The looked-up record of a list entry; None when an item is given by key and has no record."""
    ids = id_pairs(find_ids(entry["id"]) if entry.get("id") else identifiers(library.get(entry["key"], {})))
    item = next((i for i in records if ids & id_pairs(identifiers(i))), None)
    if not item and not entry.get("key"):
        raise HelperError(f"{entry['id']} is neither in Zotero nor in a lookup file")
    return item


def export(args) -> dict:
    out = Path(args.output)
    archive = out.with_name(out.name + ".zip")
    if out.exists() and (not out.is_dir() or any(out.iterdir())) or args.zip and archive.exists():
        raise HelperError(f"{out} or its .zip already exists. Choose another name.")
    wanted = [{"key": key} for key in dict.fromkeys(args.keys)] + (_list(args.file) if args.file else [])
    if not wanted:
        raise HelperError("Give Zotero item keys, or a list with -f.")
    records = [item for path in args.records for item in _records(path)]
    zotero = Zotero()
    library = {} if all(entry.get("key") for entry in wanted) else {i["key"]: i["data"] for i in zotero.items()}
    # Read everything first, so that a failure leaves no half-written folder
    keys, items, files = [], [], []
    for entry in wanted:
        key = entry.get("key") or _held(entry["id"], library)
        item = zotero.item(key)["data"] if key else _record_for(entry, records, {})
        if entry.get("name") and not own_cite_key(item):  # one name for the file and for \\cite{}
            item = {**item, "citationKey": re.sub(r"[\s{}(),\"#%'=~\\]+", "_", entry["name"]).strip("_")}
        keys.append(key)
        items.append(item)
        files.append(_given_pdf(entry["pdf"]) if entry.get("pdf") else zotero.pdfs(key) if key else ([], []))
    cite = cite_keys(items)
    (out / "pdfs").mkdir(parents=True)
    results, taken = [], set()
    for key, item, cite_key, (sources, errors) in zip(keys, items, cite, files, strict=True):
        names = [f"pdfs/{name}" for name in _file_names(cite_key, len(sources), taken)]
        for source, name in zip(sources, names, strict=True):
            shutil.copyfile(source, out / name)
        required, recommended = missing_fields(item)
        results.append(
            {
                "key": key,
                "cite_key": cite_key,
                "pdfs": names,
                "pdf_errors": errors,
                "missing_fields": required + recommended,
                **summary(item),
            }
        )
    (out / "references.bib").write_text(bibtex(items, cite), encoding="utf-8")
    (out / "manifest.json").write_text(json.dumps({"results": results}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    if args.zip:
        shutil.make_archive(str(out), "zip", root_dir=out.resolve().parent, base_dir=out.name)
    return {"directory": str(out), **({"zip": str(archive)} if args.zip else {}), "results": results}


def _held(query: str, items: dict[str, dict]) -> str | None:
    """The key of the item with this identifier."""
    ids = id_pairs(find_ids(query))
    return next((key for key, data in items.items() if ids & id_pairs(identifiers(data))), None)


def _given_pdf(name: str) -> tuple[list[Path], list[dict]]:
    path = Path(name).expanduser()
    try:
        with path.open("rb") as handle:
            if b"%PDF-" in handle.read(1024):
                return [path], []
        reason, problem = "not_a_pdf", str(path)
    except OSError as error:
        reason, problem = "not_found" if isinstance(error, FileNotFoundError) else "unreadable", str(error)
    return [], [{"attachment": None, "reason": reason, "error": problem}]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="zotero-helper", description=__doc__)
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")

    def command(name, run, text):
        sub = commands.add_parser(name, help=text, description=text)
        sub.set_defaults(run=run)
        return sub

    def queries(sub):
        sub.add_argument("queries", nargs="*", metavar="QUERY", help="DOI, arXiv id, PMID:123, a URL with one of them, or a title")
        sub.add_argument("-f", "--file", help="more queries, one per line; - for standard input")
        sub.add_argument("--limit", type=int, default=5, help="most hits per title (default 5)")

    command("doctor", doctor, "is Zotero reachable, and which collections does it have")
    queries(command("find", find_, "look for papers in Zotero"))
    p = command("lookup", lookup, "get metadata from the DOI registry (ids) or candidates (titles); Zotero not needed")
    queries(p)
    p.add_argument("-o", "--output", metavar="STEM", help="write STEM.json and STEM.bib, and print a summary")
    p = command("add", add, "add looked-up papers to Zotero, and with --fill complete those already there")
    p.add_argument("records", nargs="*", metavar="STEM.json", help="files written by lookup -o")
    p.add_argument("-f", "--file", metavar="LIST.json", help="only these papers, with their PDFs; see docs/guide.md")
    p.add_argument(
        "-c", "--collection", help="for new items: name or path (Parent/Child) of an existing collection; default: Inbox, created if needed"
    )
    p.add_argument("-t", "--tag", action="append", default=[], help="for new items; repeatable; a comma separates tags")
    p.add_argument("--fill", action="store_true", help="existing items: fill empty fields and attach a PDF if there is none")
    p.add_argument("--arxiv-pdf", action="store_true", help="get missing PDFs from arXiv")
    p.add_argument("--dry-run", action="store_true")
    p = command("pdf", pdf, "download PDFs from arXiv")
    p.add_argument("queries", nargs="*", metavar="ID", help="arXiv id or URL")
    p.add_argument("-f", "--file", help="more ids, one per line; - for standard input")
    p.add_argument("-o", "--output", metavar="DIR", required=True, help="files already there are kept")
    p = command("export", export, "write one folder with renamed PDFs, references.bib, and manifest.json")
    p.add_argument("keys", nargs="*", metavar="KEY", help="Zotero item keys")
    p.add_argument("-f", "--file", metavar="LIST.json", help="papers in order, also ones that are not in Zotero; see docs/guide.md")
    p.add_argument(
        "-r", "--records", action="append", default=[], metavar="STEM.json", help="lookup file for papers given by id; repeatable"
    )
    p.add_argument("--zip", action="store_true", help="also write DIR.zip")
    p.add_argument("-o", "--output", metavar="DIR", required=True, help="new or empty directory")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        answer, code = args.run(args), 0
    except (HelperError, OSError) as error:
        answer, code = {"error": str(error)}, 1
    print(json.dumps(answer, ensure_ascii=False, indent=1))
    return code
