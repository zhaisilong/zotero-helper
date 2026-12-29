import json
import shutil
import zipfile

import pytest

from zotero_helper import HelperError
from zotero_helper.metadata import Resolver
from zotero_helper.web import NotFound, Web
from zotero_helper.zotero import Zotero, zotero_cli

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
    assert answer["collections"] == ["Projects", "Projects/Reading", "Reading", "Inbox"]  # no group library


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


def test_lookup_writes_two_files_and_keeps_errors_per_query(run, monkeypatch, tmp_path):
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
    for key, attachment, path in (("NOTHERE1", "ATTACH02", tmp_path / "not synced.pdf"), ("NOTREAD1", "ATTACH03", pdf)):
        zotero.put(key, title=key)
        zotero.attach(key, attachment, path)
    del zotero.files["ATTACH03"]  # Zotero cannot say where it is
    zotero.put("NOPDF001", title="Bare", date="2020", creators=[{"creatorType": "author", "name": "X"}])
    code, answer = run("export", "ALPHAFLD", "NOTHERE1", "NOTREAD1", "NOPDF001", "-o", tmp_path / "out")
    assert code == 0
    first, away, unreadable, bare = answer["results"]
    assert first["pdf"] == "pdfs/jumper2021highly.pdf" and first["missing_fields"] == [] and first["pdf_error"] is None
    assert (away["pdf"], away["pdf_error"]["reason"]) == (None, "not_on_this_computer")
    assert (unreadable["pdf"], unreadable["pdf_error"]["reason"]) == (None, "unreadable")
    assert (bare["pdf"], bare["pdf_error"]) == (None, None) and bare["missing_fields"] == ["publicationTitle", "volume", "pages"]
    assert (tmp_path / "out" / first["pdf"]).read_bytes() == b"%PDF-1.7 test"
    assert "@article{jumper2021highly," in (tmp_path / "out" / "references.bib").read_text()
    assert sorted(p.name for p in (tmp_path / "out").iterdir()) == ["manifest.json", "pdfs", "references.bib"]
    code, answer = run("export", "ALPHAFLD", "-o", tmp_path / "out")
    assert code == 1 and "already exists" in answer["error"]


def test_export_leaves_supplements_out_even_when_zotero_opens_them(zotero, run, tmp_path):
    names = [
        "Highly accurate protein structure prediction with AlphaFold - Supplementary Information.pdf",
        "Jumper 等 - 2021 - Highly accurate protein structure prediction with .pdf",
        "translated.pdf",
    ]
    for number, name in enumerate(names):
        (tmp_path / name).write_bytes(f"%PDF {number}".encode())
        zotero.attach("ALPHAFLD", f"ATTACH0{number}", tmp_path / name)
    zotero.put("ONLYSI01", title="Paper with only a supplement")
    (tmp_path / "ja5c22620_si_001.pdf").write_bytes(b"%PDF si")
    zotero.attach("ONLYSI01", "ATTACH09", tmp_path / "ja5c22620_si_001.pdf")
    _, answer = run("export", "ALPHAFLD", "ONLYSI01", "-o", tmp_path / "out")
    first, second = answer["results"]
    assert (tmp_path / "out" / first["pdf"]).read_text() == "%PDF 1" and first["other_pdfs"] == [names[0], names[2]]
    assert second["pdf"] is None and second["other_pdfs"] == ["ja5c22620_si_001.pdf"]
    assert len(list((tmp_path / "out" / "pdfs").iterdir())) == 1


def test_a_paper_listed_twice_is_one_pdf_and_one_citation(zotero, run, records, tmp_path):
    (tmp_path / "x.pdf").write_bytes(b"%PDF x")
    zotero.attach("ALPHAFLD", "ATTACH01", tmp_path / "x.pdf")
    listed = tmp_path / "list.json"
    listed.write_text(json.dumps([{"key": "ALPHAFLD"}, {"id": NEW["DOI"]}, {"id": "10.1038/s41586-021-03819-2"}, {"id": NEW["DOI"]}]))
    _, answer = run("export", "-f", listed, "-r", records, "-o", tmp_path / "out")
    assert [r.get("same_as") for r in answer["results"]] == [None, None, 0, 1]
    assert answer["results"][2]["pdf"] == answer["results"][0]["pdf"]
    assert len(list((tmp_path / "out" / "pdfs").iterdir())) == 1
    assert (tmp_path / "out" / "references.bib").read_text().count("@article") == 2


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
    names = [r["pdf"] for r in answer["results"]]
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


