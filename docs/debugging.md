# Debugging

## `import zotero_helper` fails in the project's own .venv

- Cause: macOS had marked the `.pth` file in `.venv` as hidden, and Python skips hidden ones, so the editable install is not on the path.
- Fix: open. Not reproduced elsewhere; what sets the mark is unknown.
- Check: `uv run --locked --isolated pytest -q` passes. The installed command is not affected.
- Seen: 2026-12-29, one Mac.
