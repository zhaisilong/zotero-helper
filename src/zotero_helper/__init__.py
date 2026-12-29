"""Check a paper list against Zotero, fill the gaps, and export citations with PDFs."""

__version__ = "0.1.0"


class HelperError(Exception):
    """A problem the user can act on; the CLI prints it without a traceback."""
