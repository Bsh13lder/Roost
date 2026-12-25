# Vault: certificates (owner, 2026-12-03)

The owner asked for a safe way for a bot to use their Spanish digital certificate (*firma digital*, a `.p12`/`.pfx`
file from FNMT and its password) on government sites (DGT, Agencia Tributaria, Seguridad Social, Cl@ve), "like the
Vault for passwords: the model never sees it, and it stays on my Mac".

## What the spike proved (2026-12-03, a throwaway `roost-spike-cert` container from `roost-computer:dev`)

- Brave on Linux reads the user NSS database (`$HOME/.pki/nssdb`) and the managed policies **only at start**. A
  certificate imported with `pk12util` while Brave runs is never offered (cases B and C); imported before a start, it
  is (case A). So every install and every removal is followed by a browser restart.
- `AutoSelectCertificateForUrls` with `{"pattern":"https://[*.]<site>","filter":{"ISSUER":{"CN":…},"SUBJECT":{"CN":…}}}`
  sends the certificate with no picker. Without it, headless Brave sends nothing.
- The policy file may be a symlink from `/etc/brave/policies/managed/certs.json` into a root-owned tmpfs.
- A `.p12` re-packed by `cryptography` (`pkcs12.serialize_key_and_certificates`, `BestAvailableEncryption`) with a
  one-time password imports with `pk12util -w <file>` (NSS 3.87, bookworm).
- The egress proxy is a CONNECT tunnel, so client-certificate TLS works end to end.

## Decisions

- **C1. Adding one (web, on the Mac).** Vault → Certificates → Add: the file, its password, a label and **Use on**
  (one to `VAULT_CERT_SITES_MAX` sites, e.g. `gob.es`, `seg-social.es`; a site is a host of two or more labels,
  never a bare top-level name; `gob.es` is allowed here even though it is a public suffix). The gateway opens the
  file with the password once (`roost/vault/cert_file.py`) and refuses a wrong password, a file with no private key,
  an expired certificate or a file over `VAULT_CERT_FILE_MAX_BYTES`. **The password is never stored**: Roost keeps
  the key and certificate chain as PEM, sealed (`enc:v2`). The holder's name (subject CN), the issuer CN and the
  expiry are shown on the list.
- **C2. The phone** lists certificates and deletes them; adding one is on the Mac's web page (the file lives there).
- **C3. `use_certificate(site)`**, a screen tool for a bot on its Linux computer: the bot is on a page that asks for
  a certificate (the page's host must be in the run's fence and served by one of the certificate's Use on sites,
  `host_serves`). **Always an Ask card, in every mode, with no Always**: "Use your digital certificate on
  {host}?", rows Certificate (label · holder), Site, Allowed on (the Use on sites), Until ("the end of this task").
  A routine run's card waits for the routine's next run and then counts as a No; a handoff or room run can't show
  one and is told it needs your OK. The owner-chat reviewer never runs it.
  The model never sees the file, the key or any password: its results say only what happened.
