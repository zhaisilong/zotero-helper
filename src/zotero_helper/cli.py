"""Five stateless commands. Each prints one JSON object with facts; deciding what they mean
(same paper? which version? import it?) is left to the agent or person who called."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from pathlib import Path

from . import HelperError, __version__
from .cite import bibtex, cite_keys, ris
from .ids import find_ids
from .metadata import Resolver
from .record import missing_fields, summary
from .web import Unavailable
from .zotero import Zotero, find, identifiers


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
        texts = {"json": json.dumps(answer, ensure_ascii=False, indent=1) + "\n", "bib": bibtex(items), "ris": ris(items)}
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


def add(args) -> dict:
    try:
        results = json.loads(Path(args.records).read_text(encoding="utf-8"))["results"]
        items = [r["record"]["item"] for r in results if "record" in r]
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise HelperError(f"{args.records} is not a file written by `lookup -o`: {error}") from error
    zotero = Zotero()
    library = zotero.items()
    target = zotero.target_id(args.collection)
    known = {i["key"] for i in library}
    held = {pair: i["key"] for i in library for pair in identifiers(i["data"]).items()}
    outcome = []
    for item in items:
        ids = identifiers(item)
        existing = next((held[pair] for pair in ids.items() if pair in held), None)
        if existing:
            status, key = "exists", existing
        elif args.dry_run:
            status, key = "would_add", None
        else:
            key = zotero.add(item, target, args.tag, known)
            status = "added"
            known.add(key)
            held.update({pair: key for pair in ids.items()})
        outcome.append({"status": status, "key": key, **summary(item)})
    return {"collection": args.collection or "", "results": outcome}


def export(args) -> dict:
    out = Path(args.output)
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        raise HelperError(f"{out} already exists and is not empty. Choose another directory.")
    zotero = Zotero()
    zotero_keys = list(dict.fromkeys(args.keys))
    items = [zotero.item(key)["data"] for key in zotero_keys]
    cite = cite_keys(items)
    (out / "pdfs").mkdir(parents=True)
    results = []
    for zotero_key, item, cite_key in zip(zotero_keys, items, cite):
        names = []
        for number, source in enumerate(zotero.pdfs(zotero_key), 1):
            safe = "".join(c if c.isalnum() or c in "._-" else "_" for c in cite_key)
            names.append(f"pdfs/{safe}{f'-{number}' if number > 1 else ''}.pdf")
            shutil.copyfile(source, out / names[-1])
        required, recommended = missing_fields(item)
        results.append({"key": zotero_key, "cite_key": cite_key, "pdfs": names, "missing_fields": required + recommended, **summary(item)})
    (out / "references.bib").write_text(bibtex(items, cite), encoding="utf-8")
    (out / "references.ris").write_text(ris(items, cite), encoding="utf-8")
    answer = {"directory": str(out), "results": results}
    (out / "manifest.json").write_text(json.dumps(answer, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return answer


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
    p.add_argument("-o", "--output", metavar="STEM", help="write STEM.json, STEM.bib, and STEM.ris, and print a summary")
    p = command("add", add, "add the records of a lookup file to Zotero; identifiers already there are not added again")
    p.add_argument("records", metavar="STEM.json")
    p.add_argument("-c", "--collection", help="name or path (Parent/Child) of an existing collection")
    p.add_argument("-t", "--tag", action="append", default=[], help="repeatable")
    p.add_argument("--dry-run", action="store_true")
    p = command("export", export, "write references.bib, references.ris, pdfs/, and manifest.json for Zotero items")
    p.add_argument("keys", nargs="+", metavar="KEY", help="Zotero item keys")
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