def test_saved_but_not_filed_is_said_and_the_rerun_shows_where_it_is(zotero, run, records):
    zotero.cannot_file = True
    _, answer = run("add", records, "-c", "Projects/Reading")
    assert answer["results"][0]["status"] == "unfinished" and "saved in Zotero" in answer["results"][0]["error"]
    zotero.cannot_file = False
    zotero.items["ALPHAFLD"]["data"]["collections"] = ["C2", "C1"]
    _, answer = run("add", records, "-c", "Projects/Reading")
    first, second = answer["results"]
    assert (first["status"], first["collections"]) == ("exists", [])
    assert second["collections"] == ["Projects/Reading", "Projects"]
    assert len(zotero.items) == 2


def test_export_of_a_mixed_list_in_its_order_with_its_names(zotero, run, records, tmp_path):
    for name in ("own.pdf", "zotero.pdf"):
        (tmp_path / name).write_bytes(b"%PDF-1.7 " + name.encode())
    zotero.attach("ALPHAFLD", "ATTACH01", tmp_path / "zotero.pdf")
    listed = tmp_path / "list.json"
    listed.write_text(json.dumps([
        {"id": "https://doi.org/10.1038/S41586-023-06415-8", "pdf": str(tmp_path / "own.pdf"), "name": "rf diffusion"},
        {"key": "ALPHAFLD", "name": "alphafold2"},
    ]))  # fmt: skip
    code, answer = run("export", "-f", listed, "-r", records, "-o", tmp_path / "refs", "--zip")
    assert code == 0
    assert [r["pdf"] for r in answer["results"]] == ["pdfs/rf_diffusion.pdf", "pdfs/alphafold2.pdf"]
    bib = (tmp_path / "refs" / "references.bib").read_text()
    assert bib.index("{rf_diffusion,") < bib.index("{alphafold2,")
    with zipfile.ZipFile(tmp_path / "refs.zip") as archive:
        assert archive.read("refs/pdfs/rf_diffusion.pdf") == b"%PDF-1.7 own.pdf"
        assert "refs/references.bib" in archive.namelist()


def test_export_list_problems_are_found_before_anything_is_written(zotero, run, records, tmp_path):
    listed = tmp_path / "list.json"
    for entries, message in (
        ([{"id": "10.1/none"}], "neither in Zotero"),
        ([{"name": "x"}], "needs key or id"),
        ({}, "not a JSON list"),
        ([], "Give Zotero"),
    ):
        listed.write_text(json.dumps(entries))
        code, answer = run("export", "-f", listed, "-r", records, "-o", tmp_path / "refs")
        assert code == 1 and message in answer["error"] and not (tmp_path / "refs").exists()


@pytest.fixture
def cli(zotero, monkeypatch, tmp_path):
    """zotero-cli changing the fake library; returns its calls. Set calls.broken to make it do nothing."""

    class Calls(list):
        broken = False

    calls = Calls()

    def run_cli(command, key, *arguments):
        calls.append((command, key, *arguments))
        if calls.broken:
            return
        if command == "collections":
            zotero.targets.insert(4, {"id": "C7", "name": arguments[0], "level": 1})
        if command == "attach":
            zotero.attach(key, f"NEW{key}", shutil.copyfile(arguments[1], tmp_path / f"stored-{key}.pdf"))
        for name, value in zip(arguments, arguments[1:], strict=False):
            if name == "--field":
                zotero.items[key]["data"].__setitem__(*value.split("=", 1))

    monkeypatch.setattr("zotero_helper.zotero.zotero_cli", run_cli)
    return calls


