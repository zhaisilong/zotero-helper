import json

import pytest
from fake_zotero import FakeZotero

from zotero_helper.cli import main


@pytest.fixture
def zotero(monkeypatch):
    fake = FakeZotero()
    monkeypatch.setenv("ZOTERO_URL", fake.url)
    # A system proxy must not get in the way of localhost
    monkeypatch.setenv("http_proxy", "http://127.0.0.1:9")
    fake.put(
        "ALPHAFLD", title="Highly accurate protein structure prediction with AlphaFold", DOI="10.1038/S41586-021-03819-2",
        date="2021-08-26", publicationTitle="Nature", volume="596", pages="583-589",
        creators=[{"creatorType": "author", "firstName": "John", "lastName": "Jumper"}],
    )  # fmt: skip
    yield fake
    fake.server.shutdown()


@pytest.fixture
def run(capsys):
    def call(*args):
        code = main(list(map(str, args)))
        return code, json.loads(capsys.readouterr().out)

    return call
