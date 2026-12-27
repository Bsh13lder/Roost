"""Per-bot workspace container — a locked-down Debian sandbox
(``docker/workspace/Dockerfile``, built as ``roost-workspace:dev`` via
``make workspace-image``) where a bot's own shell commands run.
``exec`` here is reached only through ``POST /desks/{bot_id}/workspace/exec``,
itself only reachable from the gateway's signed keeper client: the user's
own "run a command" action, and a bot's program tools (``run_program``,
``write_file``, ``read_file``, ``list_files`` in ``roost/programs/``), which
the gateway's gate judges first (docs/plans/2026-10-22-roost-programs.md).

Container name ``roost-desk-<bot_id>``; image ``roost-workspace:dev``.
Every argv below is built by its own small, independently unit-tested
function (see ``tests/test_workspace_spec.py``) — ``docker`` is always
invoked as an argv list via ``asyncio.create_subprocess_exec``, never
through a shell, and nothing here interpolates untrusted input into a
shell string.

Orphan reaping: ``docker exec`` has no primitive for "kill everything
this command started, including anything it detached from" — a command
that backgrounds a process with ``setsid -f`` outlives the exec call
itself. So after *every* exec (clean return, timeout or error alike),
``_reap`` runs the image's ``roost-job reap`` with the sessions of the
bot's background jobs (Workspace 2, owner 2026-11-15,
docs/plans/2026-11-15-roost-workspace-2.md; ``roost/keeper/workspace_jobs.py``):
every other process the bot's own commands started is killed (the
container's init and ``sleep infinity`` stay), and when anything still
lives after that the container is destroyed and recreated from scratch
rather than trusted to be clean (its files stay in the bind mount). A job
can only be in a kept session by being started as one: a process cannot
move itself into another session.

Workspace 2 also gives the container room to build software (2 GB, 2 CPUs,
``--init`` to reap finished processes) and runs every command with its
home in the bind mount (``/workspace/.home``), so what pip and npm install
stays. A container carries ``app.roost.spec``; one an older spec made is
removed and made again the next time it starts.

A Technician's box (docs/plans/2026-11-18-roost-technician.md, Task 2):
when the bot's Claude volume exists (``roost/keeper/technician.py``), its
container mounts it at ``/claude``, also on a remake after a stray or a new
spec (those remove only the container, never the volume: Ruling 2; only
``retire`` and the Technician routes' sign out remove it). The clean-up
then runs once per Linux user, each sparing its own job sessions (the
bot's user, then ``coder``), and every command's output passes
``redact_secrets`` before it leaves the keeper.
"""

from __future__ import annotations

import asyncio
import contextlib
import time
from dataclasses import dataclass
from typing import Awaitable, Callable, Literal, Protocol, Sequence

from roost.config import RoostConfig
from roost.constants import COMPUTER_NETWORK_PREFIX, EGRESS_CONTAINER, EGRESS_PORT
from roost.keeper.paths import workspace_dir
from roost.keeper.redact import redact_secrets
from roost.keeper.technician import (
    TechnicianVolumes,
    VolumeCheckFailed,
    coder_prefix,
    create_volume_argv,
    remove_volume_argv,
    volume_mount_argv,
)
from roost.keeper.workspace_jobs import User, WorkspaceJobs
from roost.keeper.workspace_prefix import CONTAINER_GID as _CONTAINER_GID
from roost.keeper.workspace_prefix import CONTAINER_PREFIX as _CONTAINER_PREFIX
from roost.keeper.workspace_prefix import CONTAINER_UID as _CONTAINER_UID
from roost.keeper.workspace_prefix import WORKDIR as _WORKDIR
from roost.keeper.workspace_prefix import container_name, desk_prefix

IMAGE = "roost-workspace:dev"

