# The Phone Relay Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The phone reaches Roost on mobile data with no VPN: through an outbound SSH tunnel to a relay server, into a
certificate door on the Mac that lets in only phones Roost issued a certificate to.

**Architecture:** `roost/door/` holds Roost's small CA and device list (files in `<data>/door/`), the door process
(TLS with a required client certificate on `127.0.0.1:18805`, spliced to the gateway on `127.0.0.1:18800`), its CLI
(setup, launchd plists for the door and the tunnel, the server-side commands printed for the owner) and the relay
watch. The gateway issues and revokes phone certificates (`/api/door/*`) and allows the relay's origin. The phone
keeps its certificate in secure storage and uses it on every HTTP and socket connection, trying the relay first and
the Tailscale address second.

**Tech Stack:** Python 3.12 stdlib `ssl` + `asyncio`, `cryptography` (already a dependency), FastAPI, launchd, OpenSSH
on the Mac; Flutter `dart:io` `SecurityContext`, dio, `web_socket_channel`, `flutter_secure_storage`.

**Spec:** `docs/plans/2026-12-11-roost-phone-relay-design.md`

## Global Constraints

- Every listener binds `127.0.0.1` only; the door's port is `DOOR_PORT = 18805`. Never 0.0.0.0.
- **Incognito:** no file in the repo names the relay server, its address, its ports or its SSH user. Those live only in
  `<data>/door/relay.json` (written by `setup`) and `~/Roost/tunnel-notes.txt`. Tests use `relay.example.net`,
  `203.0.113.7` and made-up ports.
- No certificate's subject or SAN contains "roost", "Roost" or the owner's name: the CA's and server's common names are
  `secrets.token_hex(4)`, a phone's is `d-<device id first 8>`.
- The CA key, the door's server key and the tunnel's SSH key are files of mode `0600` in `<data>/door/` (dir `0700`).
  A phone's private key and its PKCS#12 password are returned once and never written on the Mac.
- A phone's certificate is valid `DOOR_DEVICE_DAYS = 825` days, the server's `DOOR_SERVER_DAYS = 825`, the CA's
  `DOOR_CA_DAYS = 3650`. Keys: EC P-256.
- No new Python or Dart dependency. Constants live in `roost/constants/door.py` (re-exported from
  `roost/constants/__init__.py`).
- Every route: `CurrentUser` + `RequireOrigin` on mutations; a device of another user is 404. A device label is fixed
  text Roost makes (`Phone · <local date>`), never user input, so `devices.json` holds no user content.
- Tests never touch the network beyond `127.0.0.1` and never call a real LLM. Commit after each task's green tests,
  files staged by name, conventional messages, no AI attribution lines.
- Files ≤ 800 lines (typical 200–400), functions < 50 lines, frozen dataclasses, ≥ 80 % line coverage on new modules.

## Review Focus

1. A phone removed while its socket is open: the door must cut new handshakes at once; an already open splice may
   finish (accepted), but the next connection fails. Test in Task 2.
2. `devices.json` written by the gateway in Docker while the door on the host reads it: a half-written file must never
   be read as "no devices" or crash the door (atomic replace; a parse error keeps the last good set). Test in Task 2.
3. A client that connects and never finishes the handshake (a scanner): it must not hold a slot forever
   (`DOOR_HANDSHAKE_TIMEOUT_S = 10`). Test in Task 2.
4. The relay not set up yet: `/api/door` says so (`configured: false`) and Add this phone answers 409 with a plain
   sentence, the phone shows it. Tests in Tasks 3 and 6.
5. The phone on home Wi-Fi with the relay down: it must fall back to the next road within one request's connect
   timeout, not show the offline screen. Test in Task 6.

---

### Task 1: The CA, certificates and the device list

**Files:**
- Create: `roost/constants/door.py`, `roost/door/__init__.py`, `roost/door/paths.py`, `roost/door/certs.py`,
  `roost/door/devices.py`
- Modify: `roost/constants/__init__.py` (re-export)
- Test: `tests/test_door_certs.py`, `tests/test_door_devices.py`

