# Contributing

You need Windows and Python 3.12. `scripts\build_windows.ps1` sets up `.venv`, runs the tests and builds the ZIP.

| Task | Command |
|---|---|
| Open the window without the game | `.venv\Scripts\python scripts\demo.py` |
| Run the tests | `.venv\Scripts\python -m pytest -n 6` |
| Regenerate set and stat tables | `.venv\Scripts\python scripts\make_data.py` |

Rules that keep the scanner safe and trustworthy:

- It takes screenshots and presses the D-pad. Nothing else: no other buttons, no mouse input, no reading or changing of
  the game's memory, files or network traffic.
- It never guesses. Text that cannot be read with certainty is flagged for the user.
- A scan counts as complete only when there is evidence that every row was visited.

**A new set came out?** The app finds it by itself. To build it in, add its name to `scripts/make_data.py`, then run that and
`scripts/make_languages.py`.

**Does your language work?** `tests/test_languages.py` redraws real cards in every language. A real `crops` picture from the game
is worth much more: please attach one to an issue.

**Releasing:** raise the version in `src/zzz_inventory_scanner/__init__.py` and `pyproject.toml`, describe it in
`CHANGELOG.md`, then push a tag such as `v0.3.0`. GitHub builds a draft release to check and publish.
