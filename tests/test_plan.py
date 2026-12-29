"""Deciding what to add needs only dicts: no Zotero, not even a fake one."""

import pytest

from zotero_helper.plan import InvalidPlan, prepare
from zotero_helper.zotero import find, is_supplement


def item(doi="", **data):
    return {"itemType": "journalArticle", "DOI": doi, **data}


def held(key, **data):
    return {"key": key, "data": item(**data)}


def plan_import(items, library):
    return prepare(None, [{"item": it} for it in items], {entry["key"]: entry["data"] for entry in library})


def test_one_doi_twice_is_added_once():
    plan = plan_import([item("10.1000/A"), item("10.1000/b"), item("10.1000/a")], [])
    assert len(plan) == 3 and plan[0]["key"] is plan[1]["key"] is None
    assert plan[2]["same_as"] == 0


def test_what_the_library_holds_is_not_added():
    library = [held("KEY1", doi="10.1000/A"), held("KEY2", extra="PMID: 123"), held("KEY3", url="https://arxiv.org/abs/1706.03762v2")]
    items = [item("https://doi.org/10.1000/a"), item(extra="PMID: 123"), item("10.48550/arXiv.1706.03762"), item("10.1000/new")]
    assert [step["key"] for step in plan_import(items, library)] == ["KEY1", "KEY2", "KEY3", None]


def test_find_and_plan_agree_on_what_the_same_paper_is():
    library = [held("KEY1", doi="10.1000/A"), held("KEY2", archiveID="arXiv:math.GT/0309136", itemType="preprint")]
    for query, same in (("10.1000/a", item("10.1000/a")), ("arXiv:math.gt/0309136", item(archiveID="arXiv:math.GT/0309136"))):
        assert [m["key"] for m in find(library, query)] == [plan_import([same], library)[0]["key"]]


def test_items_without_identifiers_are_never_merged():
    steps = plan_import([item(title="Same"), item(title="Same")], [held("KEY1", title="Same")])
    assert len(steps) == 2 and all("same_as" not in s and s["key"] is None for s in steps)


def test_identifiers_of_different_items_are_a_conflict():
    library = [held("KEY1", doi="10.1000/a"), held("KEY2", extra="PMID: 123")]
    with pytest.raises(InvalidPlan) as error:
        plan_import([item("10.1000/b"), item("10.1000/a", extra="PMID: 123")], library)
    assert [(p["row"], p["keys"]) for p in error.value.problems] == [(2, ["KEY1", "KEY2"])]


def test_copies_of_one_paper_are_not_a_conflict():
    library = [held("KEY1", doi="10.1000/b", extra="PMID: 5"), held("KEY2", doi="10.1000/b")]
    steps = plan_import([item("10.1000/b", extra="PMID: 5"), item("10.1000/c")], library)
    assert (steps[0]["key"], sorted(steps[0]["copies"])) == (None, ["KEY1", "KEY2"]) and "copies" not in steps[1]


@pytest.mark.parametrize("data", [{"PMID": "31341196"}, {"extra": "PMID: 31341196"}, {"extra": "PMID: 31341196 PMCID: PMC6656766"}])
def test_pmid_is_found_wherever_zotero_keeps_it(data):
    library = [held("KEY1", **data)]
    assert [m["key"] for m in find(library, "PMID:31341196")] == ["KEY1"]
    assert plan_import([item(extra="PMID: 31341196")], library)[0]["key"] == "KEY1"
    assert prepare([{"id": "PMID:31341196"}], [], {"KEY1": library[0]["data"]})[0]["key"] == "KEY1"


def test_one_paper_looked_up_by_doi_and_by_pmid():
    paper = item("10.1000/a", title="T", date="2020")
    by_pmid = {**paper, "extra": "PMID: 5", "volume": "7"}
    records = [{"item": paper}, {"item": by_pmid}]
    for query in ("10.1000/a", "PMID:5"):
        assert prepare([{"id": query}], records, {})[0]["record"]["item"] == by_pmid
    for other in ({"volume": "8"}, {"extra": "PMID: 6"}):
        with pytest.raises(InvalidPlan) as error:
            prepare([{"id": "10.1000/a"}], [*records, {"item": {**paper, **other}}], {})
        assert error.value.problems[0]["records"] == [0, 1, 2]