**Interfaces:**
- Produces:
  - constants `DOOR_PORT = 18805`, `DOOR_DEVICE_DAYS = 825`, `DOOR_SERVER_DAYS = 825`, `DOOR_CA_DAYS = 3650`,
    `DOOR_HANDSHAKE_TIMEOUT_S = 10`, `DOOR_DEVICES_MAX = 10`, `DOOR_DOWN_AFTER_S = 300`, `DOOR_WATCH_EVERY_S = 60`.
  - `DoorPaths(root: Path)` frozen, with `ca_cert`, `ca_key`, `server_cert`, `server_key`, `devices`, `relay`,
    `ssh_key`, `known_hosts`; `door_paths(data_dir: Path) -> DoorPaths` (`<data>/door`).
  - `RelayConfig(host: str, port: int, tunnel_port: int, ssh_user: str, unit: str)` frozen; `read_relay(paths) -> RelayConfig |
    None`; `write_relay(paths, config) -> None`; `relay_origin(config) -> str` (`https://<host>:<port>`, lowercased).
  - `ensure_ca(paths) -> None` (makes the CA once; never replaces one), `issue_server_cert(paths, host: str) -> None`
    (an IP SAN when `host` is an IP, else a DNS SAN; replaces the old one), `issue_device_cert(paths, device_id: str)
    -> IssuedCert` where `IssuedCert(p12: bytes, password: str, fingerprint: str, ca_pem: str)` frozen;
    `fingerprint_of(der: bytes) -> str` (sha256 hex, lowercase).
  - `Device(id, user_id, label, fingerprint, created_at)` frozen; `DeviceList` with `load(paths) -> tuple[Device, ...]`,
    `add(paths, device) -> None`, `remove(paths, user_id, device_id) -> bool`; writes are atomic (temp file + `os.replace`,
    mode `0600`); `allowed_fingerprints(paths) -> frozenset[str]`.

- [ ] **Step 1: Write the failing tests**

`tests/test_door_certs.py`: `test_the_ca_is_made_once_and_its_key_is_0600` (second `ensure_ca` keeps the same bytes;
`stat().st_mode & 0o777 == 0o600`, dir `0o700`); `test_no_certificate_names_roost` (subject and SANs of CA, server and
device cert lowercased contain no `"roost"`); `test_the_server_cert_carries_the_relay_address_as_ip_or_dns`
(`203.0.113.7` → `x509.IPAddress`, `relay.example.net` → `x509.DNSName`); `test_a_device_cert_opens_with_its_password_and_chains_to_the_ca`
(`pkcs12.load_key_and_certificates(p12, password.encode())`, issuer == CA subject, `fingerprint ==
fingerprint_of(cert DER)`, validity 825 days); `test_the_device_key_is_never_written` (the set of files in `<data>/door/` is the
same before and after `issue_device_cert`); `test_relay_config_round_trips_and_gives_its_origin`.

`tests/test_door_devices.py`: `test_add_list_remove_is_per_user` (remove with another user's id returns False and keeps
it); `test_a_half_written_file_keeps_the_last_good_set` (write garbage to `devices.json`; `allowed_fingerprints` after a
good load returns the last good set, a cold load returns `frozenset()` and does not raise); `test_writes_are_atomic_and_0600`.

- [ ] **Step 2: Run them: FAIL (modules missing)** — `uv run pytest tests/test_door_certs.py tests/test_door_devices.py -q`
- [ ] **Step 3: Implement** with `cryptography.x509`, `ec.SECP256R1()`, `pkcs12.serialize_key_and_certificates`
  (`BestAvailableEncryption`), the password `secrets.token_urlsafe(18)`. The last-good set is a module-level cache keyed
  by path and mtime.
- [ ] **Step 4: Run them: PASS**, plus `uv run ruff check roost/door tests/test_door_*.py`
- [ ] **Step 5: Commit** `feat(door): Roost's own CA, phone certificates and the device list`

### Task 2: The door

**Files:**
- Create: `roost/door/server.py`, `roost/door/__main__.py` (subcommand `serve` only in this task)
- Test: `tests/test_door_server.py`

**Interfaces:**
- Consumes: Task 1's `door_paths`, `allowed_fingerprints`, `fingerprint_of`, `issue_device_cert`, `ensure_ca`,
  `issue_server_cert`.
- Produces: `async def serve(paths: DoorPaths, *, listen_port: int = DOOR_PORT, upstream_port: int = GATEWAY_PORT,
  host: str = "127.0.0.1") -> asyncio.Server` (refuses any `host` that is not a loopback address with `ValueError`);
  `door_context(paths) -> ssl.SSLContext` (TLS 1.2+, `CERT_REQUIRED`, `load_verify_locations(ca_cert)`); after the
  handshake the peer's DER fingerprint must be in `allowed_fingerprints(paths)` (read per connection), else the
  connection is closed with nothing written; the splice copies both ways until either side closes.
  `python -m roost.door serve` runs it with `door_paths(config.data_dir)`.

