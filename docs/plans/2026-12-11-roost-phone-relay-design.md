# The phone relay — design (owner, 2026-12-11)

## Intent

The owner reaches Roost from the phone on mobile data without Tailscale: Android has one VPN slot and the owner
needs it for other things, and the owner wants the connection under their own control, with nothing at home open to
the internet and nothing that gives away what it is. Tailscale stays as the emergency road.

## Goals

1. **A relay on a public server the owner controls** carries the phone's connection to the Mac. The Mac dials out to
   it over SSH (`ssh -R`, a launchd agent that reconnects), so nothing at home listens to the internet. The relay only
   splices bytes; it never holds a key, a certificate or data, and cannot read the traffic.
2. **The door.** A small process on the Mac (`roost/door/`, launchd, `127.0.0.1:18805` only) ends TLS and requires a
   client certificate that Roost issued and has not revoked, then splices the bytes to the gateway at
   `127.0.0.1:18800`. A connection without one is cut during the handshake: no page, no banner, no name.
3. **Roost's own small CA.** Roost makes its CA, the door's server certificate (the relay's address as its one IP or
   DNS name) and one client certificate per phone. No name in any of them says Roost or the owner (a random short
   common name). The CA key never leaves `~/Roost/data/door/` on the Mac (0600).
4. **Adding a phone.** In the phone app, while it already reaches Roost (home Wi-Fi over `adb reverse`, or Tailscale),
   Settings → Connection → Add this phone asks the gateway for a certificate (`POST /api/door/devices`, signed in,
   Origin checked); the gateway makes it and returns it once as a PKCS#12 with a one-time password, never stored on
   the Mac. The phone keeps it in its secure storage. Remove phone (`DELETE /api/door/devices/{id}`) revokes it: the
   door reads the allowed fingerprints file at every handshake, so a removed phone is locked out at once.
5. **Roads in order.** The app tries the relay first, then the Tailscale address when one is set; each kept as a
   gateway address. A road that fails is retried later; the app says which road it is on.
6. **Incognito on the server.** Generic names (a user, a socket and a service with no product name, no comments),
   random ports, a tunnel-only user (`restrict,port-forwarding,permitlisten=…,command=/usr/sbin/nologin`). What the
   names mean lives only in a local note on the Mac (`~/Roost/tunnel-notes.txt`), never in the repo, on the server or
   on GitHub. The repo never names the server, its address or its ports; they live in `~/Roost/data/door/relay.json`.
7. **A watch.** The Mac's tunnel agent posts one Roost line when the relay stays down (`DOOR_DOWN_AFTER_S`), and
   again when it is back.

## Non-goals

- Home network access for bots ("Your network"): a later design.
- The web app through the relay: the phone only (a browser would need the certificate installed by hand).
- A second relay: the design allows a list of roads; only one relay is built.

## Anti-goals

- Anything at home listening on the internet, or a listener on anything but 127.0.0.1 (CLAUDE.md).
- A relay that can read the traffic or holds a secret.
- A server change that touches anything else on that server.

## Approaches

1. **Tailscale only**: no work; uses the VPN slot (refused by the owner).
2. **Home router port forward with the certificate door**: no server; opens a port at home, exposes the home
   address, may be impossible behind the provider's shared address.
3. **An outbound tunnel to a server the owner controls, with the certificate door on the Mac (picked, owner
   2026-12-11)**: nothing open at home, the relay sees only locked bytes, the pattern already runs for the owner's
   other devices. Costs a server, which the owner has.
4. **Cloudflare Tunnel**: no server; a third company in the middle and in the TLS (refused: "under my control").

## Decisions

- Owner: approach 3, on the server the owner named, isolated from what else runs there and incognito; Tailscale as
  the emergency road; a home Pi is not the relay.
- My call: the door is Python stdlib `ssl` + `asyncio` (no new dependency), certificates with `cryptography`.
- My call: the door checks the client certificate's SHA-256 fingerprint against an allow file, so revocation needs no
  CRL.
- My call: `ROOST_EXTRA_ORIGINS` gains the relay's https origin, so the gateway's Origin check stays as it is.
- My call: the server side uses a systemd socket and `systemd-socket-proxyd`, hardened (`DynamicUser`,
  `ProtectSystem=strict`), and every command is shown to the owner before it runs.

## As built (2026-12-11)

What moved from the design while building it:

- The door speaks TLS 1.3 only, and holds at most 64 connections at once.
- The phone-list check runs on every connection and fails closed: a phone that is not on the list, or a list that cannot be read, ends the connection.
- The tunnel's key may only listen on and open its own tunnel port (`permitopen` as well as the listen limit).
- The tunnel runs `ssh` with `-F none` and trusts only the door's own known_hosts file.
- The printed server script refuses to touch anything that already exists, and its removal script also cleans a half-finished setup.
- The relay watch's back line (`relay_up`) goes only to the users who got the down line.
- A write that may have arrived is never sent again on a second road: a write moves only when the first road failed while opening (the TLS handshake included: a relay whose tunnel is down accepts and hangs up), before any byte left; a read moves on any connection failure.
- Final review (2026-12-11): the server's user and unit are random plain names setup makes up and keeps only in `relay.json` (`--ssh-user`, `--unit` override); the server's two scripts are 0600 files in `<data>/door/`, run from the Mac with `ssh root@<host> 'bash -s' < <file>` and never pasted into the server's shell; after a setup the gateway and the door are restarted (`make rebuild`, `make door-install`), and until then Add this phone answers 409 "Restart Roost to finish the relay setup."; the phone shows Add this phone only when the Mac says its relay is set up, and a gateway being left is asked to drop the phone first.
- The phone reads the PKCS#12 as the Mac makes it (PBES2 with AES), with no re-packing.
