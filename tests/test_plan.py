"""Deciding what to add needs only dicts: no Zotero, not even a fake one."""

import pytest

from zotero_helper.zotero import find, is_supplement, plan_import


def item(doi="", **data):
    return {"itemType": "journalArticle", "DOI": doi, **data}


def held(key, **data):
    return {"key": key, "data": item(**data)}


def test_one_doi_twice_is_added_once():
    plan = plan_import([item("10.1000/A"), item("10.1000/b"), item("10.1000/a")], [])
    assert [step["status"] for step in plan] == ["would_add", "would_add", "repeated"]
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
    assert [s["status"] for s in plan_import([item(title="Same"), item(title="Same")], [held("KEY1", title="Same")])] == ["would_add"] * 2


def test_identifiers_of_different_items_are_a_conflict():
    library = [held("KEY1", doi="10.1000/a"), held("KEY2", extra="PMID: 123"), held("KEY3", doi="10.1000/b"), held("KEY4", doi="10.1000/b")]
    mixed, twice = plan_import([item("10.1000/a", extra="PMID: 123"), item("10.1000/b")], library)
    assert mixed == {"status": "conflict", "key": None, "keys": ["KEY1", "KEY2"]}
    assert twice == {"status": "exists", "key": "KEY3", "keys": ["KEY3", "KEY4"]}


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


def test_a_file_named_after_its_paper_is_not_a_supplement():
    assert not is_supplement("Lee - 2020 - Dietary supplements in adults.pdf", "Dietary supplements in adults: a review")
