# Tester and Technician — design (owner, 2026-11-18)

Status: Technician built 2026-11-18 (live smoke pending); Tester and Servers not built.

## 1. Why

The owner builds software with Claude Code every day and wants Roost to make that safer and more hands-free:

- **A Tester**: Claude Code builds; a Roost bot uses the result like a person, in its own browser, and reports what
  broke. A builder and a separate tester is how a human team works, and a tester that never saw the code does not
  share the builder's wrong assumptions (owner and Fable 5.2 review, 2026-11-18: "A, with changes").
- **A Technician**: a bot that develops code and looks after the owner's servers ("connect to servers, take care of
  them, knows what it is doing"), with Claude Code as its engine, inside its own sealed box.

Small local models can't do this work on a 16 GB machine (owner, 2026-11-18), so Claude stays the engine.

## 2. Owner decisions

- **D1** The Tester is called by Claude Code on the owner's Mac, in the owner's normal Claude Code session. Roost never
  holds that session's login.
- **D2** The Technician runs Claude Code inside its own workspace box, with Claude Code's own permission rules
  ("I trust Anthropic's rules, and its box is safer than my own Mac").
- **D3** The Technician uses the owner's Claude subscription, not an API key (cost; Roost is one person's app).
- **D4** The login is hidden by a relay if that works (§5); if it doesn't, the login goes into the box with the
  safety rules of §6. Settled 2026-11-18: the relay works but Anthropic's terms rule it out, so §6. Testing the Technician against traps (prompt injection, a planted package) comes later.