def test_explicit_key_can_pick_the_right_copy():
    library = {"KEY1": item("10.1000/A"), "KEY2": item("10.1000/a")}
    plan = prepare([{"key": "KEY2", "id": "https://doi.org/10.1000/A"}], [], library)
    assert plan[0]["key"] == "KEY2"


def test_conflicting_secondary_id_blocks_a_matching_doi():
    with pytest.raises(InvalidPlan) as error:
        plan_import([item("10.1000/a", extra="PMID: 111")], [held("KEY1", doi="10.1000/a", extra="PMID: 222")])
    assert error.value.problems[0]["reason"] == "conflict"


def test_a_bare_arxiv_number_is_seen_next_to_another_url():
    library = [held("KEY1", archiveID="2202.08320", url="https://example.org/item")]
    assert find(library, "arXiv:2202.08320")[0]["key"] == "KEY1"


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("ja5c22620_si_001.pdf", True),
        ("ja060943h_si_001 (1).pdf", True),
        ("advs73503-sup-0001-suppmat.pdf", True),
        ("supplementary_files-250829_bbaf488.pdf", True),
        ("anie202213362-s1-afranking_supporting_information.pdf", True),
        ("NeurIPS-2022-recipe-Supplemental-Conference.pdf", True),
        ("ppi_landscapes_BiB_supps_bbac165.pdf", True),
        ("41586_2021_3819_MOESM1_ESM.pdf", True),
        ("Zhai 等 - 2023 - PepScaf Harnessing Machine Learning with In Vitro.pdf", False),
        ("What is a support vector machine.pdf", False),
        ("Silong 2024 supported peptide design.pdf", False),
        ("d5dd00348b.pdf", False),
    ],
)
def test_supplement_names(name, expected):
    assert is_supplement(name, "Some paper") is expected


def test_an_author_called_si_is_not_a_supplement():
    si = [{"creatorType": "author", "lastName": "Si"}, {"creatorType": "author", "lastName": "Wang"}]
    title = "Highly accurate design"
    for name in ("Si 等 - 2023 - Highly accurate design.pdf", "Wang和Si - 2023 - Highly accurate design.pdf", "si2023highly.pdf"):
        assert not is_supplement(name, title, si)
    for name in ("Si 等 - 2023 - Highly accurate design_SI.pdf", "ja5c22620_si_001.pdf", "Supplementary Highly accurate design.pdf"):
        assert is_supplement(name, title, si)
    assert is_supplement("SI Highly accurate design.pdf", title, [{"lastName": "Wang"}])


def test_a_file_named_after_its_paper_is_not_a_supplement():
    assert not is_supplement("Lee - 2020 - Dietary supplements in adults.pdf", "Dietary supplements in adults: a review")


@pytest.mark.parametrize("title", ["Dietary supplements in adults", "Supplement use in adults", "Paper"])
def test_supplement_markers_outside_the_title(title):
    assert not is_supplement(title + ".pdf", title)
    for suffix in (" - Supplementary Information", "_SI", " - supporting info", "_MOESM1_ESM"):
        assert is_supplement(title + suffix + ".pdf", title)


def test_key_without_doi_cannot_claim_another_items_doi():
    library = {"EMPTY": item(), "OWNER": item("10.1000/a")}
    with pytest.raises(InvalidPlan) as error:
        prepare([{"key": "EMPTY", "id": "10.1000/a"}], [], library)
    assert error.value.problems[0]["keys"] == ["OWNER"]


def test_bad_rows_do_not_shift_the_numbers_of_later_conflicts():
    rows = [None, {"key": "K", "pdf": 3}, {"key": "K", "id": "10.1000/a"}, {"key": "K", "id": "10.1000/b"}]
    with pytest.raises(InvalidPlan) as error:
        prepare(rows, [], {"K": item()})
    problems = error.value.problems
    assert [p["row"] for p in problems] == [1, 2, 4] and problems[2]["rows"] == [3]
