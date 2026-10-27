## What and why

Closes #

## How it was tested

- [ ] `uv run pytest -q` (paste the summary line):
- [ ] `uv run ruff check . && uv run ruff format --check . && uv run mypy`
- [ ] Reference-TIFF tests run locally (if TIFF/prepress code changed):
- [ ] CLI tried by hand (command):

## Checklist

- [ ] Acceptance criteria of the linked issue are met
- [ ] No customer images, reference TIFFs, weights, run outputs or secrets added (`python scripts/check_tracked_files.py`)
- [ ] No paid API calls made; hosted code skips cleanly without keys
- [ ] New models/libraries have a licence record (commercial use checked)
- [ ] CLI commands and options stay compatible, or the change is documented in the README
- [ ] Docs / ADRs updated if behaviour or a decision changed
- [ ] `SPEC.md` not edited (product changes are proposed separately)
