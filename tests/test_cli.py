import json

import pytest

from zotero_helper import HelperError
from zotero_helper.metadata import Resolver
from zotero_helper.web import NotFound, Web
from zotero_helper.zotero import Zotero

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
    assert (saved["collections"], saved["tags"]) == (["C2"], [{"tag": "batch"}])  # and no mark left behind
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
    zotero.attach("ALPHAFLD", "ATTACH03", pdf)
    del zotero.files["ATTACH03"]  # Zotero cannot say where it is
    zotero.put("NOPDF001", title="Bare", date="2020", creators=[{"creatorType": "author", "name": "X"}])
    code, answer = run("export", "ALPHAFLD", "NOPDF001", "-o", tmp_path / "out")
    assert code == 0
    first, second = answer["results"]
    assert first["pdfs"] == ["pdfs/jumper2021highly.pdf"] and first["missing_fields"] == []
    assert [e["attachment"] for e in first["pdf_errors"]] == ["ATTACH02", "ATTACH03"]
    assert [e["reason"] for e in first["pdf_errors"]] == ["not_on_this_computer", "unreadable"]
    assert second["pdfs"] == [] and second["pdf_errors"] == [] and second["missing_fields"] == ["publicationTitle", "volume", "pages"]
    assert (tmp_path / "out" / first["pdfs"][0]).read_bytes() == b"%PDF-1.7 test"
    assert "@article{jumper2021highly," in (tmp_path / "out" / "references.bib").read_text()
    assert "ID  - jumper2021highly" in (tmp_path / "out" / "references.ris").read_text()
    code, answer = run("export", "ALPHAFLD", "-o", tmp_path / "out")
    assert code == 1 and "not empty" in answer["error"]


def test_export_of_an_unknown_key_leaves_nothing_behind(zotero, run, tmp_path):
    code, _ = run("export", "UNKNOWN1", "-o", tmp_path / "out")
    assert code == 1 and not (tmp_path / "out").exists()


def test_new_key_is_right_when_the_same_title_is_added_at_the_same_time(zotero, run, records):
    zotero.before_reply = lambda: zotero.put("ELSEWHER", title=NEW["title"], tags=[{"tag": "other"}])
    _, answer = run("add", records)
    key = answer["results"][0]["key"]
    assert key != "ELSEWHER" and zotero.items[key]["data"]["DOI"] == NEW["DOI"]
    assert zotero.items[key]["data"]["tags"] == []


def test_the_same_paper_twice_in_one_file(zotero, run, tmp_path):
    path = tmp_path / "twice.json"
    path.write_text(json.dumps({"results": [{"record": {"item": NEW}}, {"record": {"item": {**NEW, "DOI": NEW["DOI"].upper()}}}]}))
    _, preview = run("add", path, "--dry-run")
    assert [(r["status"], r["key"]) for r in preview["results"]] == [("would_add", None), ("repeated", None)]
    _, answer = run("add", path)
    first, second = answer["results"]
    assert [first["status"], second["status"]] == ["added", "repeated"] and first["key"] == second["key"]
    assert len(zotero.items) == 2


def test_names_that_clean_to_the_same_file_do_not_overwrite_each_other(zotero, run, tmp_path):
    cite_keys = ["a:b", "a/b", "A_b-2", "a_b"]
    for number, cite_key in enumerate(cite_keys):
        pdf = tmp_path / f"{number}.pdf"
        pdf.write_bytes(f"%PDF {number}".encode())
        zotero.put(f"SAMENAM{number}", title="T", citationKey=cite_key)
        zotero.attach(f"SAMENAM{number}", f"FILE{number}", pdf)
    _, answer = run("export", *(f"SAMENAM{n}" for n in range(4)), "-o", tmp_path / "out")
    names = [r["pdfs"][0] for r in answer["results"]]
    assert len({n.casefold() for n in names}) == 4
    assert [(tmp_path / "out" / n).read_text() for n in names] == [f"%PDF {n}" for n in range(4)]


@pytest.fixture
def arxiv(monkeypatch):
    """arXiv with one paper; returns the list of URLs asked for."""
    asked = []

    def get(self, url, **kwargs):
        asked.append(url)
        if "1706.03762" not in url:
            raise NotFound("no record", "export.arxiv.org")
        return type("Response", (), {"content": b"%PDF-1.5 attention"})

    monkeypatch.setattr(Web, "get", get)
    return asked


def test_pdf_downloads_once_and_reports_each_problem(run, arxiv, tmp_path):
    out = tmp_path / "pdfs"
    _, answer = run("pdf", "https://arxiv.org/abs/1706.03762v7", "2401.99999", "10.1038/x", "-o", out)
    good, unknown, other = answer["results"]
    assert (good["arxiv"], good["downloaded"]) == ("1706.03762", True)
    assert (out / "1706.03762.pdf").read_bytes() == b"%PDF-1.5 attention" and good["path"].endswith("1706.03762.pdf")
    assert "no PDF for 2401.99999" in unknown["error"] and "only arXiv" in other["error"]
    assert [p.name for p in out.iterdir()] == ["1706.03762.pdf"]
    arxiv.clear()
    _, answer = run("pdf", "1706.03762", "-o", out)
    assert answer["results"][0]["downloaded"] is False and arxiv == []


def test_add_attaches_arxiv_pdfs_only_when_asked(zotero, run, arxiv, tmp_path):
    def record(arxiv_id):
        return {"record": {"item": {"itemType": "preprint", "title": f"Paper {arxiv_id}", "DOI": f"10.48550/arXiv.{arxiv_id}"}}}

    path = tmp_path / "new.json"
    path.write_text(json.dumps({"results": [record("1706.03762"), record("2401.99999"), {"record": {"item": NEW}}]}))
    _, answer = run("add", path, "--arxiv-pdf", "--dry-run")
    assert arxiv == []
    _, answer = run("add", path, "--arxiv-pdf")
    first, second, third = answer["results"]
    assert [r["status"] for r in answer["results"]] == ["added"] * 3
    assert zotero.attached == {first["key"]: b"%PDF-1.5 attention"} and first["pdf"] is True
    assert second["pdf"] is False and "no PDF" in second["pdf_error"]
    assert third["pdf"] is False and "pdf_error" not in third


def test_pdf_that_zotero_refuses_does_not_lose_the_item(zotero, run, arxiv, tmp_path):
    zotero.stores_files = False
    path = tmp_path / "new.json"
    path.write_text(
        json.dumps({"results": [{"record": {"item": {"itemType": "preprint", "title": "A paper", "archiveID": "arXiv:1706.03762"}}}]})
    )
    _, answer = run("add", path, "--arxiv-pdf")
    row = answer["results"][0]
    assert row["status"] == "added" and row["key"] in zotero.items and "not editable" in row["pdf_error"]


def test_a_failed_item_is_not_reported_as_present_and_hides_nothing(zotero, run, tmp_path, monkeypatch):
    real = Zotero.add

    def add(self, item, *args):
        if item["title"] == NEW["title"]:
            raise HelperError("Zotero said no")
        return real(self, item, *args)

    monkeypatch.setattr(Zotero, "add", add)
    other = {**NEW, "title": "Other", "DOI": "10.1000/other"}
    path = tmp_path / "new.json"
    path.write_text(json.dumps({"results": [{"record": {"item": i}} for i in (NEW, NEW, other)]}))
    _, answer = run("add", path)
    first, second, third = answer["results"]
    assert (first["status"], first["error"]) == ("failed", "Zotero said no")
    assert (second["status"], second["key"], second["same_as"]) == ("repeated", None, 0)
    assert third["status"] == "added" and third["key"] in zotero.items
