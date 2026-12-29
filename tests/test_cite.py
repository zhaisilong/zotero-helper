from zotero_helper.cite import bibtex, cite_keys, ris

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


def test_ris_lines():
    lines = ris([ITEM]).splitlines()
    assert lines[0] == "TY  - JOUR" and lines[-1] == "ER  - "
    for line in ("AU  - Žídek, Augustin", "T2  - Science & Medicine", "PY  - 2020", "SP  - 281", "EP  - 292.e6", "DO  - 10.1000/a_b"):
        assert line in lines
    assert all(line[2:6] == "  - " for line in lines)


def test_keys_are_unique_and_a_key_from_zotero_wins():
    chinese = {"itemType": "journalArticle", "title": "细胞图像", "date": "2021", "DOI": "10.16476/j.pibb.2021.0001"}
    keys = cite_keys([ITEM, ITEM, {**ITEM, "extra": "Citation Key: mine2020"}, chinese])
    assert keys == ["zidek2020t", "zidek2020ta", "mine2020", "ref2021jpibb20210001"]


def test_arxiv_papers_keep_their_id_whatever_their_type():
    text = bibtex([{"itemType": "document", "title": "DrugSAGE", "date": "2026", "url": "https://arxiv.org/abs/2605.15461"}])
    assert "eprint = {2605.15461}" in text and "archiveprefix = {arXiv}" in text and "howpublished = {arXiv}" in text