_MEMORY_LIMIT = "3g"     # the Docker VM holds 8 GB for every container, the computers included (owner, 2026-11-18)
_CPU_LIMIT = "2"
_PIDS_LIMIT = "512"
_TMPFS_TMP = "/tmp:rw,size=512m"
# Ruling 8 (controller, 2026-10-13): `--read-only` alone leaves
# /home/desk unwritable (useradd -m made it the shell's $HOME), so a
# second tmpfs mount gives the bot's shell a writable home without
# opening up the rest of the rootfs.
_TMPFS_HOME = f"/home/desk:rw,size=64m,uid={_CONTAINER_UID},gid={_CONTAINER_GID}"
# W6: the container spec; a container an older one made is made again on its next start.
_SPEC_LABEL = "app.roost.spec"
_SPEC = "9"              # 9: PDF, Word and Excel tools and fonts (2026-12-25); 8: the clean-up keeps a shared ssh connection (2026-12-17); 7: the SSH brake and server list (2026-12-17); 6: the image has ssh through the egress proxy (2026-12-11); 5: the Claude volume
_REAP_LEFTOVERS = 3       # roost-job reap's exit code when a process outside the kept sessions survived
_LABEL_KEY = "app.roost.bot"
# Internet in the workspace (A4, 2026-10-23): on the bot's own internal network, out only through roost-egress.
_INTERNET_LABEL = "app.roost.internet"
_INTERNET_ON = "1"
_PROXY_URL = f"http://{EGRESS_CONTAINER}:{EGRESS_PORT}"
_PROXY_ENV_NAMES = ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy")
# W5: a bot tests its own job's server at localhost; the proxy refuses loopback, so it is never asked.
_NO_PROXY = "localhost,127.0.0.1,::1"
_NO_PROXY_ENV_NAMES = ("NO_PROXY", "no_proxy")

_OUTPUT_KEEP_CHARS = 8000
_TRUNCATION_MARKER = "\n…[cut]…\n"

# docker exec/top/kill/stop are all short, local daemon calls -- never
# bounded by the caller's own exec timeout_s, which governs only the
# bot's command itself.
_CONTROL_CALL_TIMEOUT_S = 10.0

# `docker rm -f` is NOT one of the fast ones above: real-desk smoke
# (Task 13) saw the retire route occasionally run past the original 10s
# bound here. Direct, isolated timing of `docker rm -f` (including
# through this exact async subprocess path) never showed it taking more
# than a few hundred ms on this machine -- the actual root cause turned
# out to be roost/desk/client.py's KeeperDesk.retire() abandoning an
# open CDP WebSocket instead of closing it (fixed there). This wider
# margin is kept anyway as cheap defense in depth: this dev machine also
# runs other Docker-backed projects' containers (confirmed with `docker
# ps -a`), and `--mount type=bind` teardown is a plausible, if
# unconfirmed, place for real contention with a shared Docker Desktop
# VM to show up. Used only for the actual removal call, not
# status/stop/kill/top.
_CONTAINER_REMOVE_TIMEOUT_S = 60.0


@dataclass(frozen=True)
class ExecResult:
    exit_code: int
    stdout: str
    stderr: str
    timed_out: bool
    truncated: bool


class WorkspaceStartError(RuntimeError):
    """Raised when the workspace container fails to start."""


class WorkspaceStopError(RuntimeError):
    """Raised when ``docker stop`` fails for a reason other than the
    container already being gone (daemon unreachable, permission error,
    ...). The already-gone case is treated as a successful stop, not an
    error — see ``_container_already_gone``."""


class WorkspaceRemoveError(RuntimeError):
    """Raised when ``docker rm -f`` fails for a reason other than the
    container already being gone. The already-gone case is treated as a
    successful remove, not an error — see ``_container_already_gone``."""


@dataclass(frozen=True)
class _RunOutcome:
    returncode: int
    stdout: bytes
    stderr: bytes
    timed_out: bool


# Injectable in place of the real `docker` subprocess so unit tests can
# assert on the exact argv built for each operation without a daemon --
# mirrors `roost.keeper.browsers.Spawner`.
Runner = Callable[[Sequence[str], float], Awaitable[_RunOutcome]]


async def _run_docker(argv: Sequence[str], timeout_s: float) -> _RunOutcome:
    proc = await asyncio.create_subprocess_exec(
        *argv, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
    )
    try:
        stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=timeout_s)
        return _RunOutcome(returncode=proc.returncode, stdout=stdout, stderr=stderr, timed_out=False)
    except asyncio.TimeoutError:
        with contextlib.suppress(ProcessLookupError):
            proc.kill()
        with contextlib.suppress(Exception):
            await proc.wait()
        return _RunOutcome(returncode=-1, stdout=b"", stderr=b"", timed_out=True)