def test_fill_completes_what_is_empty_and_overwrites_nothing(zotero, cli, run, tmp_path):
    record = {"itemType": "journalArticle", "title": "Looked-up title", "DOI": "10.1000/a", "volume": "7", "pages": "1-9", "series": "S"}
    zotero.put("PARTIAL1", title="My own title", DOI="10.1000/A", pages="1-10")
    (tmp_path / "new.json").write_text(json.dumps({"results": [{"record": {"item": record}}, {"record": {"item": NEW}}]}))
    (tmp_path / "a.pdf").write_bytes(b"%PDF-1.7 a")
    (tmp_path / "new.pdf").write_bytes(b"%PDF-1.7 new")
    listed = [{"id": "10.1000/a", "pdf": str(tmp_path / "a.pdf"), "name": "a"}, {"id": NEW["DOI"], "pdf": str(tmp_path / "new.pdf")}]
    (tmp_path / "list.json").write_text(json.dumps(listed))
    command = ("add", tmp_path / "new.json", "-f", tmp_path / "list.json", "--fill")

    _, answer = run(*command, "--dry-run")
    first, second = answer["results"]
    assert first["fields"] == {"volume": "7"} and first["pdf_from"].endswith("a.pdf") and first["pdf"] is False
    assert second["status"] == "would_add" and cli == [] and len(zotero.items) == 2

    _, answer = run(*command)
    first, second = answer["results"]
    data = zotero.items["PARTIAL1"]["data"]
    assert (data["title"], data["pages"], data["volume"]) == ("My own title", "1-10", "7")
    assert first["pdf"] is True and cli[1][:2] == ("attach", "PARTIAL1") and cli[1][-1] == "refmy.pdf"
    assert second["status"] == "added" and zotero.attached[second["key"]] == b"%PDF-1.7 new"

    cli.clear()
    zotero.attach(second["key"], "ATTACHED", tmp_path / "new.pdf")
    _, answer = run(*command)
    assert [r["status"] for r in answer["results"]] == ["exists", "exists"] and cli == []


def test_fill_gives_a_record_to_an_item_without_identifiers(zotero, cli, run, records, tmp_path):
    zotero.put("NOIDENT1", title="Same paper, no DOI")
    (tmp_path / "list.json").write_text(json.dumps([{"key": "NOIDENT1", "id": NEW["DOI"]}]))
    _, answer = run("add", records, "-f", tmp_path / "list.json", "--fill")
    assert zotero.items["NOIDENT1"]["data"]["DOI"] == NEW["DOI"] and answer["results"][0]["key"] == "NOIDENT1"
    (tmp_path / "list.json").write_text(json.dumps([{"key": "UNKNOWN1"}]))
    code, answer = run("add", "-f", tmp_path / "list.json", "--fill")
    assert code == 1 and "UNKNOWN1 is not in My Library" in answer["error"]


def test_fill_reports_a_change_that_did_not_happen(zotero, cli, run, tmp_path, arxiv):
    cli.broken = True
    zotero.put("PARTIAL1", title="T", itemType="document", url="https://arxiv.org/abs/1706.03762")
    record = {
        "itemType": "preprint",
        "title": "T",
        "date": "2017-06-12",
        "DOI": "10.48550/arXiv.1706.03762",
        "archiveID": "arXiv:1706.03762",
    }
    (tmp_path / "new.json").write_text(json.dumps({"results": [{"record": {"item": record}}]}))
    _, answer = run("add", tmp_path / "new.json", "--fill", "--arxiv-pdf")
    row = answer["results"][0]
    assert row["fields"] == {"date": "2017-06-12"}  # a document has no DOI field
    assert "still empty" in row["fill_error"] and "no PDF" in row["pdf_error"] and row["pdf"] is False


def test_zotero_cli_errors_reach_the_caller(monkeypatch, tmp_path):
    tool = tmp_path / "zotero-cli"
    tool.write_text(
        """#!/bin/sh\n[ "$ZOTERO_LOCAL" = true ] || exit 9\necho '{"ok": false, "error": {"message": "run authorize-local"}}'\nexit 1\n"""
    )
    tool.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}:/bin:/usr/bin")
    with pytest.raises(HelperError, match="run authorize-local"):
        zotero_cli("edit", "KEY")
    monkeypatch.setenv("PATH", "/nowhere")
    with pytest.raises(HelperError, match="needs zotero-cli"):
        zotero_cli("edit", "KEY")


