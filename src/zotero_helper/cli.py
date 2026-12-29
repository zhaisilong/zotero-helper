"""Six stateless commands. Each prints one JSON object with facts; deciding what they mean
(same paper? which version? import it?) is left to the agent or person who called."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import unicodedata
from pathlib import Path

from . import HelperError, __version__
from .cite import bibtex, cite_keys, ris
from .ids import find_ids
from .metadata import Resolver
from .pdf import arxiv_pdf, arxiv_url, save_arxiv_pdf
from .record import missing_fields, summary
from .web import Unavailable, Web
from .zotero import Zotero, find, identifiers, plan_import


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
    zotero, web = Zotero(), Web()
    target = zotero.target_id(args.collection)
    plan = plan_import(items, zotero.items())
    outcome: list[dict] = []
    for item, step in zip(items, plan, strict=True):
        row = dict(step)
        if step["status"] == "repeated":
            row["key"] = outcome[step["same_as"]]["key"]  # empty when the first one failed
        elif step["status"] == "would_add" and not args.dry_run:
            row.update(_import(zotero, web, item, target, args))
            print(f"{len(outcome)}: {row['status']} {row['key'] or ''} {item.get('title', '')[:70]}", file=sys.stderr, flush=True)
        outcome.append({**row, **summary(item)})
    return {"collection": args.collection or "", "results": outcome}


def _import(zotero: Zotero, web: Web, item: dict, target: str, args) -> dict:
    """Add one planned item. Problems are returned, so that the items before and after it are still reported."""
    row: dict = {"status": "added", "key": None, "pdf": False}
    content = None
    if args.arxiv_pdf and (arxiv := identifiers(item).get("arxiv")):
        try:
            content = arxiv_pdf(web, arxiv), arxiv_url(arxiv)
        except HelperError as error:
            row["pdf_error"] = str(error)
    try:
        row["key"], problem = zotero.add(item, target, args.tag, content)
    except HelperError as error:
        return {**row, "status": "failed", "error": str(error)}
    if problem:
        row["pdf_error"] = problem
    row["pdf"] = bool(content and not problem)
    return row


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


def export(args) -> dict:
    out = Path(args.output)
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        raise HelperError(f"{out} already exists and is not empty. Choose another directory.")
    zotero = Zotero()
    zotero_keys = list(dict.fromkeys(args.keys))
    # Read everything first, so that a failure leaves no half-written folder
    items = [zotero.item(key)["data"] for key in zotero_keys]
    files = [zotero.pdfs(key) for key in zotero_keys]
    cite = cite_keys(items)
    (out / "pdfs").mkdir(parents=True)
    results, taken = [], set()
    for zotero_key, item, cite_key, (sources, errors) in zip(zotero_keys, items, cite, files, strict=True):
        names = [f"pdfs/{name}" for name in _file_names(cite_key, len(sources), taken)]
        for source, name in zip(sources, names, strict=True):
            shutil.copyfile(source, out / name)
        required, recommended = missing_fields(item)
        results.append(
            {
                "key": zotero_key,
                "cite_key": cite_key,
                "pdfs": names,
                "pdf_errors": errors,
                "missing_fields": required + recommended,
                **summary(item),
            }
        )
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
    p.add_argument("-t", "--tag", action="append", default=[], help="repeatable; a comma separates tags")
    p.add_argument("--arxiv-pdf", action="store_true", help="attach the PDF of records that have an arXiv id")
    p.add_argument("--dry-run", action="store_true")
    p = command("pdf", pdf, "download PDFs from arXiv")
    p.add_argument("queries", nargs="*", metavar="ID", help="arXiv id or URL")
    p.add_argument("-f", "--file", help="more ids, one per line; - for standard input")
    p.add_argument("-o", "--output", metavar="DIR", required=True, help="files already there are kept")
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
