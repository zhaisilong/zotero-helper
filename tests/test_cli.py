import json

import pytest

from zotero_helper.metadata import Resolver
from zotero_helper.web import NotFound

NEW = {
    "itemType": "journalArticle", "title": "De novo design of protein structure", "DOI": "10.1038/s41586-023-06415-8",
    "date": "2023-08-31", "publicationTitle": "Nature", "volume": "620", "pages": "1089-1100",
    "creators": [{"creatorType": "author", "firstName": "Joseph", "lastName": "Watson"}],
}  # fmt: skip


@pytest.fixture
def records(tmp_path):
    path = tmp_path / "new.json"
    old = {"itemType": "journalArticle", "title": "AlphaFold", "DOI": "10.1038/s41586-021-03819-2"}
    path.write_text(json.dumps({"results": [{"record": {"item": NEW}}, {"record": {"item": old}}, {"query": "x", "error": "no"}]}))
    return path


def test_doctor(zotero, run):
    code, answer = run("doctor")
    assert code == 0 and answer["zotero_version"] == "9.0.6" and answer["items"] == 1
    assert answer["collections"] == ["Projects", "Projects/Reading", "Reading"]  # no group library


def test_problems_are_reported_as_json(zotero, run, monkeypatch):
    zotero.api_enabled = False
    code, answer = run("doctor")
    assert code == 1 and "Allow other applications" in answer["error"]
    monkeypatch.setenv("ZOTERO_URL", "http://127.0.0.1:9")
    code, answer = run("find", "x")
    assert code == 1 and "Start the Zotero app" in answer["error"]


def test_find(zotero, run):
    zotero.put("ARXIV001", itemType="preprint", title="Attention Is All You Need", url="http://arxiv.org/abs/1706.03762")
    queries = [
        "https://doi.org/10.1038/s41586-021-03819-2",
        "arXiv:1706.03762",
        "highly accurate protein structure prediction with alphafold",
        "10.1/none",
    ]
    _, answer = run("find", *queries)
    hits = [[(m["key"], m["matched_on"]) for m in r["matches"]] for r in answer["results"]]
    assert hits == [[("ALPHAFLD", "doi")], [("ARXIV001", "arxiv")], [("ALPHAFLD", "title")], []]
    assert answer["results"][2]["matches"][0]["similarity"] == 1.0


def test_lookup_writes_three_files_and_keeps_errors_per_query(run, monkeypatch, tmp_path):
    def by_doi(self, doi):
        if "fake" in doi:
            raise NotFound("DOI is not registered")
        return {"item": {**NEW, "abstractNote": "long"}, "source": "crossref", "filled": {}, "warnings": []}

    monkeypatch.setattr(Resolver, "by_doi", by_doi)
    code, answer = run("lookup", "10.1038/s41586-023-06415-8", "10.1038/fake", "-o", tmp_path / "out" / "new")
    assert code == 0
    assert answer["results"][0]["record"]["title"] == NEW["title"] and "item" not in answer["results"][0]["record"]
    assert answer["results"][1] == {"query": "10.1038/fake", "error": "DOI is not registered", "retry": False}
    assert "@article{watson2023de," in (tmp_path / "out" / "new.bib").read_text()
    assert json.loads((tmp_path / "out" / "new.json").read_text())["results"][0]["record"]["item"]["abstractNote"] == "long"


def test_add_is_safe_to_repeat(zotero, run, records):
    _, answer = run("add", records, "--dry-run")
    assert [r["status"] for r in answer["results"]] == ["would_add", "exists"] and len(zotero.items) == 1
    _, answer = run("add", records, "-c", "Projects/Reading", "-t", "batch")
    first, second = answer["results"]
    assert first["status"] == "added" and second["key"] == "ALPHAFLD"
    saved = zotero.items[first["key"]]["data"]
    assert (saved["collections"], saved["tags"]) == (["C2"], ["batch"])
    _, answer = run("add", records)
    assert [r["status"] for r in answer["results"]] == ["exists", "exists"] and len(zotero.items) == 2


def test_add_checks_the_collection_before_writing(zotero, run, records):
    for name in ("Nope", "Shared"):
        code, answer = run("add", records, "-c", name)
        assert code == 1 and "No collection" in answer["error"]
    code, _ = run("add", records, "-c", "Reading")  # the top-level one has exactly this path
    assert code == 0


def test_export(zotero, run, tmp_path):
    pdf = tmp_path / "Jumper 等 2021.pdf"
    pdf.write_bytes(b"%PDF-1.7 test")
    zotero.attach("ALPHAFLD", "ATTACH01", pdf)
    zotero.attach("ALPHAFLD", "ATTACH02", tmp_path / "not synced.pdf")
    zotero.put("NOPDF001", title="Bare", date="2020", creators=[{"creatorType": "author", "name": "X"}])
    code, answer = run("export", "ALPHAFLD", "NOPDF001", "-o", tmp_path / "out")
    assert code == 0
    first, second = answer["results"]
    assert first["pdfs"] == ["pdfs/jumper2021highly.pdf"] and first["missing_fields"] == []
    assert second["pdfs"] == [] and second["missing_fields"] == ["publicationTitle", "volume", "pages"]
    assert (tmp_path / "out" / first["pdfs"][0]).read_bytes() == b"%PDF-1.7 test"
    assert "@article{jumper2021highly," in (tmp_path / "out" / "references.bib").read_text()
    assert "ID  - jumper2021highly" in (tmp_path / "out" / "references.ris").read_text()
    code, answer = run("export", "ALPHAFLD", "-o", tmp_path / "out")
    assert code == 1 and "not empty" in answer["error"]


def test_export_of_an_unknown_key_leaves_nothing_behind(zotero, run, tmp_path):
    code, _ = run("export", "UNKNOWN1", "-o", tmp_path / "out")
    assert code == 1 and not (tmp_path / "out").exists()