def test_without_a_collection_new_papers_go_to_the_inbox(zotero, cli, run, records):
    del zotero.targets[4]
    _, answer = run("add", records, "--dry-run")
    assert (answer["collection"], answer["creates_collection"]) == ("Inbox", True) and cli == []
    _, answer = run("add", records)
    assert cli == [("collections", "create", "Inbox")]
    assert zotero.items[answer["results"][0]["key"]]["data"]["collections"] == ["C7"]
    _, answer = run("add", records)
    assert "creates_collection" not in answer and len(cli) == 1


def test_an_inbox_that_exists_is_used_and_one_that_cannot_be_made_stops_the_import(zotero, cli, run, records):
    del zotero.targets[4]
    cli.broken = True
    code, answer = run("add", records)
    assert code == 1 and "Create a collection named Inbox" in answer["error"] and len(zotero.items) == 1
    zotero.targets.insert(1, {"id": "C8", "name": "INBOX", "level": 1})
    _, answer = run("add", records)
    assert answer["collection"] == "INBOX" and zotero.items[answer["results"][0]["key"]]["data"]["collections"] == ["C8"]


def test_the_citation_key_in_zotero_wins_over_the_name_in_the_list(zotero, run, records, tmp_path):
    pdf = tmp_path / "x.pdf"
    pdf.write_bytes(b"%PDF-1.7 x")
    zotero.items["ALPHAFLD"]["data"]["citationKey"] = "jumperHighlyAccurate2021"
    zotero.attach("ALPHAFLD", "ATTACH01", pdf)
    listed = tmp_path / "list.json"
    # Only the DOI is given: the paper is recognized in Zotero, which has its key and PDF
    listed.write_text(json.dumps([{"id": "10.1038/s41586-021-03819-2", "name": "af2"}, {"id": NEW["DOI"], "name": "rfd"}]))
    _, answer = run("export", "-f", listed, "-r", records, "-o", tmp_path / "refs")
    first, second = answer["results"]
    assert (first["key"], first["pdf"]) == ("ALPHAFLD", "pdfs/jumperHighlyAccurate2021.pdf")
    assert (second["key"], second["cite_key"]) == (None, "rfd")


def test_a_pdf_for_an_item_given_by_its_doi_alone(zotero, cli, run, tmp_path):
    (tmp_path / "x.pdf").write_bytes(b"%PDF-1.7 x")
    (tmp_path / "list.json").write_text(json.dumps([{"id": "10.1038/s41586-021-03819-2", "pdf": str(tmp_path / "x.pdf")}]))
    _, answer = run("add", "-f", tmp_path / "list.json", "--fill")
    assert (answer["results"][0]["key"], answer["results"][0]["pdf"]) == ("ALPHAFLD", True) and cli[0][0] == "attach"


def test_both_commands_report_all_bad_rows_before_any_writes(zotero, cli, run, tmp_path, records):
    del zotero.targets[4]  # No Inbox yet
    html = tmp_path / "login.pdf"
    html.write_bytes(b"<html>Sign in to download a %PDF-1.7 file</html>")
    listed = tmp_path / "list.json"
    listed.write_text(json.dumps([
        {"id": NEW["DOI"]},
        {"key": "ALPHAFLD", "pdf": str(tmp_path / "missing.pdf")},
        {"key": "ALPHAFLD", "pdf": str(html)},
        {"key": "ALPHAFLD", "pdf": str(tmp_path)},
        {"key": "ALPHAFLD", "id": NEW["DOI"]},
    ]))  # fmt: skip
    out = tmp_path / "bundle"
    add = ("add", records, "-f", listed, "--fill")
    for command in [(*add, "--dry-run"), add, ("export", "-r", records, "-f", listed, "-o", out, "--zip")]:
        code, answer = run(*command)
        assert code == 1
        assert [(p["row"], p["reason"]) for p in answer["problems"]] == [
            (2, "not_found"),
            (3, "not_a_pdf"),
            (4, "unreadable"),
            (5, "conflict"),
        ]
        assert not cli and not zotero.sessions and len(zotero.items) == 1
        assert not out.exists() and not out.with_suffix(".zip").exists()


