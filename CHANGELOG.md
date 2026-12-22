# Changelog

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
