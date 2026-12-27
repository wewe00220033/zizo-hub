# Contributing

Ideas, bug reports and pull requests are welcome, in Arabic or English. For a big change, open an issue first so we can agree on the direction.

المشاركة بالعربي مرحب بيها: افتح Issue بفكرتك أو المشكلة، ومش لازم تكون مبرمج.

Looking for something to do? See [ROADMAP.md](ROADMAP.md).

## Working on the code

Python 3.12 or newer on Windows. No packages are needed for the core or the tests.

```
python app/hub.py --data-dir C:\Temp\hub-test
python -m unittest discover tests
```

Use a test data folder, not your real one. `examples/data` is made up; copy it before changing anything in it.

## Rules that keep it safe

- `hub.py`, `hub_mcp.py` and `suggest.py` use the Python standard library only. `pywebview` is allowed in `desktop.py` only.
- No telemetry. Outside connections and AI calls only in `telegram_bridge.py` and `local_agent.py`, and only after the user turns them on.
- Nothing is deleted. Items are archived, and every change goes through `Store.change()`, which handles the lock, the backup and `changes.ndjson`.
- The connector never gets a tool that approves, archives or deletes.
- The page writes text with `textContent` only. No `innerHTML`, no inline styles, no outside files.
- Opening and listing folders stays inside the paths saved in `paths.json`.
- Every bug fix or new behaviour comes with a test.

## Wanted: an English interface

The texts are in three places: the label tables at the top of `app/hub.py`, the messages passed to `HubError` in the same file, and the strings in `app/index.html`. A good first step is to move the page's strings into one table per language and set `lang` and `dir` from it. Please open an issue before starting, so two people don't do it at once.

## Privacy

Never attach your real data files, `hub.log`, or screenshots of your own notes to an issue or a pull request.