def test_a_paper_held_twice_is_skipped_and_the_others_go_on(zotero, cli, run, tmp_path, records):
    for key in ("COPY0001", "COPY0002"):
        zotero.put(key, title="Two copies", DOI=NEW["DOI"])
    other = tmp_path / "other.json"
    other.write_text(json.dumps({"results": [{"record": {"item": {**NEW, "title": "Another paper", "DOI": "10.1000/new"}}}]}))
    listed = tmp_path / "list.json"
    listed.write_text(json.dumps([{"id": NEW["DOI"]}, {"id": "10.1000/new", "name": "other"}, {"id": NEW["DOI"]}]))
    for command in [("export", "-f", listed, "-r", records, "-r", other, "--fill"), ("export", "-f", listed, "-r", other)]:
        out = tmp_path / f"out{len(command)}"
        code, answer = run(*command, "-o", out)
        skipped, exported, again = answer["results"]
        assert code == 0 and set(skipped["keys"]) == {"COPY0001", "COPY0002"} and skipped["skipped"]
        assert (skipped["key"], skipped["cite_key"], skipped["pdf"], skipped["title"]) == (None, None, None, "Two copies")
        assert exported["cite_key"] == "other" and again == {**skipped, "same_as": 0}
        assert (out / "references.bib").read_text().count("@article") == 1
    for command in [("add", records, other, "--fill"), ("add", records, other, "-f", listed, "--fill")]:
        before = len(zotero.sessions)
        _, preview = run(*command, "--dry-run")
        assert len(zotero.sessions) == before
        code, answer = run(*command)
        held = answer["results"][0]
        assert code == 0 and held["status"] == preview["results"][0]["status"] == "exists"
        assert held["key"] is None and set(held["keys"]) == {"COPY0001", "COPY0002"}
        assert not [c for c in cli if "COPY" in str(c)]
        assert "Another paper" in [r["title"] for r in answer["results"]]
    assert len(zotero.sessions) == 1  # the other paper, once


def test_only_skipped_papers_need_no_inbox(zotero, cli, run, tmp_path):
    del zotero.targets[4]
    for key in ("COPY0001", "COPY0002"):
        zotero.put(key, title="Two copies", DOI=NEW["DOI"])
    records = tmp_path / "one.json"
    records.write_text(json.dumps({"results": [{"record": {"item": NEW}}]}))
    code, answer = run("add", records)
    assert code == 0 and "creates_collection" not in answer and not cli and not zotero.sessions


def test_naming_a_copy_settles_which_one_is_meant(zotero, run, tmp_path, records):
    for key in ("COPY0001", "COPY0002"):
        zotero.put(key, title=key, DOI=NEW["DOI"])
    listed = tmp_path / "list.json"
    # The key may also come in a later row
    for number, rows in enumerate([[{"key": "COPY0002", "id": NEW["DOI"]}], [{"id": NEW["DOI"]}, {"key": "COPY0002"}]]):
        listed.write_text(json.dumps(rows))
        code, answer = run("export", "-r", records, "-f", listed, "-o", tmp_path / f"out{number}")
        assert code == 0 and answer["results"][0]["key"] == "COPY0002" and "skipped" not in answer["results"][0]
    code, answer = run("export", "COPY0001", "COPY0002", "-o", tmp_path / "both")
    first, second = answer["results"]
    assert code == 0 and first["key"] == "COPY0001" and (second["same_as"], second["keys"]) == (0, ["COPY0001", "COPY0002"])


def test_rows_are_those_of_the_list_file(zotero, run, tmp_path):
    listed = tmp_path / "list.json"
    listed.write_text(json.dumps([{"id": "10.1000/unknown"}]))
    code, answer = run("export", "ALPHAFLD", "NOSUCHKY", "-f", listed, "-o", tmp_path / "out")
    assert code == 1 and [(p["row"], p["reason"]) for p in answer["problems"]] == [(1, "unknown_id"), (3, "unknown_key")]


