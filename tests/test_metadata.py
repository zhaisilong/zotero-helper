import json

import pytest

from zotero_helper.metadata import Resolver, from_csl, from_landing_page
from zotero_helper.record import item_doi, missing_fields
from zotero_helper.web import NotFound, Unavailable, Web

CROSSREF = {
    "type": "journal-article", "DOI": "10.1021/acs.jmedchem.9b01279", "title": ["β-Lactamase\nInhibitors &amp;amp; <i>more</i>"],
    "author": [{"given": "Concepción", "family": "González-Bello"}, {"name": "The Consortium"}],
    "container-title": ["Journal of Medicinal Chemistry"], "volume": "63", "issue": "5", "page": "1859-1881",
    "published-print": {"date-parts": [[2020, 3, 12]]}, "issued": {"date-parts": [[2019, 9, 26]]},
    "abstract": "<jats:title>Abstract</jats:title><jats:p>Text</jats:p>",
}  # fmt: skip


class Response:
    def __init__(self, status=200, body="", kind="application/vnd.citationstyles.csl+json", url="", headers=None):
        self.status_code, self.ok, self.url = status, status < 400, url
        self.text = body if isinstance(body, str) else json.dumps(body)
        self.content = self.text.encode()
        self.headers = {"Content-Type": kind, **(headers or {})}
        self.encoding = self.apparent_encoding = "utf-8"

    def json(self):
        return json.loads(self.text)


def web(answers):
    """A Web whose session replays answers by the start of the URL; a list is used up in order."""
    client = Web(sleep=lambda seconds: None)
    client.asked = []

    def get(url, **kwargs):
        client.asked.append(url)
        for prefix, answer in answers.items():
            if url.startswith(prefix):
                answer = answer.pop(0) if isinstance(answer, list) else answer
                answer.url = answer.url or url
                return answer
        raise AssertionError(url)

    client.session.get = get
    return client


def test_crossref_record():
    item = from_csl(CROSSREF, "crossref")["item"]
    assert item["title"] == "β-Lactamase Inhibitors & <i>more</i>"
    assert item["date"] == "2020-03-12"  # the issue, not the online date
    assert item["creators"][1] == {"creatorType": "author", "name": "The Consortium"}
    assert item["abstractNote"] == "Text"
    assert missing_fields(item) == ([], [])
    assert from_csl({**CROSSREF, "volume": "Volume 12"}, "crossref")["item"]["volume"] == "12"


def test_chapter_keeps_series_apart_from_book_and_doi_in_extra():
    item = from_csl({"type": "book-chapter", "title": ["U-Net"], "DOI": "10.1007/x_28",
                     "container-title": ["Lecture Notes in Computer Science", "MICCAI 2015"]}, "crossref")["item"]  # fmt: skip
    assert (item["bookTitle"], item["series"]) == ("MICCAI 2015", "Lecture Notes in Computer Science")
    assert item_doi(item) == "10.1007/x_28" and "DOI" not in item


def test_preprint_reports_its_published_version():
    record = from_csl({"type": "posted-content", "title": ["T"], "institution": [{"name": "bioRxiv"}],
                       "relation": {"is-preprint-of": [{"id": "10.1038/S41586-023-06415-8"}]}}, "crossref")  # fmt: skip
    assert record["item"]["repository"] == "bioRxiv"
    assert record["published_doi"] == "10.1038/s41586-023-06415-8"


def test_rate_limit_is_retried():
    client = web({"https://doi.org/": [Response(429), Response(503), Response(body=CROSSREF, url="https://api.crossref.org/v1/x")]})
    record = Resolver(client).by_doi("10.1021/acs.jmedchem.9b01279")
    assert record["source"] == "crossref" and len(client.asked) == 3


def test_unregistered_doi_is_not_found_and_is_not_guessed():
    client = web({"https://doi.org/": Response(404)})
    with pytest.raises(NotFound, match="not registered"):
        Resolver(client).by_doi("10.1038/this-is-fake")
    assert len(client.asked) == 1


def test_auxiliary_source_fills_only_empty_fields():
    main = {k: v for k, v in CROSSREF.items() if k not in {"volume", "page"}}
    openalex = {"doi": "https://doi.org/10.1021/acs.jmedchem.9b01279", "title": "Other title", "type": "article",
                "biblio": {"volume": "63", "first_page": "1859", "last_page": "1881"}, "authorships": []}  # fmt: skip
    client = web(
        {"https://doi.org/": Response(body=main, url="https://api.crossref.org/x"), "https://api.openalex.org/": Response(body=openalex)}
    )
    record = Resolver(client).by_doi("10.1021/acs.jmedchem.9b01279")
    assert record["filled"] == {"volume": "openalex", "pages": "openalex"}
    assert record["item"]["title"].startswith("β-Lactamase")


