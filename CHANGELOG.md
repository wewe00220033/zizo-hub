# Changelog

## 1.12.2 - 2026-12-27

- **Small window: X goes back to the big window** instead of closing the program, so Telegram reminders keep running. X on the big window closes the program, as before.

## 1.12.1 - 2026-12-27

- **Telegram: a new bot answers again.** The number of the last message read was kept from the previous bot, so messages to a new bot could be ignored. It is now kept per bot.
- **Telegram: one listener only.** Saving a token or the settings could leave the old listener running next to the new one, which caused HTTP 409 and could repeat reminders.
- Telegram errors say what to do instead of showing only a number.
- Telegram window: Enter sends the question to the local assistant, the answer names the model that wrote it, and a note says that it appears there only. The token field has the same size as the others.

## 1.12.0 - 2026-12-27

- **Relations.** Link tasks, ideas, decisions, recipes and prompts: "blocked by", "came from", "solved by" or "related to". Both sides show the link in their details, and a click opens the other item. Archiving one side never breaks the other. A task made from an idea is linked to it without any work from you. Circles of "blocked by" are refused.
- **Map.** A new screen draws those links and nothing else, right to left, without any outside library. It works with the mouse and the keyboard.
- **Local suggestions.** Possible duplicates and related items, found by comparing words on your computer. Link, merge, leave for later, or dismiss for good. A merge loses nothing: the other item is archived whole and can be brought back.
- **Small window.** Today's tasks and quick add in a small window above other programs. It remembers its place while the app is open.
- **For agents.** `next_task` skips a task blocked by unfinished work and says why. The new `link_items` links two items, and can undo only links an agent made. The copied task card lists the task's relations, masked like the rest.
- Narrow windows: the top bar shows the full name of the open screen.
- `.gitignore` now also covers `prompts.json`, `relations.json`, `telegram_state.json` and `exports/`.
- Existing data needs no change. Links live in `relations.json`, which is created with the first one.

## 1.11.1 - 2026-12-26

- The window opens maximized.

## 1.11.0 - 2026-12-26

- **Copy a task's context.** One click on any task, or in its details, copies a short card to paste into any agent: number, title, state, project and its folder, app, chat and Session ID, links, finished and remaining branches, the last note and the last evidence, and how to read the rest with `list_tasks`. Anything that looks like a key, a token or a password is masked. The card replaces the "continue this task" message in the Copy menu.
- **Prompts.** A new screen for text you send often, grouped by provider and port, with search, tags, and one-click copy of the exact text. Prompts live in `prompts.json`, which is created with the first prompt. Recipes are unchanged.
- Existing data needs no change.

The versions below were not released on their own. Their changes are part of 1.11.0.

### From 1.10.1

- Change or clear the Telegram bot token, and edit the chat ID, inside the app.

### From 1.10.0

- **Telegram, optional and off by default.** Reminders that repeat every few hours with quiet hours, and short commands from your own chat. Changes wait for `/confirm`.
- **Assistant, optional and off by default.** Answers free questions through a model server you run on this computer and list in `settings.json`. No model or address is built in.
- **Projects strip** above the tasks, with links and prompts for each project, and a number for each task inside its project.
- **Due time** next to the due day.
- Clearer colors for states, apps and projects, and submenus that open on hover.

## 1.9.0 - 2026-12-23

- **Ideas.** A new screen for thoughts that are not tasks yet. Add one there or from quick add, turn it into a task with one click, or archive it. The task keeps the idea's notes and section. Agents can only propose an idea (`propose_idea`); turning it into a task is yours.
- **Due dates, if you want them.** A day on any task, set from the dots button, the details or quick add. "Today" lists what is due today or late, in the tasks screen, in quick add and in the review report. A finished or archived task never shows there.
- **Next task for agents.** `next_task` returns the open task to work on now: highest priority, then oldest. It skips tasks that are postponed, finished, already in progress, or waiting for something, and it changes nothing.
- **Waiting for.** A task can say what it waits for. It clears by itself when work starts or the task is finished.
- `add_task` and `update_task` take `due` and `waiting_for`.
- Existing data needs no change. Ideas live in `ideas.json`, which is created with the first idea.

## 1.8.0 - 2026-12-23

- **History of a task.** The details window can show what changed in a task, when, and who did it, newest first. It is read from `changes.ndjson` only when you open it, and it updates while it is open. Nothing new is stored.

## 1.7.0 - 2026-12-23

