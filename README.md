# Zizo Hub

[العربية](README.ar.md)

A small Windows app that keeps your tasks, decisions, recipes and project folders in one place on your own computer, and lets AI coding agents (Claude Code, OpenCode, Antigravity, or anything that speaks MCP) read and update them.

Agents can **suggest** a rule about you. Only you can **approve** it, by pressing a button in the app.

The interface is in Arabic (Egyptian). An English interface is wanted: see [CONTRIBUTING.md](CONTRIBUTING.md).

![Zizo Hub with example data](docs/screenshot.png)

## What it does

- **Tasks:** open, in progress, deferred, missed, or done. Press the circle beside a task to change its state. "Done" comes in two kinds: **done and tested**, and **done but not tested**. An agent cannot mark a task as tested without writing what it tried.
- **Branches:** split a task into steps, each with its own circle: not started, in progress, done. The count and the progress bar follow.
- **Collection tasks:** set a target such as "20 sites", add items one by one, and the progress bar fills itself.
- **Projects:** see which project each task belongs to. Projects with open tasks come first, with their counts. The app only points at your folders; it never copies or moves their files.
- **App and chat:** each task shows the app and the chat that last worked on it. Search by chat name or Session ID, and copy a ready message that lets any agent continue the task.
- **Quick actions:** pin, rename, copy, move, export or archive a task from the dots button or a right click.
- **Sections and types:** make your own lists and filter by them. Each task can also hold several links and dated notes.
- **Quick add:** `Ctrl+K` adds a task or an idea, or closes a task, from anywhere in the app.
- **Ideas:** a place for thoughts that are not tasks yet. One click turns an idea into a task.
- **Relations:** link tasks, ideas, decisions, recipes and prompts: "blocked by", "came from", "solved by" or "related to". Both sides show the link, and a click opens the other item. Archiving one side never breaks the other.
- **Map:** a picture of those links and nothing else. Drag it, zoom it, or walk through it with the arrow keys, and open any card.
- **Suggestions:** possible duplicates and related items, found by comparing words on your own computer. Link them, merge them, leave them for later, or dismiss them for good. A merge moves branches, notes, links and evidence to the item you keep, and archives the other one whole.
- **Small window:** today's tasks and quick add in a small window that stays above other programs. One button, or X, switches back.
- **Due dates:** optional. "Today" shows what is due today or late.
- **Date and time:** when a task and each branch started and ended, how long it took, and which agent added it.
- **Task context:** one click copies a short card (state, project, chat, branches, relations, links, last note) to paste into any agent. Anything that looks like a key or a password is masked.
- **History:** open a task's details to see what changed, when, and who did it.
- **Live updates:** when an agent adds or changes something, it appears within seconds and lights up briefly.
- **Memory and decisions:** facts and rules you want agents to follow. Everything an agent proposes waits for your approval, and only approved notes are given to agents by default.
- **Recipes:** steps that worked once, ready to copy to an agent next time.
- **Prompts:** text you send often, grouped by provider and port, copied exactly with one click.
- **Folders:** open a project folder in Explorer or browse its tree. Files are only highlighted, never run.
- **Review report:** what is open too long, what was missed, what is waiting for you.
- **MCP connector:** eleven tools for agents. It works even when the app window is closed.

## Screenshots

All of them use the made-up data in [examples](examples).

| | |
|---|---|
| **Map of real links** ![Map](docs/map.png) | **Relations in a task's details** ![Relations](docs/relations.png) |
| **Suggestions, compared locally** ![Suggestions](docs/suggestions.png) | **History of a task** ![History](docs/history.png) |
| **Copy a task's context** (the clipboard button) ![Task context button](docs/context.png) | **Prompts** ![Prompts](docs/prompts.png) |
| **Ideas** ![Ideas](docs/ideas.png) | **Small window, always on top** <br> <img src="docs/mini.png" alt="Small window" width="300"> |

