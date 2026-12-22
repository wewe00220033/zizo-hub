# Changelog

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
