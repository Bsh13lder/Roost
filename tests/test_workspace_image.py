"""The workspace image's coder user, private /claude and Claude Code's managed settings (Technician, Task 1)."""

import json
from pathlib import Path

IMAGE = Path(__file__).resolve().parent.parent / "docker" / "workspace"
DOCKERFILE = IMAGE / "Dockerfile"
SETTINGS = IMAGE / "managed-settings.json"


def test_the_image_has_a_coder_user_with_a_private_claude_dir():
    text = DOCKERFILE.read_text()
    assert "useradd -u 10002 -g 10001 -M -d /claude/home -s /bin/bash coder" in text
    assert "chown 10002:10001 /claude" in text and "chmod 700 /claude" in text
    assert "COPY managed-settings.json /etc/claude-code/managed-settings.json" in text


def test_managed_settings_deny_the_login_and_turn_traffic_off():
    data = json.loads(SETTINGS.read_text())
    deny = data["permissions"]["deny"]
    assert {"Read(//claude/**)", "Edit(//claude/**)", "Write(//claude/**)"} <= set(deny)
    # Final fix C1a: a bot-written project's hooks never run as coder, and a few Bash forms are denied too
    # (knowingly partial).
    assert {"Bash(cat /claude:*)", "Bash(cp /claude:*)", "Bash(base64 /claude:*)"} <= set(deny)
    assert data["disableAllHooks"] is True
    assert data["env"] == {"DISABLE_TELEMETRY": "1", "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
                           "DISABLE_AUTOUPDATER": "1"}


SSH_CONFIG = IMAGE / "roost-ssh.conf"
SSH_PROXY = IMAGE / "roost-ssh-proxy"


def test_the_image_has_ssh_scp_rsync_and_a_netcat_that_speaks_connect():
    text = DOCKERFILE.read_text()
    for package in ("openssh-client", "rsync", "netcat-openbsd"):
        assert f"        {package} \\" in text
    assert "COPY roost-ssh.conf /etc/ssh/ssh_config.d/roost.conf" in text
    assert "COPY --chmod=755 roost-ssh-proxy /usr/local/bin/roost-ssh-proxy" in text


def test_ssh_goes_out_through_the_egress_proxy_except_to_localhost():
    blocks = SSH_CONFIG.read_text().split("Host ")
    local, everyone = blocks[1], blocks[2]
    # ssh takes the first value it meets, so localhost (a bot's own job server) must come first and dial direct.
    assert local.splitlines()[0].split() == ["localhost", "127.0.0.1", "::1"]
    assert "ProxyCommand none" in local
    assert everyone.splitlines()[0].strip() == "*"
    assert "ProxyCommand /usr/local/bin/roost-ssh-proxy %h %p" in everyone


def test_ssh_keys_and_known_hosts_live_in_the_kept_home():
    # OpenSSH reads ~/.ssh from the passwd home (/home/desk, a tmpfs), never $HOME, so the kept paths are named.
    text = SSH_CONFIG.read_text()
    assert "IdentityFile /workspace/.home/.ssh/id_ed25519" in text
    assert "UserKnownHostsFile /workspace/.home/.ssh/known_hosts" in text
    assert "StrictHostKeyChecking accept-new" in text


def test_the_proxy_helper_uses_the_workspace_proxy_and_says_so_without_internet():
    text = SSH_PROXY.read_text()
    assert text.startswith("#!/bin/sh\n")
    assert 'exec nc -X connect -x "$proxy" "$host" "$2"' in text and 'host="$1"' in text
    assert "Internet in the workspace" in text


def test_the_image_can_make_pdf_word_and_excel_files_in_georgian_too_without_internet():
    # Owner, 2026-12-25: a bot had no PDF tool and no font at all, so it could not make a Georgian PDF.
    text = DOCKERFILE.read_text()
    for package in ("weasyprint", "python3-reportlab", "python3-docx", "python3-openpyxl", "python3-pil",
                    "python3-pypdf", "fontconfig", "fonts-dejavu-core", "fonts-liberation"):
        assert f"        {package} \\" in text
