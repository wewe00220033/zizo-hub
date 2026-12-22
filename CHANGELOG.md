# Changelog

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
