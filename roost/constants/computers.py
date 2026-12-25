"""Computers 2.0 (C1/C2): a small Linux computer per bot."""

from __future__ import annotations

from typing import Final

# Computers 2.0, C1/C2 (docs/plans/2026-10-20-roost-computers-c1-c2.md)
COMPUTER_KINDS: Final = ("linux", "mac_brave")
COMPUTER_VNC_TICKET_TTL_S: Final = 30.0     # a screen ticket opens one socket, within this long
DEFAULT_COMPUTER: Final = "linux"          # owner 2026-10-22: every new bot gets its Linux computer; Mac Brave is an option
COMPUTER_IMAGE: Final = "roost-computer:dev"
# A computer carries a hash of its run flags; one an older spec or image made is made again on its next start.
COMPUTER_SPEC_LABEL: Final = "app.roost.spec"
COMPUTER_SPEC_HASH_CHARS: Final = 16
EGRESS_IMAGE: Final = "roost-egress:dev"
COMPUTER_CONTAINER_PREFIX: Final = "roost-computer-"
COMPUTER_NETWORK_PREFIX: Final = "roost-net-"
COMPUTER_PROFILE_VOLUME_PREFIX: Final = "roost-profile-"
EGRESS_CONTAINER: Final = "roost-egress"
EGRESS_OUT_NETWORK: Final = "roost-out"
EGRESS_PORT: Final = 3128                  # inside the VM only; never published
EGRESS_UID: Final = 10003
COMPUTER_UID: Final = 10002
COMPUTER_MEMORY: Final = "1500m"
COMPUTER_SHM_SIZE: Final = "512m"
# 2026-12-02: 1.5 starved the screen server while Brave drew a heavy page (Wizz Air's blur): the live screen
# went black and every step waited. Docker has 8 CPUs and at most COMPUTERS_MAX_RUNNING (3) computers run.
COMPUTER_CPUS: Final = "3"
COMPUTER_PIDS_LIMIT: Final = "512"
COMPUTER_TMPFS_TMP: Final = "/tmp:rw,size=256m"
COMPUTER_SCREEN_WIDTH: Final = 1280
COMPUTER_SCREEN_HEIGHT: Final = 800
COMPUTERS_MAX_RUNNING: Final = 3
COMPUTER_PAUSE_AFTER_S: Final = 300        # idle -> docker pause (RAM kept, ~0.2 s to wake)
COMPUTER_SWEEP_EVERY_S: Final = 30
COMPUTER_START_MIN_FREE_MB: Final = 600    # the VM must have this much free to start one more
COMPUTER_ROOM_WAIT_S: Final = 60
COMPUTER_ROOM_POLL_S: Final = 5
COMPUTERS_BUSY_TEXT: Final = "All computers are busy right now. Try again in a few minutes."
COMPUTER_WAITING_LINE: Final = "Waiting for a free computer"
COMPUTER_BOOT_TIMEOUT_S: Final = 20        # until roost-pipe can reach cdp.sock
COMPUTER_DOCKER_CALL_TIMEOUT_S: Final = 15.0
LIVE_SHORT_SESSION_S: Final = 60.0       # a live screen socket that ends sooner is logged as a warning
LIVE_VIEWERS_MAX: Final = 2                # view sockets per bot (tabs); control is one more
LIVE_RELAY_CHUNK_MAX: Final = 262_144
RFB_CLIENT_VERSION: Final = b"RFB 003.008\n"
RFB_SECURITY_NONE: Final = 1
RFB_SET_ENCODINGS_MAX: Final = 64
RFB_FENCE_MAX: Final = 64
RFB_EXT_CLIPBOARD_ENCODING: Final = -1063131698   # 0xC0A1E5CE, always stripped
LIVE_PASTE_MAX_CHARS: Final = 2000
LIVE_INPUT_MAX_PER_SECOND: Final = 240
LIVE_INPUT_RATE_WINDOW_S: Final = 1.0
LIVE_LOOPBACK_HOSTS: Final = frozenset({"127.0.0.1", "::1"})
LIVE_FORWARDED_HEADERS: Final = ("forwarded", "x-forwarded-for", "x-real-ip")
# Tailscale's own address ranges: `tailscale serve` (tailnet only) forwards the phone with one of these.
LIVE_TAILNET_NETWORKS: Final = ("100.64.0.0/10", "fd7a:115c:a1e0::/48")
LIVE_CLOSE_GIVEN_BACK: Final = 4000
LIVE_CLOSE_PROTOCOL: Final = 4400
LIVE_CLOSE_UNAUTHENTICATED: Final = 4401
LIVE_CLOSE_REFUSED: Final = 4403
LIVE_CLOSE_NOT_FOUND: Final = 4404
LIVE_CLOSE_NOT_HELD: Final = 4409
LIVE_CLOSE_ASLEEP: Final = 4410
LIVE_CLOSE_TOO_MANY: Final = 4429
LIVE_CLOSE_UNAVAILABLE: Final = 4503
SITE_LOGIN_LABEL_MAX_CHARS: Final = 100
GIVE_BACK_NOTE_MAX_CHARS: Final = 4000     # Give it back's optional note: your own words to the bot
SITE_LOGIN_LIST_LIMIT: Final = 50
SITE_LOGINS_IN_PROMPT: Final = 10
FAKE_SCREEN_WIDTH: Final = 320
FAKE_SCREEN_HEIGHT: Final = 200