- **C4. Yes** has Roost (never the model) install it: a fresh one-time password, the re-packed `.p12` and the
  policy go to the keeper's signed `POST /desks/{id}/computer/certificate` (`verb` `install`); the keeper runs
  `roost-cert` in the computer (as uid 10002 for the NSS database, as root for the policy), with the secrets on
  stdin only, never in an argv, a log or an audit. Then the browser restarts (Brave is closed; the next DevTools
  call starts a fresh one) and the page the card was for opens again. The chat shows "Using your certificate on
  {host} until this task ends".
  **Security review (2026-12-03).** The NSS database (empty password, uid 10002) is readable by every other app
  the bot opens on its full computer, which runs as the same uid. So: (1) `install` first **stops and starts the
  computer** through the keeper's `ComputerManager` (its own `stop`/`start`; a paused computer is stopped the same
  way), so the home tmpfs is fresh and none of the bot's processes can watch, copy or race the import; Brave then
  starts on the next DevTools call, so the gateway's separate `restart_browser` is gone and the desk's next page
  call reconnects on the dead connection (`page_keeping.py`); a failure after the start stops the computer again.
  (3) While a `cert_installs` row exists for the bot, `open_app` opens only the browser and every look or act with
  another window in front is refused ("Your digital certificate is loaded, so only the browser can be used until
  this task ends."; `runner_desktop.py`). (4) `brave-policies.json` sets `ClientCertificateManagementAllowed: 2`,
  so Brave's own certificate manager can't view, import or back up the certificate with its key. (5a) The card's
  Use on sites ride hidden in the stored call (`certificate_sites`); a Yes after they changed installs nothing.
- **C5. Removal**: after the run the Yes continues is done (`cert_installs.clear_after_item_id`, like a sign-in's
  `site_logins.clear_after_item_id`), after `VAULT_CERT_INSTALL_MAX_MIN` minutes at most (the scheduler's sweep), and
  at gateway boot for any install row left. `verb` `remove` deletes the NSS database and the policy, then the browser
  restarts. The NSS database lives in the home tmpfs and the policy in the `/run/roost-cert` tmpfs, so a computer
  restart forgets both anyway.
  **Security review (2026-12-03), (2).** Removal is now a **stop of the computer** through the manager: the tmpfs
  goes with the database, any copy of it, the scratch folder and the policy. `nss-clear` and `policy-clear` still
  run first on a running computer, their failure ignored; a paused computer is stopped too (its row is no longer
  kept), a stopped or absent one has nothing left. The row goes once the keeper's `remove` succeeds; no browser
  restart is needed.
- **C6. Signing documents** with AutoFirma (a separate desktop app) is not covered: only signing in and identifying
  yourself on a site with the certificate.

## Contract

- Schema **v54**: `vault_certificates (id, user_id, label, holder, issuer, sites, bundle, not_after, created_at,
  last_used_at)` — `label`, `holder`, `issuer`, `sites` (JSON list) and `bundle` (PEM) sealed under
  `vault_certificates:<column>`; `not_after` a plaintext UTC ISO timestamp. `cert_installs (bot_id PRIMARY KEY,
  user_id, certificate_id, clear_after_item_id, installed_at)`.
- Routes: `GET /api/vault/certificates` → `[{id, label, holder, issuer, sites, not_after, created_at,
  last_used_at}]`; `POST /api/vault/certificates` JSON `{file_b64, password, label, sites}` → 201 that row (422
  "That file or password didn't work." for anything wrong, never echoing; 409 when full); `PATCH
  /api/vault/certificates/{id}` `{label?, sites?}`; `DELETE /api/vault/certificates/{id}` → 204. Another user's id
  is 404. Hand-validated bodies, like Vault: passwords.
- Keeper: `POST /desks/{bot_id}/computer/certificate`, signed body `{verb: "install"|"remove", p12_b64?,
  password?, patterns?, issuer_cn?, subject_cn?}` → `{"ok": true}`; 409 `asleep` (an install on a stopped or absent
  computer), 500 `certificate failed`.
- Image: `libnss3-tools` (MPL-2.0), `/usr/local/bin/roost-cert`, the symlink; `computers.py` adds the tmpfs
  `/run/roost-cert` (root, 0755, 1m). Existing computers are remade once (the profile volume, and so sign-ins, stay).

## Constants

`VAULT_CERT_FILE_MAX_BYTES = 65536`, `VAULT_CERTS_MAX = 20`, `VAULT_CERT_SITES_MAX = 10`,
`VAULT_CERT_LABEL_MAX_CHARS = 80`, `VAULT_CERT_PASSWORD_MAX_CHARS = 256`, `VAULT_CERT_INSTALL_MAX_MIN = 30`,
`CERT_NSS_NICKNAME = "roost"`.
