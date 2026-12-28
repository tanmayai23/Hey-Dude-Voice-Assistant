# Security

Hey Dude can open apps, read files and send messages, so security problems matter here.

## Reporting a problem

Please do not open a public issue. [Report it privately on GitHub](https://github.com/tanmayai23/Hey-Dude-Voice-Assistant/security/advisories/new) with the steps to repeat it. Fixes are made on the `master` branch, which is the only supported version.

## How the app protects you

- **Other websites cannot use it.** The window talks to Python through `localhost:8006`. [Backend/guard.py](Backend/guard.py) refuses every request that does not come from the app's own page.
- **Risky actions wait for your yes.** WhatsApp messages and calls, clean-up, sleep, restart, shutdown and opening files that may run code all ask first. The check is in `run_tool` in [Backend/agent.py](Backend/agent.py), so the AI cannot skip it.
- **Text from outside is treated as information.** After reading a web page, your screen, the clipboard or a file, opening a link or downloading something also needs your yes.
- **Keys and personal data stay out of git.** `.env`, databases, contacts and face data are ignored.

## What it does not protect against

- Programs already running under your Windows account can read the same files as you, including `.env` and your chats.
- Face login is a convenience. A good photo may fool it.
- An AI can still misunderstand you. Read a permission question before you say yes.
