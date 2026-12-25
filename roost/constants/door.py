"""The door: the phone's way in through a relay (owner, 2026-12-11; docs/plans/2026-12-11-roost-phone-relay.md)."""

from __future__ import annotations

from typing import Final

DOOR_PORT: Final = 18805                     # the door's own listener, 127.0.0.1 only
DOOR_DEVICE_DAYS: Final = 825                # a phone's certificate
DOOR_SERVER_DAYS: Final = 825                # the door's server certificate
DOOR_CA_DAYS: Final = 3650                   # the CA that signs both
DOOR_CERT_BACKDATE_S: Final = 300            # every certificate starts this long ago, for a clock that runs behind
DOOR_HANDSHAKE_TIMEOUT_S: Final = 10         # a client that never finishes its handshake is cut
DOOR_CONNECTIONS_MAX: Final = 64             # connections at once, counted from accept; one more is closed at once
DOOR_NOFILE_TARGET: Final = 4096             # the door raises its soft open-files limit to this (or the hard limit)
DOOR_SHUTDOWN_TIMEOUT_S: Final = 5           # how long a closing TLS connection may take to say goodbye
DOOR_UPSTREAM_CONNECT_TIMEOUT_S: Final = 5   # how long the door waits for the gateway to take a connection
DOOR_COPY_CHUNK_BYTES: Final = 65536         # the door copies a connection's bytes in pieces of this size
DOOR_DEVICES_MAX: Final = 10                 # phones kept
DOOR_DOWN_AFTER_S: Final = 300               # the tunnel counts as down after this long unreachable
DOOR_WATCH_EVERY_S: Final = 60               # how often the tunnel is checked
DOOR_PROBE_TIMEOUT_S: Final = 10             # how long one check may take, connect and handshake together
DOOR_PROBE_CLOSE_TIMEOUT_S: Final = 2        # how long a finished check waits for its goodbye; never changes the answer

DOOR_DIR_NAME: Final = "door"                # <data>/door, mode 0700
DOOR_DIR_MODE: Final = 0o700
DOOR_FILE_MODE: Final = 0o600                # every file in it
DOOR_CA_CERT_FILE: Final = "ca.pem"
DOOR_CA_KEY_FILE: Final = "ca.key"
DOOR_SERVER_CERT_FILE: Final = "server.pem"
DOOR_SERVER_KEY_FILE: Final = "server.key"
DOOR_DEVICES_FILE: Final = "devices.json"
DOOR_RELAY_FILE: Final = "relay.json"
DOOR_SSH_KEY_FILE: Final = "tunnel_key"
DOOR_KNOWN_HOSTS_FILE: Final = "known_hosts"
DOOR_SETUP_SCRIPT_FILE: Final = "relay-setup.sh"     # the server's setup script, for the owner to read and run
DOOR_REMOVAL_SCRIPT_FILE: Final = "relay-remove.sh"   # and the script that takes it all away again

DOOR_NAME_HEX_BYTES: Final = 4               # the CA's and the server's common name: token_hex of this
DOOR_DEVICE_NAME_PREFIX: Final = "d-"        # a phone's common name: this plus the id's first characters
DOOR_DEVICE_NAME_ID_CHARS: Final = 8
DOOR_DEVICE_ID_MAX_CHARS: Final = 64
DOOR_P12_PASSWORD_BYTES: Final = 18          # a phone's PKCS#12 password: token_urlsafe of this, shown once
DOOR_FORBIDDEN_NAME: Final = "roost"         # no certificate's subject or SAN may hold it
DOOR_HOST_MAX_CHARS: Final = 253
DOOR_SSH_USER_MAX_CHARS: Final = 32
DOOR_PORT_MIN: Final = 1
DOOR_PORT_MAX: Final = 65535
DOOR_FINGERPRINT_HEX_CHARS: Final = 64       # sha256, lowercase hex
DOOR_TEXT_MAX_CHARS: Final = 128             # a device's id, user id, label or timestamp

DOOR_SETUP_PORT_MIN: Final = 1024            # setup takes no port below this, so the relay needs no root port
DOOR_LAUNCHD_LABEL: Final = "app.roost.door"       # the door's launchd agent on the Mac
DOOR_TUNNEL_LABEL: Final = "app.roost.tunnel"      # the SSH tunnel's launchd agent on the Mac
DOOR_TUNNEL_THROTTLE_S: Final = 30           # launchd waits this long before it starts a fallen tunnel again
DOOR_TUNNEL_ALIVE_INTERVAL_S: Final = 30     # the tunnel asks the relay "still there?" this often
DOOR_TUNNEL_ALIVE_COUNT_MAX: Final = 3       # and gives up after this many unanswered asks
DOOR_LOG_FILE: Final = "door.log"            # in ~/Roost/logs
DOOR_TUNNEL_LOG_FILE: Final = "tunnel.log"
DOOR_NOTES_FILE: Final = "tunnel-notes.txt"  # ~/Roost/tunnel-notes.txt, 0600: the only place the relay's names are explained
DOOR_PLIST_MODE: Final = 0o644
DOOR_UNIT_WORDS: Final = ("netfwd", "tcpfwd", "sockrelay", "portfwd")  # setup picks one for the relay's unit name
DOOR_UNIT_HEX_BYTES: Final = 2               # ... and adds token_hex of this: a name made per install, in no file here
DOOR_UNIT_MAX_CHARS: Final = 32
DOOR_SSH_USER_PREFIX: Final = "svc"          # the relay's SSH user, when setup picks it: this plus
DOOR_SSH_USER_HEX_BYTES: Final = 3           # token_hex of this
DOOR_SERVER_ADMIN: Final = "root"            # who runs the two scripts on the server
DOOR_SSH_PROGRAM: Final = "/usr/bin/ssh"
DOOR_SSH_KEYGEN_PROGRAM: Final = "/usr/bin/ssh-keygen"
DOOR_SSH_KEY_TYPE: Final = "ed25519"
DOOR_KEYGEN_TIMEOUT_S: Final = 30
