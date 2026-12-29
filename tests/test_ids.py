import pytest

from zotero_helper.ids import closeness, find_ids, similarity


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("https://doi.org/10.1038/s41586-021-03819-2.", {"doi": "10.1038/s41586-021-03819-2"}),
        ("[link](https://doi.org/10.1021/acs.jmedchem.9b01279)", {"doi": "10.1021/acs.jmedchem.9b01279"}),
        ("(doi:10.1016/S0140-6736(20)30183-5)", {"doi": "10.1016/s0140-6736(20)30183-5"}),
        (
            "10.1002/(SICI)1097-0134(199705)28:1<72::AID-PROT7>3.0.CO;2-L",
            {"doi": "10.1002/(sici)1097-0134(199705)28:1<72::aid-prot7>3.0.co;2-l"},
        ),
        (
            "https://doi.org/10.1002/(sici)1099-1387(199805)4:3%3c147::aid-psc136%3e3.0.co;2-c",
            {"doi": "10.1002/(sici)1099-1387(199805)4:3<147::aid-psc136>3.0.co;2-c"},
        ),
        ("https://doi.org/10.1038%2Fnature14539", {"doi": "10.1038/nature14539"}),
        ("https://www.biorxiv.org/content/10.1101/2022.12.09.519842v2.full.pdf", {"doi": "10.1101/2022.12.09.519842"}),
        ("https://pubs.acs.org/doi/full/10.1021/jacs.1c00001?src=x", {"doi": "10.1021/jacs.1c00001"}),
        ("题名，10.11669/cpj.2020.01.001。", {"doi": "10.11669/cpj.2020.01.001"}),
        ("10.48550/arXiv.1706.03762", {"arxiv": "1706.03762"}),
        ("https://arxiv.org/pdf/1706.03762v7", {"arxiv": "1706.03762"}),
        ("1706.03762", {"arxiv": "1706.03762"}),
        ("arXiv: hep-th/9901001", {"arxiv": "hep-th/9901001"}),
        ("PMID: 34265844", {"pmid": "34265844"}),
        ("Attention is all you need", {}),
        ("A study of 1234.56789 values", {}),
    ],
)
def test_find_ids(text, expected):
    assert find_ids(text) == expected


def test_similarity_ignores_markup_and_punctuation():
    assert similarity("β-Lactamase <i>Inhibitors</i>", "β–lactamase inhibitors") == 1.0
    assert closeness("Broadly applicable protein design", "Broadly applicable protein design by integrating networks") == 0.9
