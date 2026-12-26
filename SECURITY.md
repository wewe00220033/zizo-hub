# Security

## Reporting a problem

Please use **Security > Report a vulnerability** on the GitHub page, not a public issue. Include the version (`ZizoHub.exe` > Properties > Details) and the steps to reproduce it.

Only the latest version gets fixes.

## What the app protects against

- **Other computers:** the server listens on `127.0.0.1` only.
- **Websites you visit:** requests with a foreign `Host` or `Origin` are refused, and the page has a strict content security policy.
- **Agents using the connector:** they can only suggest notes. Unknown parameters such as `approve` are refused, not ignored. Changes are recorded with the name the agent gives.
- **Opening files:** only folders listed in `paths.json`, with links resolved first. Files are highlighted in Explorer, never run.
- **Telegram, if you turn it on:** only your chat ID is answered, adding or finishing a task needs a one-time code, and the bot token is encrypted with Windows DPAPI and never sent to the page or written to a log.
- **Losing data:** a damaged file is reported and never overwritten, each save keeps the previous version, and a missing `tasks.json` is an error, not a new empty list.

## What it does not protect against

- A program or agent running as you with full access to your files. It can edit the JSON files directly, including forging the approval stamp, or talk to the local server as if it were the page.
- What you send through Telegram or to your own model server once you turn them on. Their privacy rules apply there.
- Someone else using your Windows account. The data files are not encrypted, so do not store passwords or keys in them.