- **D5** Server keys never enter any bot's box (the standing rule stays for them).
- **D6** The Technician is autonomous: full internet, no host allow list (owner, 2026-11-18: "we are making an
  autonomous assistant; work so the bot doesn't give info away, not to restrict it"). Safety comes from what is *not*
  in the box (§4, §5), not from fencing what it can reach.
- **D7** No special bot or template: any bot becomes a Technician when the owner asks it to connect Claude Code, and
  any bot the owner picks can be the Tester (owner, 2026-11-18: "bots are smart enough").

## 3. The Tester

- **Tester bot** (D7): any bot the owner picks in Settings, with its own Linux computer. It gets a brief in user words only ("this is a
  shop; a new user signs up and buys a shirt"), never the code or the diff.
- **Claude Code reaches it through MCP**: Roost serves a small MCP endpoint on 127.0.0.1 with three tools:
  - `start_test(brief, target)`: returns a test id at once (async, so a long test never hits an MCP timeout).
  - `get_report(id)`: the status, then a short structured report: what it tried, what passed, what broke, each with
    steps, address and screenshot.
  - `screenshot(id, step?)`.
  The endpoint takes a per-install token the owner creates in Settings and can revoke.
- **Independence**: the bot writes its own test plan from the brief first, and reports "things I tried that were not
  asked". It tries a failure twice before reporting it; Claude Code reproduces a report before fixing.
- **Where the app under test runs**: inside the Tester's own workspace box (Claude Code copies or builds it there), never
  on the Mac. The Tester's browser may reach that one box's port while a test is open. No hole to the Mac or the home
  network; the egress proxy and `url_policy` rules stay as they are for everything else.
- **Cost**: tests run on Haiku or Sonnet with a step budget and `look(picture=false)` first.
- **Board**: each broken thing can also land as a task on the Board, so the owner sees it on the phone.
- **Open (owner)**: the "test target" rule. On the app under test, should send, submit and delete clicks run without an
  Allow card (paying still asks, the app must use fake mail and fake payments, and the bot is fenced to that app)? Today
  every such click asks, which makes testing slow.

## 4. The Technician

- **Becoming one** (D7): the owner says so in a bot's chat ("connect Claude Code"); the bot posts one Allow card that
  installs Claude Code in its box; the owner then signs it in from the Mac (§6). "Sign out Claude Code" undoes it.
- **Engine**: Claude Code CLI installed in the Technician's workspace box (Workspace 2: Node, git, gcc, background jobs).
  The bot hands Claude Code a job as a background job (`start_job`), follows it with `job_status`, and reports.
- **Claude Code's rules inside the box**: its own settings file with a deny list for the few things that only do harm
  (for example `rm -rf /`, reading its own login or stand-in file), written by Roost, not editable by the bot.
- **Internet (D6)**: full, like a developer's machine. Its model requests and everything else
  go straight out.
- **Little worth stealing in the box**: only the Claude login (§6), no server keys (Servers below), no Vault passwords, no
  connector keys, no copy of the owner's records. A project copied in holds only what the owner chose to copy.
  Whatever the box can read is something the owner is fine losing.
- **Leak checks**: Roost watches what leaves through its own doors. The Servers runner refuses a request
  that carries a known secret (the owner's emails, phone numbers, card and ID numbers, the privacy pass's list), and a
  diff coming back to the Mac is checked the same way before the owner sees it. Traffic the bot sends straight to the
  internet is encrypted and is not read; that is why the box holds no secrets.
- **Your projects**: the box starts empty. A project gets in by a granted Mac folder copy or a git clone the owner allows;
  changes come back as a diff the owner accepts (as Mac folder edits do today), never by Claude Code writing to the Mac.
- **Servers** (D5): a new Vault section, Servers (host, user, key, sealed and write-only, like Connectors). The bot asks
  Roost to run a command on a server; the keeper runs it; the bot never sees the key.
  - Read commands (status, logs, disk, `docker ps`, "is the site up") run freely, and can be a Routine whose Report
    says only when something is wrong.
  - Every other command is an Allow card showing the exact command and the server.
  - Deleting files or databases, firewall and user changes are the hard floor: they ask in every mode.
  - Every command and its exit code go to the audit (output kept sealed).
- **Live view**: the bot's chat shows Claude Code's steps as the activity pill does today.
- **Tester + Technician**: after a job, the Technician can call the Tester on the result, so the owner gets one Report.

## 5. Step 1: the relay (hide the login)

The real login must not sit in the box: whatever Claude Code can read, a command it is tricked into running can read.

- The owner's real Claude login stays with Roost on the Mac (sealed, like the Vault).
- In the box, Claude Code sends its model requests to a Roost relay (Claude Code's setting for another API address),
  holding only a stand-in token made for that box.
- The relay accepts the stand-in only from that box's network, swaps in the real login, forwards to Anthropic, and can
  cap the Technician's use per day.
- "Sign out Claude Code" deletes the stand-in; the real login never left the Mac.

**Spike first**, before anything else is built:
1. Does Claude Code with a subscription login work through such a relay?
2. Do Anthropic's terms allow it for one person's own use?

If either answer is no, use §6.

**Spike result (2026-11-18, question 1: yes).** Claude Code 2.1 in a clean home with only
`ANTHROPIC_BASE_URL=<relay>` and `CLAUDE_CODE_OAUTH_TOKEN=<stand-in>` answered a prompt and did a tool task (write a
file, run it, three model turns). Every model call was `POST /v1/messages?beta=true` with `Authorization: Bearer
<stand-in>`; the relay swapped in the real subscription token and every call returned 200. The only other request to
the relay was a token-less `HEAD /api/hello`. Calls that skip the base URL (if any) carry only the stand-in, which is
worth nothing. Telemetry and non-essential traffic stay off in the box (`DISABLE_TELEMETRY`,
`CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC`), as for the gateway.

The gateway's own login is a short-lived access token (hours) that its CLI refreshes, so the relay does not borrow it:
the owner makes one long-lived token with `claude setup-token` for the Technician, stored sealed on the Mac like a
connector key, shown never, and replaced or removed from Settings.

**Question 2: no, so the relay is dropped and §6 is the design (2026-11-18).** Claude Code's legal and compliance page
(code.claude.com/docs/en/legal-and-compliance.md, "Authentication and credential use"): "developers may not collect,
store, or intermediate Claude.ai credentials or session tokens", while it does not "prevent an end user from signing in
to the unmodified Claude Code binary with their own Claude subscription." A relay that holds the token and swaps it in
is intermediating, and Roost is a published app. So Roost never holds, stores, passes or reads the Technician's login:
the owner signs the unmodified Claude Code in the box in themselves (§6).

## 6. The login in the box (the design since the spike)

- The owner signs in from the Mac's terminal, the same way the gateway is signed in (`make claude-login`):
  `make technician-login BOT=<name>` runs `claude auth login` inside that bot's box, interactively. The sign-in
  link and code go between the owner, Claude Code and Anthropic; Roost's gateway, chat and database never see them.
- Only the Technician's box gets it; no other bot.
- The login file is readable only by Claude Code's own user in the box (the bot's own commands cannot read it).
  Claude Code itself can, so its managed settings deny reading it; that deny list covers Read, Edit and Write and a
  few Bash forms (`cat`, `cp`, `base64` of `/claude`) only, so it is knowingly partial. All hooks are off, only
  coder's own settings load, and git hooks and fsmonitor are off for its jobs, so the bot's project files cannot
  make Claude Code run the bot's code.
- With full internet (D6), a stolen login could leave the box, so this fallback is weaker than the relay; the owner
  accepts that ("I trust Anthropic's rules").
- "Sign out Claude Code" removes it (and the owner can end the session in the Claude account settings). Replacing
  it on a schedule is not built.

## 7. Build order

Each step is useful alone, and the owner can stop after any of them.

1. The relay spike (§5): done 2026-11-18; it works, the terms rule it out, so §6.
2. The Tester (§3).
3. The read-only server watcher (Servers in the Vault, read commands, a Routine).
4. Server changes behind Allow cards and the hard floor.
5. The Technician with Claude Code in its box (§4, with §5 or §6).
6. Later: trap tests against the Technician (prompt injection on a page, a planted package, a request to read the login).

## 8. Left to the builder

The MCP transport, the Servers
schema version, the exact read-command list, and the report JSON, each inside the rules above.