def _network_argv(bot_id: str, internet: bool) -> list[str]:
    """No network at all, or (A4) the bot's own internal network with the proxy as the only way out."""
    if not internet:
        return ["--network", "none"]
    proxy_env = [part for name in _PROXY_ENV_NAMES for part in ("--env", f"{name}={_PROXY_URL}")]
    proxy_env += [part for name in _NO_PROXY_ENV_NAMES for part in ("--env", f"{name}={_NO_PROXY}")]
    return ["--network", f"{COMPUTER_NETWORK_PREFIX}{bot_id}", *proxy_env,
            "--label", f"{_INTERNET_LABEL}={_INTERNET_ON}"]


def _build_run_argv(config: RoostConfig, bot_id: str, internet: bool = False,
                    claude_volume: bool = False) -> list[str]:
    """``docker run`` for the bot's workspace; a Technician's box (``claude_volume``) also mounts /claude."""
    bind_src = workspace_dir(config.desks_dir, bot_id)
    return [
        "docker", "run", "-d",
        "--name", container_name(bot_id),
        "--user", f"{_CONTAINER_UID}:{_CONTAINER_GID}",
        "--cap-drop", "ALL",
        "--security-opt", "no-new-privileges",
        "--init",
        "--memory", _MEMORY_LIMIT,
        "--cpus", _CPU_LIMIT,
        "--pids-limit", _PIDS_LIMIT,
        *_network_argv(bot_id, internet),
        "--read-only",
        "--tmpfs", _TMPFS_TMP,
        "--tmpfs", _TMPFS_HOME,
        "--mount", f"type=bind,src={bind_src},dst={_WORKDIR}",
        "--label", f"{_LABEL_KEY}={bot_id}",
        "--label", f"{_SPEC_LABEL}={_SPEC}",
        *(volume_mount_argv(bot_id) if claude_volume else []),
        IMAGE,
    ]


def _build_start_existing_argv(bot_id: str) -> list[str]:
    return ["docker", "start", container_name(bot_id)]


def _user_prefix(bot_id: str, user: User) -> list[str]:
    """The ``docker exec`` prefix of one Linux user in the box: the bot's own, or a Technician's ``coder``."""
    return coder_prefix(bot_id) if user == "coder" else desk_prefix(bot_id)


def _build_exec_argv(bot_id: str, argv: Sequence[str]) -> list[str]:
    return [*desk_prefix(bot_id), *argv]


def _build_reap_argv(bot_id: str, keep: Sequence[int], user: User = "desk") -> list[str]:
    return [*_user_prefix(bot_id, user), "roost-job", "reap", *(str(sid) for sid in keep)]


def _build_stop_argv(bot_id: str) -> list[str]:
    return ["docker", "stop", container_name(bot_id)]


def _build_remove_argv(bot_id: str) -> list[str]:
    return ["docker", "rm", "-f", container_name(bot_id)]


# `docker ps --filter name=<prefix>` matches the filter text anywhere in
# the name by default -- no anchoring needed, since `_CONTAINER_PREFIX`
# is specific enough on its own.
def _build_list_argv() -> list[str]:
    return ["docker", "ps", "-a", "--filter", f"name={_CONTAINER_PREFIX}", "--format",
            "{{.Names}}\t{{.State}}\t{{.Label \"" + _INTERNET_LABEL + "\"}}\t{{.Label \"" + _SPEC_LABEL + "\"}}"]


def _parse_list_output(stdout: str) -> dict[str, Literal["running", "stopped"]]:
    """Map each ``roost-desk-<bot_id>`` container `docker ps` reports to
    "running"/"stopped" (any other Docker state -- exited, created,
    dead, ... -- is simply "not running", which is all this tri-state
    status distinguishes from "absent" anyway). A line that isn't one of
    this app's own containers (shouldn't happen given the filter, but a
    `docker ps` output format is still external input) is ignored rather
    than trusted."""
    state: dict[str, Literal["running", "stopped"]] = {}
    for line in stdout.splitlines():
        name, _, rest = line.strip().partition("\t")
        if not name.startswith(_CONTAINER_PREFIX):
            continue
        bot_id = name[len(_CONTAINER_PREFIX) :]
        state[bot_id] = "running" if rest.split("\t")[0] == "running" else "stopped"
    return state


