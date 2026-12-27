# Per-bot workspace container image (``roost-workspace:dev``) — a locked
# down Debian sandbox where a bot's own shell commands run. The keeper
# (``roost/keeper/workspaces.py``) runs this image with no network (or the
# bot's own network out through roost-egress), ``--read-only``, a dropped
# capability set and ``--user 10001:10001``. Workspace 2 (owner, 2026-11-15,
# docs/plans/2026-11-15-roost-workspace-2.md): the bot can build software
# here, so the usual dev tools are baked in; what it installs with pip or
# npm lands under /workspace/.home (the keeper's exec env), never in here.
# Files (owner, 2026-12-25): weasyprint, reportlab, python-docx, openpyxl and
# fonts with Georgian, Cyrillic and Greek, so a bot makes a PDF, Word or Excel
# file in any of them without internet.
#
# Built with ``make workspace-image`` (never ``docker build`` by hand —
# that target runs the disk guard first).
FROM debian:bookworm-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        bash \
        coreutils \
        procps \
        findutils \
        grep \
        sed \
        gawk \
        curl \
        ca-certificates \
        python3 \
        jq \
        less \
        python3-pip \
        python3-venv \
        nodejs \
        npm \
        git \
        build-essential \
        sqlite3 \
        zip \
        unzip \
        wget \
        openssh-client \
        rsync \
        netcat-openbsd \
        weasyprint \
        python3-reportlab \
        python3-docx \
        python3-openpyxl \
        python3-pil \
        python3-pypdf \
        fontconfig \
        fonts-dejavu-core \
        fonts-liberation \
    && rm -rf /var/lib/apt/lists/*

# W5: the keeper's background jobs and its clean-up after every command.
COPY --chmod=755 roost-job /usr/local/bin/roost-job

# SSH (owner, 2026-12-11): ssh, scp, rsync and git over ssh reach any public server through roost-egress.
COPY roost-ssh.conf /etc/ssh/ssh_config.d/roost.conf
COPY --chmod=755 roost-ssh-proxy /usr/local/bin/roost-ssh-proxy

# Fixed uid/gid 10001 matches the ``--user 10001:10001`` the keeper always
# launches this image with (roost/keeper/workspaces.py) — the image's own
# user must exist for `-m`'s home directory and shell to mean anything,
# even though the container never actually runs as root at runtime.
RUN useradd -u 10001 -m -s /bin/bash desk

# Technician (docs/plans/2026-11-18-roost-technician.md): a second user, ``coder``, runs Claude Code. Its home
# is ``/claude/home`` and ``/claude`` is private to it (10002:10001, mode 0700), so a bot's own programs, which run
# as ``desk``, cannot read its login. A named volume mounted at ``/claude`` starts as a copy of this directory and
# inherits the owner and mode. Claude Code's managed settings sit root-owned on the read-only rootfs.
RUN useradd -u 10002 -g 10001 -M -d /claude/home -s /bin/bash coder \
    && mkdir -p /claude/home \
    && chown 10002:10001 /claude /claude/home \
    && chmod 700 /claude
COPY managed-settings.json /etc/claude-code/managed-settings.json

WORKDIR /workspace

USER 10001

CMD ["sleep", "infinity"]