- [ ] **Step 1: Write the failing tests** (real sockets on `127.0.0.1`, a fake upstream echo server on a free port):
  `test_an_issued_phone_reaches_the_upstream` (bytes round-trip through TLS with the device's p12 loaded into an
  `ssl.SSLContext` via a temp PEM written by the test); `test_no_client_cert_is_cut_in_the_handshake` (`ssl.SSLError`
  or EOF, upstream saw no connection); `test_a_cert_from_another_ca_is_cut`; `test_a_removed_phone_is_cut_on_its_next_connection`
  (Review Focus 1); `test_a_silent_client_is_dropped_after_the_handshake_timeout` (monkeypatch the timeout to 0.2 s;
  Review Focus 3); `test_serve_refuses_a_non_loopback_host`.
- [ ] **Step 2: FAIL** — `uv run pytest tests/test_door_server.py -q`
- [ ] **Step 3: Implement** with `asyncio.start_server(..., ssl=ctx, ssl_handshake_timeout=DOOR_HANDSHAKE_TIMEOUT_S)`;
  the fingerprint from `writer.get_extra_info("ssl_object").getpeercert(binary_form=True)`.
- [ ] **Step 4: PASS** and ruff clean.
- [ ] **Step 5: Commit** `feat(door): the certificate door in front of the gateway`

### Task 3: The gateway's door routes and the relay's origin

**Files:**
- Create: `roost/gateway/routes/door.py`
- Modify: `roost/gateway/app.py` (router; `app.state.door_paths`), `roost/config.py` (the allowed origins also hold
  `relay_origin(read_relay(door_paths(data_dir)))` when `relay.json` exists)
- Test: `tests/test_door_routes.py`, `tests/test_config.py` (one new test)