def _parse_internet(stdout: str) -> frozenset[str]:
    """The bots whose workspace container carries the internet label (A4), from the same listing."""
    found = set()
    for line in stdout.splitlines():
        parts = line.strip().split("\t")
        if len(parts) >= 3 and parts[0].startswith(_CONTAINER_PREFIX) and parts[2] == _INTERNET_ON:
            found.add(parts[0][len(_CONTAINER_PREFIX):])
    return frozenset(found)


class Networks(Protocol):
    """``roost.keeper.networks.EgressNetworks`` (not imported here: it imports this module's runner)."""

    async def ensure_egress(self) -> None: ...
    async def ensure_bot_network(self, bot_id: str) -> None: ...


def _truncate(text: str) -> tuple[str, bool]:
    """Keep the first and last ``_OUTPUT_KEEP_CHARS`` of ``text`` with a
    cut marker in between; leave it alone if it already fits in that
    budget twice over."""
    if len(text) <= _OUTPUT_KEEP_CHARS * 2:
        return text, False
    head = text[:_OUTPUT_KEEP_CHARS]
    tail = text[-_OUTPUT_KEEP_CHARS:]
    return f"{head}{_TRUNCATION_MARKER}{tail}", True


_NO_SUCH_CONTAINER_MARKER = "No such container"


def _container_already_gone(stderr: bytes) -> bool:
    """True when a failing ``docker stop``/``docker rm`` means only that
    the container isn't there any more (already stopped-and-removed, or
    never created) -- the benign case ``stop()``/``remove()`` still treat
    as success. Fix round 1, finding 1: any *other* failure (daemon
    unreachable, permission error, ...) must not be swallowed the same
    way -- it is a real error the route needs to surface as a 500,
    not a false ``{"workspace": "stopped"}`` / ``{"retired": true}``."""
    return _NO_SUCH_CONTAINER_MARKER in stderr.decode("utf-8", errors="replace")


def _parse_outdated(stdout: str) -> frozenset[str]:
    """W6: the bots whose workspace container an older spec made (no ``app.roost.spec`` or another value)."""
    found = set()
    for line in stdout.splitlines():
        parts = line.strip().split("\t")
        if parts[0].startswith(_CONTAINER_PREFIX) and (len(parts) < 4 or parts[3] != _SPEC):
            found.add(parts[0][len(_CONTAINER_PREFIX):])
    return frozenset(found)