def test_a_paper_by_an_author_called_si_keeps_its_pdf(zotero, run, tmp_path):
    paths = [tmp_path / name for name in ("Si 等 - 2023 - Highly accurate design.pdf", "Si 等 - 2023 - Highly accurate design_SI.pdf")]
    for path in paths:
        path.write_bytes(path.name.encode())
    zotero.put("SIPAPER1", title="Highly accurate design", creators=[{"creatorType": "author", "firstName": "Dong", "lastName": "Si"}])
    for number, path in enumerate(paths):
        zotero.attach("SIPAPER1", f"ATTACH0{number}", path)
    _, answer = run("export", "SIPAPER1", "-o", tmp_path / "out")
    (row,) = answer["results"]
    assert (tmp_path / "out" / row["pdf"]).read_bytes() == paths[0].name.encode() and row["other_pdfs"] == [paths[1].name]


def test_later_copy_supplies_the_one_pdf_for_add_and_export(zotero, run, tmp_path, records):
    listed = tmp_path / "list.json"
    files = [tmp_path / name for name in ("a.pdf", "copy.pdf")]
    for path in files:
        path.write_bytes(b"%PDF-1.7 same")
    listed.write_text(json.dumps([{"id": NEW["DOI"], "name": "first"}, *[{"id": NEW["DOI"], "pdf": str(path)} for path in files]]))
    add = ("add", records, "-f", listed)
    _, preview = run(*add, "--dry-run")
    assert preview["results"][0]["pdf_from"] == str(files[0])
    out = tmp_path / "out"
    code, answer = run("export", "-r", records, "-f", listed, "-o", out)
    assert code == 0 and [r.get("same_as") for r in answer["results"]] == [None, 0, 0]
    assert (out / "pdfs/first.pdf").read_bytes() == files[0].read_bytes()
    assert (out / "references.bib").read_text().count("@article") == 1
    for status in ("added", "exists"):
        code, answer = run(*add)
        assert code == 0 and [r["status"] for r in answer["results"]] == [status, "repeated", "repeated"]
        assert len(zotero.sessions) == 1 and list(zotero.attached.values()) == [files[0].read_bytes()]


def test_different_files_on_repeated_rows_block_the_batch(zotero, run, tmp_path, records):
    listed = tmp_path / "list.json"
    files = [tmp_path / name for name in ("a.pdf", "b.pdf")]
    for path in files:
        path.write_bytes(b"%PDF-1.7 " + path.name.encode())
    listed.write_text(json.dumps([{"id": NEW["DOI"], "pdf": str(path)} for path in files]))
    for command in [("add", records, "-f", listed), ("export", "-r", records, "-f", listed, "-o", tmp_path / "out")]:
        code, answer = run(*command)
        (problem,) = answer["problems"]
        assert code == 1 and (problem["row"], problem["rows"], problem["reason"]) == (2, [1], "conflict")
        assert not zotero.sessions and not (tmp_path / "out").exists()


def test_export_fill_requires_a_lookup_file(run, tmp_path):
    out = tmp_path / "out"
    code, answer = run("export", "ALPHAFLD", "--fill", "-o", out, "--zip")
    assert code == 1 and "requires -r" in answer["error"]
    assert not out.exists() and not out.with_suffix(".zip").exists()


