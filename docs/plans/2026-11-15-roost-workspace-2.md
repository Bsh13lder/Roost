# Workspace 2: a workspace that can build software (owner, 2026-11-15)

> "why is it so limited, it needs to be like grok bot no?" (after Chief said its workspace has no Node.js, can't
> install packages and stops every command after 2 minutes)

A bot's workspace (`roost-desk-<id>`, `docker/workspace/Dockerfile`, `roost/keeper/workspaces.py`) was a minimal
shell: python3 without pip, 1 GB, 1 CPU, a 64 MB home, every command killed after 2 minutes and every process
killed after each command. This round makes it a small dev machine while keeping the sandbox's walls.

## What stays (the walls)

- Never root: `--user 10001:10001`, `--cap-drop ALL`, `no-new-privileges`, a read-only root file system.
- Nothing of the owner's: only the bot's own `/workspace` bind mount (`~/Roost/desks/<id>/workspace`).
- The network is unchanged: none, or (Internet in the workspace) the bot's own network with `roost-egress` the only
  way out (public addresses only).
- The gate is unchanged: `run_program` and the new `start_job` / `stop_job` run in a clean run and ask in a tainted
  one (`sandbox=True`); their output from a marked workspace taints the run.

## What changes

- **W1. Dev tools in the image:** pip and venv, Node.js and npm, git, gcc/make (`build-essential`), sqlite3, zip
  and unzip, wget. System tools inside the image, not Roost dependencies (bash and coreutils were already there).
- **W2. Installs persist:** every command runs with `HOME=/workspace/.home`, so `pip install` (a user install;
  `PIP_BREAK_SYSTEM_PACKAGES=1`) and `npm install -g` (`NPM_CONFIG_PREFIX=/workspace/.home/.npm-global`) land in the
  bot's own workspace folder and stay between chats; both bins are on `PATH`. Installing needs Internet in the
  workspace.
- **W3. More room:** 2 GB of memory (the Docker VM has about 4 GB for every container, the computers included),
  2 CPUs, 512 processes, a 512 MB `/tmp`, and `--init` so finished background processes are reaped.
- **W4. Longer commands:** `EXEC_TIMEOUT_S` 120 → 600 (10 minutes), the keeper's body limit with it.
- **W5. Background jobs:** `start_job(command)` starts a command that keeps running after the call (a dev server, a
  long build or test run), `job_status(job_id?)` lists the jobs or shows one's state, exit code and the end of its
  log, `stop_job(job_id)` stops it. At most `WORKSPACE_JOBS_MAX` (3) run per bot and each is stopped after
  `WORKSPACE_JOB_MAX_HOURS` (4). The keeper owns the list (in memory; a keeper restart forgets it and the next
  clean-up stops them). Each job is its own session (`roost-job`, a small script baked into the image); the
  clean-up after every command now kills every process outside the keeper's job sessions instead of everything
  (`kill -9 -1`), and recreates the container when anything else survived, as before. Logs live in
  `/workspace/.jobs/<id>.log`.
- **W6. Old containers move over by themselves:** a container carries `app.roost.spec`; one made by an older spec
  is removed (its files stay) and made again the next time it starts.

## Not in this round

- A preview link the owner can open for a server a job runs. The bot can test its server from inside the
  workspace (`curl localhost:PORT`); showing it on the owner's screen needs a route through the gateway, a later
  round if wanted.