class WorkspaceManager:
    """One per keeper process. Tracks at most one workspace container per
    bot id, matching ``roost.keeper.browsers.BraveLauncher``'s shape."""

    def __init__(self, config: RoostConfig, *, runner: Runner | None = None, networks: Networks | None = None,
                 clock: Callable[[], float] = time.monotonic, volumes: TechnicianVolumes | None = None) -> None:
        self._config = config
        self._run: Runner = runner if runner is not None else _run_docker
        self.volumes = volumes if volumes is not None else TechnicianVolumes(self._run)
        self._state: dict[str, Literal["running", "stopped"]] = {}
        self._networks = networks
        self._internet: frozenset[str] = frozenset()     # A4: the bots whose workspace has internet
        self._outdated: frozenset[str] = frozenset()     # W6: made by an older spec, made again on next start
        self._locks: dict[str, asyncio.Lock] = {}
        self.jobs = WorkspaceJobs(self._run, _user_prefix, clock, self._lock)

    def _lock(self, bot_id: str) -> asyncio.Lock:
        """One command, job call or clean-up at a time per workspace: a clean-up never races a job's start."""
        if bot_id not in self._locks:
            self._locks = {**self._locks, bot_id: asyncio.Lock()}
        return self._locks[bot_id]

    def status(self, bot_id: str) -> Literal["running", "stopped", "absent"]:
        return self._state.get(bot_id, "absent")

    def internet(self, bot_id: str) -> bool:
        return bot_id in self._internet

    async def set_internet(self, bot_id: str, on: bool) -> None:
        """A4: Internet in the workspace on or off. A container made the other way is removed (its files are in
        the bind mount and stay) and, if it was running, started again the new way. ``WorkspaceRemoveError`` /
        ``WorkspaceStartError`` when docker fails; the switch is remembered either way."""
        if self.internet(bot_id) == on:
            return
        self._internet = self._internet | {bot_id} if on else self._internet - {bot_id}
        previous = self._state.get(bot_id)
        if previous is None:
            return
        await self.remove(bot_id)
        if previous == "running":
            await self.start(bot_id)

    async def reconcile(self) -> None:
        """Rebuild in-memory state from Docker's own ground truth — call
        once at keeper startup (wired into ``roost.keeper.app``'s
        lifespan).

        Docker containers outlive the keeper process; ``self._state``
        does not. Without this, a bot whose workspace container was
        created in a previous keeper run would be reported "absent" by
        ``status()`` after a restart — not just a cosmetic wrong status:
        ``start()`` would then try ``docker run`` for a container name
        Docker already has, which fails outright, instead of ``docker
        start`` (reuse), the path that actually applies here.

        Never raises: a Docker daemon that's unreachable at startup
        leaves ``self._state`` untouched rather than crashing keeper
        boot over what ``status()`` already handles — every bot simply
        reports "absent" until a later call succeeds.
        """
        outcome = await self._run(_build_list_argv(), _CONTROL_CALL_TIMEOUT_S)
        if outcome.returncode != 0:
            return
        listing = outcome.stdout.decode("utf-8", errors="replace")
        self._state.update(_parse_list_output(listing))
        self._internet = self._internet | _parse_internet(listing)
        self._outdated = self._outdated | _parse_outdated(listing)

    async def start(self, bot_id: str) -> None:
        """Idempotent: a bot whose workspace is already running is a
        no-op; a bot previously stopped (but not removed) restarts its
        existing container rather than creating a second one under the
        same name (which ``docker run`` would refuse anyway)."""
        previous = self._state.get(bot_id)
        if previous == "running" and bot_id not in self._outdated:
            return
        if bot_id in self._outdated:                 # W6: its files stay in the bind mount
            await self.remove(bot_id)
            self._outdated = self._outdated - {bot_id}
            previous = None

        workspace_dir(self._config.desks_dir, bot_id).mkdir(parents=True, exist_ok=True)
        internet = self.internet(bot_id)
        if internet:
            await self._ensure_network(bot_id)
        argv = (_build_start_existing_argv(bot_id) if previous == "stopped"
                else _build_run_argv(self._config, bot_id, internet, await self._claude_volume(bot_id)))
        outcome = await self._run(argv, _CONTROL_CALL_TIMEOUT_S)
        if outcome.returncode != 0:
            raise WorkspaceStartError(
                f"failed to start workspace for bot {bot_id}: {outcome.stderr.decode('utf-8', errors='replace')}"
            )
        self._state[bot_id] = "running"

    async def _claude_volume(self, bot_id: str) -> bool:
        """Whether the box is run with /claude; an unclear answer stops the start rather than run it without."""
        try:
            return await self.volumes.exists(bot_id)
        except VolumeCheckFailed as exc:
            raise WorkspaceStartError(f"the workspace of bot {bot_id} could not start: {exc}") from exc

    async def _ensure_network(self, bot_id: str) -> None:
        """A4: the egress proxy and the bot's own internal network exist before the workspace joins it."""
        if self._networks is None:
            raise WorkspaceStartError(f"no network to give the workspace of bot {bot_id}")
        try:
            await self._networks.ensure_egress()
            await self._networks.ensure_bot_network(bot_id)
        except RuntimeError as exc:
            raise WorkspaceStartError(f"the workspace network of bot {bot_id} could not be set up: {exc}") from exc

    async def exec(self, bot_id: str, argv: list[str], timeout_s: int) -> ExecResult:
        async with self._lock(bot_id):
            outcome = await self._run(_build_exec_argv(bot_id, argv), float(timeout_s))
            await self._reap(bot_id)

        stdout, stdout_cut = _truncate(redact_secrets(outcome.stdout.decode("utf-8", errors="replace")))
        stderr, stderr_cut = _truncate(redact_secrets(outcome.stderr.decode("utf-8", errors="replace")))
        return ExecResult(
            exit_code=outcome.returncode,
            stdout=stdout,
            stderr=stderr,
            timed_out=outcome.timed_out,
            truncated=stdout_cut or stderr_cut,
        )

    async def _reap(self, bot_id: str) -> None:
        """Per Linux user, kill every process of it outside its job sessions; remake the container when one
        survived. ``roost-job reap`` touches only its own user's processes, so a Technician's box runs it twice."""
        for user in await self._reap_users(bot_id):
            argv = _build_reap_argv(bot_id, self.jobs.kept_sessions(bot_id, user), user)
            reaped = await self._run(argv, _CONTROL_CALL_TIMEOUT_S)
            if reaped.returncode == _REAP_LEFTOVERS:
                await self._recreate(bot_id)
                return

    async def _reap_users(self, bot_id: str) -> tuple[User, ...]:
        """The users to clean up after: both in a Technician's box, and both when Docker can't say (a coder reap in
        a plain box only finds nothing)."""
        try:
            technician = await self.volumes.exists(bot_id)
        except VolumeCheckFailed:
            technician = True
        return ("desk", "coder") if technician else ("desk",)

    async def _recreate(self, bot_id: str) -> None:
        """Remove only the container (Ruling 2: never the Claude volume) and run it again, with the mount."""
        await self._run(_build_remove_argv(bot_id), _CONTAINER_REMOVE_TIMEOUT_S)
        self._state.pop(bot_id, None)
        self.jobs.forget(bot_id)
        await self.start(bot_id)

    async def stop(self, bot_id: str) -> None:
        if self._state.get(bot_id) != "running":
            return
        outcome = await self._run(_build_stop_argv(bot_id), _CONTROL_CALL_TIMEOUT_S)
        if outcome.returncode != 0 and not _container_already_gone(outcome.stderr):
            raise WorkspaceStopError(
                f"failed to stop workspace for bot {bot_id}: {outcome.stderr.decode('utf-8', errors='replace')}"
            )
        self._state[bot_id] = "stopped"
        self.jobs.forget(bot_id)

    async def remove(self, bot_id: str) -> None:
        outcome = await self._run(_build_remove_argv(bot_id), _CONTAINER_REMOVE_TIMEOUT_S)
        if outcome.returncode != 0 and not _container_already_gone(outcome.stderr):
            raise WorkspaceRemoveError(
                f"failed to remove workspace for bot {bot_id}: {outcome.stderr.decode('utf-8', errors='replace')}"
            )
        self._state.pop(bot_id, None)
        self.jobs.forget(bot_id)

    def lock(self, bot_id: str) -> asyncio.Lock:
        """The per-bot lock every command, job call and clean-up takes. The Technician routes hold it around their
        own calls (the install, the share, the task files), so no clean-up reaps ``coder`` while they run. Not
        re-entrant: never hold it around ``jobs`` calls, which take it themselves."""
        return self._lock(bot_id)

    @property
    def runner(self) -> Runner:
        """The docker runner every call here goes through (the Technician routes use it too)."""
        return self._run

    async def create_claude_volume(self, bot_id: str) -> None:
        """Task 3, connect: make the bot's Claude volume; the next run of its box mounts it."""
        outcome = await self._run(create_volume_argv(bot_id), _CONTROL_CALL_TIMEOUT_S)
        self.volumes.forget(bot_id)
        if outcome.returncode != 0 or outcome.timed_out:
            raise WorkspaceStartError(f"the Claude volume of bot {bot_id} could not be made")

    async def remove_claude_volume(self, bot_id: str) -> None:
        """Sign out and retire only (Ruling 2): Claude Code's sign-in goes with it. Its box must be removed first."""
        outcome = await self._run(remove_volume_argv(bot_id), _CONTAINER_REMOVE_TIMEOUT_S)
        self.volumes.forget(bot_id)
        if outcome.returncode != 0 or outcome.timed_out:
            raise WorkspaceRemoveError(f"failed to remove the Claude volume of bot {bot_id}")

    async def retire(self, bot_id: str) -> None:
        """The bot is retired: its box and then its Claude volume go. ``WorkspaceRemoveError`` when docker fails."""
        await self.remove(bot_id)
        await self.remove_claude_volume(bot_id)