def test_export_fill_uses_only_empty_fields_and_records_their_sources(zotero, cli, run, records, tmp_path):
    zotero.put("EXISTING", title="My title", DOI=NEW["DOI"].upper(), pages="1-8", citationKey="MyKey")
    original = json.dumps(zotero.items)
    data = json.loads(records.read_text())
    record = data["results"][0]["record"]
    record.update(source="crossref", filled={"volume": "openalex", "pages": "openalex"})
    record["item"].update(issue="12", abstractNote="private", citationKey="wrong", extra="Citation Key: wrong")
    records.write_text(json.dumps(data))
    listed = tmp_path / "list.json"
    listed.write_text(json.dumps([{"key": "EXISTING", "id": NEW["DOI"], "name": "ignored"}, {"id": NEW["DOI"]}]))
    command = ("export", "-f", listed, "-r", records)
    _, plain = run(*command, "-o", tmp_path / "plain")
    first = plain["results"][0]
    assert "filled" not in first and "volume" in first["missing_fields"]
    assert "volume =" not in (tmp_path / "plain/references.bib").read_text()

    out = tmp_path / "filled"
    code, answer = run(*command, "--fill", "-o", out, "--zip")
    assert code == 0 and not cli and not zotero.sessions and json.dumps(zotero.items) == original
    row, repeat = answer["results"]
    assert repeat == {**row, "same_as": 0}
    assert row["cite_key"] == first["cite_key"] == "MyKey"
    assert row["title"] == "My title" and row["missing_fields"] == []
    assert row["filled"] == {
        "creators": "crossref",
        "publicationTitle": "crossref",
        "date": "crossref",
        "volume": "openalex",
        "issue": "crossref",
    }
    bib = (out / "references.bib").read_text()
    assert bib.count("@article") == 1 and "@article{MyKey," in bib
    assert all(part in bib for part in ("My title", "volume = {620}", "number = {12}", "pages = {1--8}", "Watson"))
    assert "private" not in bib and "wrong" not in bib
    with zipfile.ZipFile(tmp_path / "filled.zip") as archive:
        assert json.loads(archive.read("filled/manifest.json"))["results"] == answer["results"]


def test_export_fill_keeps_generated_key_and_filename(zotero, run, records, tmp_path):
    zotero.put("EXISTING", title="Custom title", DOI=NEW["DOI"])
    path = tmp_path / "paper.pdf"
    path.write_bytes(b"%PDF-1.7")
    zotero.attach("EXISTING", "ATTACH01", path)
    command = ("export", "EXISTING", "-r", records)
    _, plain = run(*command, "-o", tmp_path / "plain")
    _, filled = run(*command, "--fill", "-o", tmp_path / "filled")
    before, after = plain["results"][0], filled["results"][0]
    assert before["cite_key"] == after["cite_key"] and before["pdf"] == after["pdf"] == "pdfs/refcustom.pdf"
    assert after["filled"]["date"] == "lookup" and after["missing_fields"] == []


def test_export_fill_skips_title_only_matches_versions_and_lookup_only_papers(zotero, run, tmp_path):
    zotero.put("NOIDS001", title=NEW["title"])
    zotero.put("PREPRINT", title="Preprint", itemType="preprint", DOI="10.1000/preprint")
    zotero.put("VERSION1", title="First version", DOI="10.1000/version", versionNumber="1")
    records = tmp_path / "new.json"
    items = [
        NEW,
        {**NEW, "DOI": "10.1000/preprint"},
        {**NEW, "DOI": "10.1000/version", "versionNumber": "2"},
        {**NEW, "DOI": "10.1000/new"},
    ]
    records.write_text(json.dumps({"results": [{"record": {"item": i}} for i in items]}))
    listed = tmp_path / "list.json"
    listed.write_text(json.dumps([{"key": "NOIDS001", "id": NEW["DOI"]}, {"key": "PREPRINT"}, {"key": "VERSION1"}, {"id": "10.1000/new"}]))
    code, answer = run("export", "-f", listed, "-r", records, "--fill", "-o", tmp_path / "out")
    assert code == 0 and all(row["filled"] == {} for row in answer["results"])
    assert [row["year"] for row in answer["results"]] == ["", "", "", "2023"]
    assert answer["results"][1]["type"] == "preprint"


def test_export_fill_rejects_competing_lookup_values(zotero, run, records, tmp_path):
    zotero.put("EXISTING", title="My title", DOI=NEW["DOI"])
    other = tmp_path / "other.json"
    other.write_text(json.dumps({"results": [{"record": {"item": {**NEW, "volume": "99"}}}]}))
    out = tmp_path / "out"
    code, answer = run("export", "EXISTING", "-r", records, "-r", other, "--fill", "-o", out)
    assert code == 1 and answer["problems"][0]["reason"] == "conflict" and not out.exists()
