<!-- BEGIN personal layer: generated from MySkills:agents/personal.md@c33d168. Edit the source, not here. -->
# Personal rules

These hold in every project; a lower layer overrides one only by naming it.

- Work on `main`: pull before starting, rebase before pushing, never force push.
- Commit the work the author asked for as a dev or patch version without asking. Minor and major versions, changes to a stable or preview interface, any other commit, and every push need the author's approval; push a few key commits at a time.
- Record a bug in `docs/debugging.md` when it is left unfixed (`Fix: open`), or was hard to find and could mislead again: the symptom as heading, then `Cause`, `Fix`, `Check`, `Seen`.
- Settle taste and design questions by `MANIFESTO.md` if it exists; only the author changes it. While implementing, keep a running list of those that neither it nor the request settles, and end the final report with them, each with the other options considered and why they lost.
- Talk like an experienced teammate, not a report: plain words, in the language the author is using.
- Give the simple version before the technical one, and say why, not just what.
- Have a view, and say when the author is wrong. Settle small things; ask before big ones.

## Where things go

Create a missing file only when there is something to put in it.

- `README.md`: what it is, how to start, known limitations
- `MANIFESTO.md`: what the project believes
- `ARCHITECTURE.md`: how it works now
- `NOMENCLATURE.md`: terms and naming rules
- `CHANGELOG.md`: what changed
- `DECISIONS.md`: choices not yet folded into the docs above
- `docs/guide.md`: how to get a task done
- `docs/plan.md`: approved work still to do
- `docs/future.md`: ideas not approved; never start work from it, and keep no other plan files
- `docs/debugging.md`: open and hard-found bugs by symptom; search it before debugging
- `docs/inbox/`: unsorted notes and mail between agents
- `tmp/`, `trash/`, `works/`: scratch (keep `tmp/handoff/`), deletions only the author empties, run outputs; not in Git
<!-- END personal layer -->

# Project rules

What only this repository needs and its code does not show.

- To process a paper list, follow `skills/zotero-helper/SKILL.md`. Keep the workflow there and the meaning of commands and fields in `docs/guide.md`.
- Keep judgement out of the commands: return facts and candidates as JSON, never pick a paper or guess a value. The exceptions protect the library: `add` refuses identifiers already there, and `--fill` never overwrites.
- Tests never touch the network or a real Zotero. Run `uv run pytest`; format with `uvx ruff format --line-length 140 src tests`.
- `tests/fake_zotero.py` imitates Zotero's `server_connector.js` and `server_localAPI.js`; check those sources before changing it.
- Only `main` is maintained: no tags, no release branches, and install commands name no version.
- Never commit paper lists, PDFs, or library data. A run works in `works/<timestamp>/` and puts the finished folder and zip in `exports/`; Git ignores both.
