# GitHub "About" and topics for `Bsh13lder/Roost`

Drafts for the owner to approve. Nothing here is applied; the owner sets the About line and topics on GitHub.

Current About: "Personal AI team for Claude users: each bot gets its own computer. Self-hosted, encrypted at rest.
Public beta."
Current topics: ai-agents, claude, computer-use, fastapi, flutter, personal-assistant, self-hosted, small-business.

## About line (350 characters or fewer)

**Option C (recommended, 2026-12-04)**, matching the new README. It leads with free and private, then says what the
bots do:

> Your own private AI assistant, free and open source. It lives on your Mac, not in a cloud: tasks, money, notes,
> reminders and files, encrypted at rest. Every bot gets its own computer and browser to do real work, and paying,
> sending or deleting always asks you first. Runs on your Claude subscription. Public beta.

**Option A**, 292 characters. It leads with the person and the privacy, then says the bots are strong:

> A private AI assistant on your own Mac. Bots keep your tasks, money, notes and files in order, and each has its own
> computer: a browser, a workspace to write and run programs, routines that work while you're away. Self-hosted,
> encrypted at rest, on your Claude subscription. MIT. Public beta.

**Option B**, 285 characters. It leads with the bots doing real work and the one safety rule:

> Self-hosted AI bots for Claude users. Each bot gets its own computer and does real work: browses, fills forms,
> writes and runs programs, follows routines and reports back. Your records stay on your Mac, encrypted at rest.
> Paying, sending and deleting always ask you first. Public beta.

Why A: the owner's own description of Roost starts with "a personal assistant for when you don't want to share your
files with AI", and GitHub's About line is the first thing a visitor reads. A says that first and still names every
strong part (browser, programs, routines). B is a good fit if the owner would rather be found by people searching for
agents that act.

## Topics (20, lowercase, hyphenated)

| Topic | Why it fits |
|---|---|
| `ai-agents` | Roost is a team of AI agents (bots) that take actions, not a chat window. |
| `claude` | Bots run on Claude models through the owner's subscription. |
| `claude-agent-sdk` | The gateway talks to Claude through the Claude Agent SDK; people searching for SDK projects find a full one. |
| `computer-use` | Each bot looks at, clicks and types on its own Linux computer's screen. |
| `browser-automation` | A bot browses, fills in forms and signs in on a real Chromium, behind a gate. |
| `personal-assistant` | The first layer of the story: tasks, money, notes, reminders and memory for one person. |
| `self-hosted` | One install on your own Mac, no hosted service, no per-seat fee. |
| `privacy` | Encrypted at rest, the privacy pass, Private mode, granted folders and the Vault. |
| `local-first` | Your records live in a database on your own disk; the phone keeps working offline and syncs later. |
| `encryption` | Every user-content column is AES-GCM with a per-user key. |
| `task-management` | Tasks with steps, reminders, repeats, Kanban and Calendar on the Board. |
| `expense-tracker` | Money in and out, budgets per project, quick expense lines in English and Spanish. |
| `automation` | Routines run on a schedule or when a page changes, and send Reports. |
| `multi-agent` | Bots hand work to each other and meet in Rooms with a coordinator. |
| `fastapi` | The gateway is FastAPI. |
| `react` | The web app is React with TypeScript. |
| `flutter` | The phone app is Flutter. |
| `docker` | The gateway, each bot's computer and each workspace are Docker containers. |
| `macos` | It runs on a Mac; the desk keeper and the voice service are launchd agents. |
| `python` | The server and keeper are a Python package. |

Dropped from the current list: `small-business`. The new README leads with one person's private assistant; a shop
or café is still one of the examples, so the owner may want it back in place of `react` or `python`.