**Interfaces:**
- Consumes: Task 1.
- Produces: `GET /api/door` → `{"configured": bool, "relay_url": str | null, "devices": [{"id","label","created_at"}]}`
  (the user's own devices only; never a fingerprint or address beyond `relay_url`);
  `POST /api/door/devices` → 201 `{"id","label","p12": <base64>,"password","ca_pem","relay_url"}`; 409
  `{"detail": "The phone relay isn't set up on this Mac yet."}` when `relay.json` is missing; 409 `{"detail": "This
  account already has 10 phones. Remove one first."}` at `DOOR_DEVICES_MAX`;
  `DELETE /api/door/devices/{id}` → 204, another user's or a missing id → 404. Mutations need `RequireOrigin`.

- [ ] **Step 1: Write the failing tests** with the TestClient pattern of `tests/test_workspace_internet.py`:
  `test_door_says_not_configured_without_relay_json` and `test_add_answers_409_without_a_relay` (Review Focus 4);
  `test_add_returns_a_p12_once_and_lists_the_device_without_secrets` (the list JSON has no `p12`, `password`,
  `fingerprint`); `test_another_users_device_is_404_and_stays`; `test_the_eleventh_phone_is_409`;
  `test_mutations_need_the_origin`; in `tests/test_config.py`: `test_the_relay_origin_is_allowed_when_relay_json_exists`.
- [ ] **Step 2: FAIL**
- [ ] **Step 3: Implement**; the device id `uuid4().hex`, the label `f"Phone · {local date}"` from `roost/timezones.py`.
- [ ] **Step 4: PASS** and ruff clean.
- [ ] **Step 5: Commit** `feat(door): add and remove phones from the gateway`

### Task 4: Setup, the launchd agents and the server commands

**Files:**
- Create: `roost/door/setup.py`, `roost/door/launchd.py`, `roost/door/server_commands.py`
- Modify: `roost/door/__main__.py` (subcommands `setup`, `launchd`, `server-commands`), `Makefile` (target
  `door-install`, after `desk-keeper-install`'s pattern: build the wheel, bootout, bootstrap both plists)
- Test: `tests/test_door_setup.py`

**Interfaces:**
- Consumes: Tasks 1–2; `roost/keeper/launchd.py`'s path rules (absolute paths, nothing under `Desktop`).
- Produces:
  - `python -m roost.door setup --host H --port P --tunnel-port T [--ssh-user U] [--unit N]` (final review: the user
    and the unit are random plain names unless given, kept only in `relay.json`): validates (`host` an IP or a DNS
    name, ports 1024–65535, `ssh-user` `^[a-z_][a-z0-9_-]{0,31}$`), writes `relay.json`, `ensure_ca`,
    `issue_server_cert(host)`, makes `ssh_key` with `ssh-keygen -t ed25519 -N "" -C "" -f <ssh_key>` if missing, and
    writes `~/Roost/tunnel-notes.txt` (0600) saying in plain words what the user, units, ports and key are for and how
    to remove them.
  - `render_door_plist(paths, python) -> bytes` (label `app.roost.door`, `RunAtLoad`, `KeepAlive`,
    `python -m roost.door serve`) and `render_tunnel_plist(paths, relay) -> bytes` (label `app.roost.tunnel`,
    `KeepAlive`, `ThrottleInterval` 30, program `/usr/bin/ssh` with exactly: `-N -T -i <ssh_key> -o IdentitiesOnly=yes
    -o ExitOnForwardFailure=yes -o ServerAliveInterval=30 -o ServerAliveCountMax=3 -o StrictHostKeyChecking=yes -o
    UserKnownHostsFile=<known_hosts> -R 127.0.0.1:<tunnel_port>:127.0.0.1:18805 <ssh_user>@<host>`).
  - `server_commands(paths, relay, public_key: str) -> str` (final review: the unit comes from `relay.json`; the two
    scripts are kept as 0600 files in `<data>/door/` and run from the Mac with `ssh root@<host> 'bash -s' < <file>`):
    the exact shell lines for the owner to review: `useradd --system --create-home --shell /usr/sbin/nologin <ssh_user>`, its `authorized_keys` line
    `restrict,port-forwarding,permitlisten="127.0.0.1:<tunnel_port>",command="/usr/sbin/nologin" <public_key>`
    (dir 0700, file 0600, owned by the user), `<unit>.socket` (`ListenStream=0.0.0.0:<port>`) and `<unit>.service`
    (`systemd-socket-proxyd 127.0.0.1:<tunnel_port>` with `DynamicUser=yes`, `NoNewPrivileges=yes`,
    `ProtectSystem=strict`, `ProtectHome=yes`, `PrivateDevices=yes`, `PrivateTmp=yes`), both with
    `Description=<unit>`, `systemctl enable --now <unit>.socket`, and `ufw allow <port>/tcp` with no comment; then
    the matching removal lines.
- [ ] **Step 1: Write the failing tests**: `test_setup_validates_and_writes_relay_json_and_notes` (tmp home; notes 0600;
  `ssh-keygen` monkeypatched to a fake that writes the two files); `test_the_tunnel_plist_has_exactly_the_ssh_args`;
  `test_the_door_plist_runs_serve_from_the_venv`; `test_server_commands_are_incognito` (no `roost` anywhere in the
  text, lowercased; the `permitlisten` names only `127.0.0.1:<tunnel_port>`; the removal lines remove each piece);
  `test_bad_setup_values_are_refused_with_a_sentence`.
- [ ] **Step 2: FAIL**; **Step 3: Implement**; **Step 4: PASS** and ruff clean.
- [ ] **Step 5: Commit** `feat(door): setup, the door and tunnel agents, the relay commands`

### Task 5: The relay watch

**Files:**
- Create: `roost/door/watch.py`
- Modify: `roost/gateway/app.py` (start the watch task when `relay.json` exists, stop on shutdown),
  `roost/talk/store.py` (message kinds `relay_down`, `relay_up`), the web and phone chat line renderers for those kinds
  (one fixed sentence each: "Your phone's private road to Roost is down. Tailscale still works." / "Your phone's
  private road to Roost is back.")
- Test: `tests/test_door_watch.py`

**Interfaces:**
- Consumes: Tasks 1, 3.
- Produces: `RelayWatch(probe: Callable[[], Awaitable[bool]], post: Callable[[str], Awaitable[None]], clock)` with
  `async def tick() -> None`: down for `DOOR_DOWN_AFTER_S` in a row posts `relay_down` once; the first success after
  that posts `relay_up` once; `relay_probe(paths, relay) -> bool` opens TCP to `relay.host:relay.port` and completes a
  TLS handshake whose server certificate chains to Roost's CA (no client certificate: the door cutting it after the
  handshake still proves the whole road), timeout 10 s. The post goes to the main bot's chat as a `relay_down` /
  `relay_up` line.
- [ ] **Step 1: Write the failing tests**: `test_one_down_line_after_five_minutes_and_one_up_line`;
  `test_a_short_blip_posts_nothing`; `test_the_probe_checks_the_server_is_ours` (a TLS server with a cert from another
  CA → False; ours → True, on `127.0.0.1`).
- [ ] **Step 2: FAIL**; **Step 3: Implement**, ticking every `DOOR_WATCH_EVERY_S`; **Step 4: PASS**, ruff, and the web
  (`cd web && npm test -- --run`) and phone (`cd mobile && flutter test`) suites for the two new line kinds.
- [ ] **Step 5: Commit** `feat(door): say in the chat when the phone's road is down`

### Task 6: The phone

**Files:**
- Create: `mobile/lib/door/door_identity.dart` (the kept certificate: `DoorIdentity(p12, password, caPem, relayUrl)`,
  read and written in secure storage under one key `door_identity`, JSON), `mobile/lib/door/door_client.dart`
  (`SecurityContext? doorContext(DoorIdentity?)`, `HttpClient doorHttpClient(DoorIdentity?)`),
  `mobile/lib/door/roads.dart` (`List<String> roads({relayUrl, tailscaleUrl})`, `RoadPicker` that remembers the road that
  last answered), `mobile/lib/door/door_repo.dart` (`GET/POST/DELETE /api/door*`),
  `mobile/lib/features/settings/connection_tile.dart`
- Modify: `mobile/lib/api/api_client.dart` (the adapter's `createHttpClient` uses `doorHttpClient`; on an unreachable
  error with another road left, retry once on the next road and remember it), `mobile/lib/live/live_connection.dart` and
  `mobile/lib/notify/stay_connected.dart` (`IOWebSocketChannel.connect(..., customClient: doorHttpClient(identity))`
  on the current road), `mobile/lib/features/settings/settings_screen.dart` (the Connection tile), `mobile/pubspec.yaml`
  and `mobile/lib/app_version.dart` → `1.0.86+87`
- Test: `mobile/test/door_test.dart`

**Interfaces:**
- Consumes: Task 3's wire.
- Produces: Settings → Connection: "Private road: On · Phone · 11 Dec" with Remove, or "Add this phone" (shown while
  signed in; a 409 shows the server's sentence); a line saying which road is in use ("Private road" · "Tailscale" ·
  "This phone by USB"). The Origin header is the road's own URL.
- [ ] **Step 1: Write the failing tests**: `roads puts the relay first and keeps the typed address`; `the identity
  round-trips through secure storage and Remove deletes it`; `an unreachable relay falls back to the next road within
  one request` (Review Focus 5; a fake adapter that fails the relay host); `Add this phone shows the 409 sentence`
  (Review Focus 4); `the Origin header follows the road`.
- [ ] **Step 2: FAIL** — `cd mobile && flutter test test/door_test.dart`
- [ ] **Step 3: Implement**: `SecurityContext(withTrustedRoots: false)` + `setTrustedCertificatesBytes(caPem)` +
  `useCertificateChainBytes(p12, password:)` + `usePrivateKeyBytes(p12, password:)`, used only for the relay road.
- [ ] **Step 4: PASS**, `flutter analyze` clean, then the whole `flutter test`.
- [ ] **Step 5: Commit** `feat(mobile): the private road with this phone's certificate`

### Task 7: Docs

**Files:** Modify `CLAUDE.md` (a Documentation Map line for this design and plan; in Global Constraints the port line
gains door **18805**), `docs/plans/2026-12-11-roost-phone-relay-design.md` (an "As built" section if anything moved).
- [ ] **Step 1:** write them, never naming the server, its address or its ports.
- [ ] **Step 2: Commit** `docs: the phone relay`

### Task 8 (controller, with the owner): Live setup and the end-to-end check

Not for a worker. The controller runs `python -m roost.door setup …` with the owner's values, shows the owner
`python -m roost.door server-commands` output, runs those lines on the server only after the owner's OK, records the
server's host key into `known_hosts`, runs `make door-install`, rebuilds the gateway, publishes phone 1.0.86, and the
owner adds the phone at home and tries Roost on mobile data with Tailscale off.
