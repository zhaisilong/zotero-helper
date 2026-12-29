"""Download PDFs from arXiv, the one source where every paper is open to everyone."""

from __future__ import annotations

from pathlib import Path

from .web import NotFound, Unavailable, Web

# arXiv sets this host aside for programs
SOURCE = "https://export.arxiv.org/pdf/"
INTERVAL = 1.0


def arxiv_url(arxiv: str) -> str:
    return f"https://arxiv.org/pdf/{arxiv}"


def arxiv_pdf(web: Web, arxiv: str) -> bytes:
    """The latest version of the paper."""
    try:
        content = web.get(f"{SOURCE}{arxiv}", interval=INTERVAL).content
    except NotFound as error:
        raise NotFound(f"arXiv has no PDF for {arxiv}", error.host) from error
    if not content.startswith(b"%PDF-"):
        raise Unavailable(f"arXiv answered with something other than a PDF for {arxiv}")
    return content


def save_arxiv_pdf(web: Web, arxiv: str, directory: Path) -> tuple[Path, bool]:
    """(path, downloaded). A file that is already there is kept."""
    path = directory / f"{arxiv.replace('/', '_')}.pdf"
    if path.exists():
        return path, False
    content = arxiv_pdf(web, arxiv)
    directory.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".part")
    temporary.write_bytes(content)
    temporary.replace(path)
    return path, True