- **Projects.** Every task can belong to a project. The new Projects screen shows projects with open tasks first, with their counts; the rest are folded below. Open a project to see its tasks, open its folder, or add a task to it. Project files stay where they are: nothing is copied or moved.
- **Which app and which chat.** A task remembers the app (OpenCode, Claude Code, Antigravity and so on), the chat's name and its Session ID, for the last chat that started working on it.
- **Agents do not have to write any of that.** The connector learns it from the editor: OpenCode sends its Session ID with each call, and Claude Code gives it to the connector when it starts. The project comes from the open folder. The chat's name is read from the editor's own files on your computer, read only. What an agent writes itself always wins.
- **Quick actions** on every task, from the dots button or a right click: pin, rename, copy (Session ID, chat name, Project ID, or a ready "continue this task" message for any agent), move to a project or a section, export as text or a file, and archive.
- **Archive instead of delete.** An archived task leaves the lists and the counts, stays in the file, and comes back with one click. An agent can archive a task only with a written reason.
- Search finds tasks by project, app, chat name, Session ID and branches too, and says when there are more results under another state.
- `list_tasks` takes `project` and `app`. `add_task` and `update_task` take `project`, `app`, `session_id`, `session_title` and `pinned`; `update_task` also takes `archived`.
- `settings.json` can name the program that writes to the inbox: `{"inbox_app": "Telegram"}`.
- Existing data needs no change. Older versions can still read the file and keep the new fields when they save.

## 1.6.0 - 2026-12-22

- A new look with depth: cards on a soft background, thin borders, light shadows and glass menus, in both the dark and the light theme.
- Each kind of button has its own look and icon: gold for the main action, blue to start, green to finish or approve, quiet for the rest. Archive turns red only under the pointer.
- Short, soft motion (about 0.2 seconds): the selected section slides, cards move to their new place, a circle pops when its state changes, progress bars grow, and windows, menus and branches open and close gently. An outside update sends one light pulse.
- No motion at all when animations are turned off in Windows.
- The circle for "in progress" is half filled with a turning ring, and "not started" is a plain empty circle.
- A finished branch shows its start hour and its end hour, not only the end.
- The narrow window shows more of the list: search and filters share one line, and the states are circles with their counts.
- The title bar and the scroll bar match the app's theme (title bar colours need Windows 11).
- No new files, no libraries, and the data files did not change.

## 1.5.0 - 2026-12-22

- "Working on it now": a new state for tasks and branches. Every task and branch has a circle: dashed for not started, half filled and turning for in progress, a check mark for done.
- Start and end hours, and how long it took, for tasks and for each branch. Older items without a saved hour stay without one, unless the change log has the real time.
- Branches are a strip that opens and closes, with the count, the percentage and a progress bar.
- One place to change a task's state: press its circle. The button beside it is only the next step (start, done, tested).
- Mixed Arabic and English text reads correctly from right to left, including file names, ports such as `:8080` and text you are still typing.
- Larger text, one meaning for each colour in both themes, and a cleaner narrow window with a "More" menu.
- Agents can mark a task `in_progress` and send `start_steps`. In the data file such a task is still `open` with a `started_at`, so 1.4 can read it.

## 1.4.0 - 2026-12-22

- Branches: split a task into steps and tick them one by one. Progress is counted from them, and the app offers to close the task after the last one.
- The time is saved and shown next to the date, for example "22 December, 1:44 PM". Dates saved by older versions stay as they are, without a made-up time.
- The connector now asks agents to record real work without being told, to look for the task first, and to list its branches.
- An agent cannot add a second open task with the same title, or close a task that still has open branches.
- Tasks added by an agent show its name.
- OpenCode: the setup example now has `"codemode": false`. Without it, newer versions hide the tools from the model.
- Data files from 1.3 work as they are.

## 1.3.0 - 2026-12-22

- "Done" is now either tested or not tested, in the app, the report and the connector. Tasks closed before this version stay undecided until you mark them.
- Collection tasks with a target, items and automatic progress.
- Your own sections and task types, with filters.
- Several links and dated notes per task. Links that contain a password or token are refused.
- Quick add with `Ctrl+K`.
- Changes made by agents show up within about 3 seconds and light up. What you are typing is kept.
- Data files from 1.2 work as they are. New fields are only written to a task when you use them.

## 1.2.0 - 2026-12-22

First public version.

- Runs as its own Windows app (WebView2), with a Start menu entry, one window at a time, and an uninstaller.
- Data lives in its own folder, separate from the program.
- Add and archive folders from the app.
- MCP connector as a stand-alone `zizo-hub-mcp.exe`, for people without Python.