def test_auxiliary_source_for_another_doi_is_ignored():
    main = {k: v for k, v in CROSSREF.items() if k != "volume"}
    client = web(
        {"https://doi.org/": Response(body=main), "https://api.openalex.org/": Response(body={"doi": "https://doi.org/10.1/other"})}
    )
    assert Resolver(client).by_doi("10.1021/acs.jmedchem.9b01279")["filled"] == {}


PAGE = """<meta name="citation_title" content="外泌体研究进展"><meta name="citation_author" content="王鑫, 陈曦">
<meta name="dc.identifier" content="doi:10.11669/cpj.2020.01.001"/><meta name="dc.relation.ispartof" content="中国药学杂志"/>
<meta name="prism.volume" content="55"><meta name="dc.citation.spage" content="1"/><meta name="dc.citation.epage" content="7"/>
<meta name="dc.date" content="2020-01-08"/>"""


def test_landing_page_with_status_200_is_read_by_its_tags():
    client = web({"https://doi.org/": Response(body=PAGE, kind="text/html;charset=utf-8", url="https://journal.example/x")})
    record = Resolver(client).by_doi("10.11669/cpj.2020.01.001")
    item = record["item"]
    assert record["source"] == "landing page"
    assert (item["publicationTitle"], item["volume"], item["pages"], item["date"]) == ("中国药学杂志", "55", "1-7", "2020-01-08")
    assert [c["name"] for c in item["creators"]] == ["王鑫", "陈曦"]


def test_landing_page_about_another_doi_or_without_tags_is_refused():
    with pytest.raises(Unavailable, match="another DOI"):
        from_landing_page(PAGE, "10.11669/cpj.2020.01.002")
    with pytest.raises(Unavailable, match="no citation tags"):
        from_landing_page("<html><title>Forbidden</title></html>", "10.1/x")


def test_article_page_is_read_when_the_metadata_service_is_down():
    page = Response(body=PAGE, kind="text/html;charset=utf-8", url="https://journal.example/x")
    client = web({"https://doi.org/": [Response(503)] * 4 + [page]})
    assert Resolver(client).by_doi("10.11669/cpj.2020.01.001")["source"] == "landing page"


def test_chapter_is_read_in_full_from_crossref():
    short = {"type": "book-chapter", "title": "U-Net", "DOI": "10.1007/x_28", "container-title": "Lecture Notes in Computer Science"}
    full = {**short, "title": ["U-Net"], "container-title": ["Lecture Notes in Computer Science", "MICCAI 2015"]}
    client = web({
        "https://doi.org/": Response(body=short, url="https://api.crossref.org/v1/works/x/transform"),
        "https://api.crossref.org/works/": Response(body={"message": full}, kind="application/json"),
    })  # fmt: skip
    assert Resolver(client).by_doi("10.1007/x_28")["item"]["bookTitle"] == "MICCAI 2015"


def test_auxiliary_source_stands_in_and_says_so():
    openalex = {"doi": "https://doi.org/10.7503/cjcu20200311", "title": "T", "type": "article", "authorships": []}
    client = web(
        {"https://doi.org/": Response(403, url="http://www.cjcu.jlu.edu.cn/x"), "https://api.openalex.org/": Response(body=openalex)}
    )
    record = Resolver(client).by_doi("10.7503/cjcu20200311")
    assert record["source"] == "openalex" and "registry gave no metadata" in record["warnings"][0]


def test_title_search_orders_by_closeness_and_strips_filter_syntax():
    works = [
        {"title": "Reply to: Deep, learning", "type": "article"},
        {"title": "Deep, Learning!", "type": "preprint", "doi": "https://doi.org/10.1000/X"},
    ]
    client = web({"https://api.openalex.org/works": Response(body={"results": works})})
    sent = {}
    get = client.session.get
    client.session.get = lambda url, **kwargs: sent.update(kwargs["params"]) or get(url, **kwargs)
    records = Resolver(client).by_title("Deep, learning!")
    assert sent["filter"] == "title.search:Deep learning"
    assert [(r["item"]["title"], r["similarity"]) for r in records][0] == ("Deep, Learning!", 1.0)
    assert records[0]["item"]["DOI"] == "10.1000/x"


def test_a_failing_auxiliary_source_is_reported():
    main = {k: v for k, v in CROSSREF.items() if k != "volume"}
    client = web({"https://doi.org/": Response(body=main), "https://api.openalex.org/": Response(401)})
    record = Resolver(client).by_doi("10.1021/acs.jmedchem.9b01279")
    assert record["item"]["title"] and "HTTP 401" in record["warnings"][0]

    client = web({"https://doi.org/": Response(403), "https://api.openalex.org/": Response(401)})
    with pytest.raises(Unavailable, match="HTTP 403.*HTTP 401"):
        Resolver(client).by_doi("10.7503/cjcu20200311")
