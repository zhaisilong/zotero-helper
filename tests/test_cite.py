from zotero_helper.cite import bibtex, cite_keys, fill_citation

ITEM = {
    "itemType": "journalArticle", "title": "T cell response to SARS-CoV-2 & N3 at 5% <i>in vivo</i>",
    "creators": [{"creatorType": "author", "firstName": "Augustin", "lastName": "Žídek"}, {"creatorType": "author", "name": "WHO & Partners"}],
    "date": "2020-05-01", "publicationTitle": "Science & Medicine", "volume": "1", "pages": "281-292.e6", "DOI": "10.1000/a_b",
}  # fmt: skip


def test_bibtex_escapes_and_protects_names():
    text = bibtex([ITEM])
    assert text.startswith("@article{zidek2020t,")
    assert r"title = {{T} cell response to {SARS-CoV-2} \& {N3} at 5\% \textit{in vivo}}" in text
    assert r"author = {Žídek, Augustin and {WHO \& Partners}}" in text
    assert "pages = {281--292.e6}" in text
    assert "doi = {10.1000/a_b}" in text  # identifiers stay as they are
    assert text.count("{") == text.count("}")


def test_keys_are_unique_and_a_key_from_zotero_wins():
    chinese = {"itemType": "journalArticle", "title": "细胞图像", "date": "2021", "DOI": "10.16476/j.pibb.2021.0001"}
    keys = cite_keys([ITEM, ITEM, {**ITEM, "extra": "Citation Key: mine2020"}, chinese])
    assert keys == ["zidek2020t", "zidek2020ta", "mine2020", "ref2021jpibb20210001"]


def test_arxiv_papers_keep_their_id_whatever_their_type():
    text = bibtex([{"itemType": "document", "title": "DrugSAGE", "date": "2026", "url": "https://arxiv.org/abs/2605.15461"}])
    assert "eprint = {2605.15461}" in text and "archiveprefix = {arXiv}" in text and "howpublished = {arXiv}" in text


def test_export_does_not_mix_arxiv_revisions():
    paper = {"itemType": "preprint", "url": "https://arxiv.org/abs/1706.03762v1"}
    lookup = {"itemType": "preprint", "archiveID": "arXiv:1706.03762v2", "title": "Second revision"}
    assert fill_citation(paper, {"item": lookup}) == (paper, {})


def test_conference_name_fills_a_missing_venue_without_changing_an_existing_one():
    paper = {"itemType": "conferencePaper", "DOI": "10.1000/paper"}
    record = {"item": {**paper, "conferenceName": "An event"}, "source": "crossref"}
    copy, filled = fill_citation(paper, record)
    assert "conferenceName" not in paper and filled == {"conferenceName": "crossref"}
    assert "booktitle = {An event}" in bibtex([copy])
    original = {**paper, "conferenceName": "Original venue"}
    record["item"]["proceedingsTitle"] = "Different venue"
    assert fill_citation(original, record) == (original, {})


def test_shared_pmid_allows_bibliography_fields_only():
    item = {"itemType": "journalArticle", "extra": "PMID: 123", "title": "Custom"}
    lookup = {**item, "title": "Changed", "extra": "PMID: 123\nCitation Key: changed", "citationKey": "wrong", "tags": ["x"], "volume": "7"}
    copy, filled = fill_citation(item, {"item": lookup})
    assert copy == {**item, "volume": "7"} and filled == {"volume": "lookup"}