Out of the box there is no AI, no account, no cloud and no telemetry: the app listens on `127.0.0.1` only and makes no outside connections. Two optional parts are off until you turn them on (see [Telegram and the assistant](#telegram-and-the-assistant-optional)).

## Install

Needs Windows 10 or 11 (64-bit). Microsoft WebView2 is already part of Windows 11.

1. Download `ZizoHub-<version>-windows-x64.zip` from the Releases page and extract it.
2. Double-click `install.cmd`. It adds Zizo Hub to the Start menu, the desktop and "Installed apps", for your user only.

You can also skip step 2 and run `ZizoHub.exe` directly.

The program is not code-signed, so Windows SmartScreen may warn the first time. If you prefer, build it yourself from this source.

To remove it, use Windows Settings > Apps. Your data stays where it is.

## Connect an agent

Use the full path of `zizo-hub-mcp.exe` in the folder where the program is installed (`%LOCALAPPDATA%\Programs\ZizoHub`).

**Claude Code**

```
claude mcp add --scope user zizo-hub -- "C:\path\to\zizo-hub-mcp.exe"
```

**Antigravity** (`~/.gemini/config/mcp_config.json`), and most other clients:

```json
{ "mcpServers": { "zizo-hub": { "command": "C:\\path\\to\\zizo-hub-mcp.exe", "args": [] } } }
```

**OpenCode** (`~/.config/opencode/opencode.json`):

```json
{ "mcp": { "servers": { "zizo-hub": { "type": "local", "command": ["C:\\path\\to\\zizo-hub-mcp.exe"], "codemode": false } } } }
```

Keep `"codemode": false`. Without it, newer OpenCode versions hide the tools behind a code step, and most models never find them.

The connector tells agents to record real work without being asked. Some models still skip it. A line in your own `CLAUDE.md`, `AGENTS.md` or `GEMINI.md` helps:

```
Before real work, call list_tasks in zizo-hub. Record every multi-step or postponed task there with its branches, and update it as soon as its state changes.
```

Running from source? Use `python` as the command and the path of `app\hub_mcp.py` as its argument.

| Tool | What it does |
|---|---|
| `list_tasks`, `add_task`, `update_task` | Read, add and update tasks, with their branches, notes, links and collected items. A second open task with the same title is refused |
| `next_task` | The open task to work on now: highest priority, then oldest. Skips what is postponed, in progress, waiting for something, or blocked by a task that is not finished, and says why |
| `link_items` | Link two items, or undo a link an agent made. Links you made are yours to undo |
| `propose_idea` | Suggest an idea. Only you can turn it into a task |
| `list_memory` | Approved notes, unless the agent asks for others, which are marked as not approved |
| `propose_memory` | Suggest a note. It is always saved as pending |
| `add_recipe` | Save steps that worked |
| `get_review_report`, `list_paths` | Read only |

There is no tool to approve or delete anything. An agent can archive a task (hide it, never erase it) only with a written reason, and you can bring it back with one click.

**Project, app and chat are filled in by the connector.** The app is the client's name, and the project is the open folder. The Session ID comes from OpenCode with each call, and from Claude Code when it starts the connector. The chat's name is read from the editor's own files on your computer (`opencode.db` for OpenCode, the chat's `.jsonl` file for Claude Code), read only. With other clients the agent can send `project`, `session_id` and `session_title` itself.

## Your data

Plain JSON files in a folder of their own, by default `ZizoHub` in your user folder. To use another folder, pick one of these (the first one found wins):

1. `--data-dir D:\MyHub` when starting the app or the connector
2. the `ZIZO_HUB_DATA` environment variable
3. a `config.json` next to the program: `{"data_dir": "D:/MyHub"}`. `install.ps1 -DataDir D:\MyHub` writes it for you, and the app and the connector both read it

| File | Content |
|---|---|
| `tasks.json`, `ideas.json`, `memory_notes.json`, `recipes.json`, `prompts.json`, `paths.json` | What you see in the app |
| `relations.json` | Links between items, and the suggestions you dismissed or left for later. Created with the first one |
| `references.json` | Optional reading list, edited by hand |
| `changes.ndjson` | Every change, before and after, and which agent made it. Only ever added to |
| `exports/` | Tasks you exported to a file |
| `backups/` | The previous version of each file, plus the first one of each day |
| `inbox.md` | Optional. Another program (a voice bot, a script) can drop tasks here for you to accept |

An inbox line looks like this. The code at the end prevents duplicates; the date is optional:

```
- [ ] Call the supplier — 2026-01-31 09:00 `V-1a2b3c4d`
```

To use another inbox name, put `{"inbox": "my-inbox.md"}` in `settings.json` in the data folder. Add `"inbox_app": "Telegram"` to show which program the tasks came from.

The [examples](examples) folder has made-up data to try.

## Telegram and the assistant (optional)

Both are off by default. Turn them on from "Telegram والمساعد" at the bottom of the side bar.

- **Telegram** sends reminders for the tasks you choose, and answers `/tasks`, `/next`, `/add` and a few more from one chat ID, yours. Adding or finishing a task waits for `/confirm`. While it is on, the app talks to `api.telegram.org`, so task titles and project names you ask for go through Telegram. The bot token is encrypted with your Windows account and kept outside the data folder.
- **The assistant** answers free questions, using a model server you already run on this computer. It sends that server your question with a summary of your projects, tasks and approved notes. If that server passes requests on to a cloud model, the summary goes there too. It can suggest a change, never make one without `/confirm`.

The app does not come with a model. List yours in `settings.json`; they are tried in order, and only addresses on this computer are accepted:

```json
{"assistant_routes": [{"name": "local", "url": "http://127.0.0.1:8080/v1/chat/completions", "model": "my-model", "timeout": 30}]}
```

## Run from source

Python 3.12 or newer, on Windows. The core has no dependencies:

```
python app/hub.py                              # opens in your browser
python -m unittest discover tests              # all tests
```

For the app window: `pip install pywebview`, then `python app/desktop.py`.

To build the program and the zip:

```
powershell -ExecutionPolicy Bypass -File packaging\build.ps1
```

## How it is built

| File | Role |
|---|---|
| `app/hub.py` | Data, saving, local server. Python standard library only |
| `app/suggest.py` | Word comparison behind the suggestions. Reads and writes nothing |
| `app/index.html` | The whole interface, no framework |
| `app/hub_mcp.py` | The MCP connector |
| `app/desktop.py` | The window: [pywebview](https://pywebview.flowrl.com) on Microsoft WebView2 |

Each save takes a lock shared by the app and all agents, re-reads the file, changes one item, keeps a backup, and replaces the file in one step.

## Safety limits

The connector cannot approve notes. But an agent that can edit any file on your computer can also edit these JSON files directly. If it changes an approved note, or marks a new one as approved without the approval stamp, the app shows it as pending again. A determined program could forge that stamp. See [SECURITY.md](SECURITY.md).

## Roadmap

An English interface comes next. See [ROADMAP.md](ROADMAP.md).

## License

[MIT](LICENSE). Libraries included in the Windows build keep their own licenses, listed in `THIRD_PARTY_LICENSES.txt` in the download.
