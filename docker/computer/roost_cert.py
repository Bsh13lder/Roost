#!/usr/bin/python3
"""roost-cert <verb>: the owner's digital certificate in a bot's computer, after the owner's Yes (Vault: certificates).

The keeper runs this only from its signed route (docs/plans/2026-12-03-roost-vault-certificates.md C4, C5), with
`docker exec -i`; every secret comes on stdin as one JSON object, never in an argv. Brave reads the user NSS
database and its managed policies only at start, so the gateway restarts the browser after each call.

    nss-install    as uid 10002: stdin {"p12_b64", "password"}. The database in /home/comp/.pki/nssdb is made
                   again from empty and the file is imported with pk12util, its password read from a file. Both
                   secrets live only in a fresh 0700 folder in the home tmpfs, as 0600 files, removed in `finally`.
    nss-clear      as uid 10002: remove that database.
    policy-set     as root: stdin {"patterns": [site...], "issuer_cn", "subject_cn"}. Each site is checked with a
                   strict rule and the AutoSelectCertificateForUrls policy is built here, then written atomically
                   to /run/roost-cert/certs.json (0644), which /etc/brave/policies/managed/certs.json links to.
    policy-clear   as root: remove that file.

Exit codes: 0 done, 2 bad arguments or input, 3 the wrong user, 4 failed. A refusal or a failure is one fixed
word on stderr; nothing read from stdin and no tool's own output is ever printed. Standard library only.
"""

from __future__ import annotations

import base64
import binascii
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from typing import Any, Callable, Sequence, TextIO

COMP_UID = 10002                        # the computer's own user (COMPUTER_UID)
ROOT_UID = 0
HOME = "/home/comp"                     # a tmpfs: a computer restart forgets the database anyway
NSS_DIR = ".pki/nssdb"
POLICY_FILE = "/run/roost-cert/certs.json"
CERTUTIL, PK12UTIL = "/usr/bin/certutil", "/usr/bin/pk12util"
TOOL_TIMEOUT_S = 20
P12_MAX_BYTES = 65536                   # VAULT_CERT_FILE_MAX_BYTES
PASSWORD_MAX_CHARS = 256                # VAULT_CERT_PASSWORD_MAX_CHARS
SITES_MAX = 10                          # VAULT_CERT_SITES_MAX
NAME_MAX_CHARS = 256                    # a certificate's issuer or holder CN
STDIN_MAX_BYTES = 131072
_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_HOST = re.compile(rf"{_LABEL}(?:\.{_LABEL})+")
_HOST_MAX_CHARS = 253

EXIT_OK, EXIT_BAD, EXIT_WRONG_USER, EXIT_FAILED = 0, 2, 3, 4
BAD_ARGUMENTS, BAD_INPUT, WRONG_USER, FAILED = "bad_arguments", "bad_input", "wrong_user", "failed"

Run = Callable[[Sequence[str], float], int]


class Refused(Exception):
    def __init__(self, word: str, code: int) -> None:
        super().__init__(word)
        self.word = word
        self.code = code


def _run(argv: Sequence[str], timeout_s: float) -> int:
    """Run one tool with no shell, stdin closed and its output dropped (it may name the certificate)."""
    try:
        return subprocess.run(list(argv), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, timeout=timeout_s, check=False).returncode
    except subprocess.TimeoutExpired:
        return -1


# --- input ---------------------------------------------------------------------------------------------------

def _read_json(stdin: TextIO) -> dict[str, Any]:
    text = stdin.read(STDIN_MAX_BYTES + 1)
    if len(text) > STDIN_MAX_BYTES:
        raise Refused(BAD_INPUT, EXIT_BAD)
    try:
        data = json.loads(text)
    except ValueError:
        raise Refused(BAD_INPUT, EXIT_BAD) from None
    if not isinstance(data, dict):
        raise Refused(BAD_INPUT, EXIT_BAD)
    return data


def _exact_keys(data: dict[str, Any], keys: frozenset[str]) -> None:
    if set(data) != keys:
        raise Refused(BAD_INPUT, EXIT_BAD)


def _p12_bytes(value: Any) -> bytes:
    if not isinstance(value, str) or not value:
        raise Refused(BAD_INPUT, EXIT_BAD)
    try:
        raw = base64.b64decode(value, validate=True)
    except (binascii.Error, ValueError):
        raise Refused(BAD_INPUT, EXIT_BAD) from None
    if not raw or len(raw) > P12_MAX_BYTES:
        raise Refused(BAD_INPUT, EXIT_BAD)
    return raw


def _password(value: Any) -> str:
    if (not isinstance(value, str) or not value or len(value) > PASSWORD_MAX_CHARS
            or any(ch in value for ch in "\r\n\x00")):
        raise Refused(BAD_INPUT, EXIT_BAD)
    return value


def valid_host(host: Any) -> bool:
    """A site: two or more labels of [a-z0-9-] (no hyphen at either end), a top label with a letter, no port, path,
    wildcard or trailing dot."""
    if not isinstance(host, str) or len(host) > _HOST_MAX_CHARS or not _HOST.fullmatch(host):
        return False
    return any(ch.isalpha() for ch in host.rsplit(".", 1)[1])


def _name(value: Any) -> str:
    if (not isinstance(value, str) or not value.strip() or len(value) > NAME_MAX_CHARS
            or any(ord(ch) < 32 or ord(ch) == 127 for ch in value)):
        raise Refused(BAD_INPUT, EXIT_BAD)
    return value


def _sites(value: Any) -> tuple[str, ...]:
    if (not isinstance(value, list) or not 1 <= len(value) <= SITES_MAX or len(set(map(str, value))) != len(value)
            or not all(valid_host(v) for v in value)):
        raise Refused(BAD_INPUT, EXIT_BAD)
    return tuple(value)


def build_policy(sites: Sequence[str], issuer_cn: str, subject_cn: str) -> dict[str, list[str]]:
    """Brave's AutoSelectCertificateForUrls: one JSON string per site, built here from checked values only."""
    rule = {"ISSUER": {"CN": issuer_cn}, "SUBJECT": {"CN": subject_cn}}
    return {"AutoSelectCertificateForUrls": [
        json.dumps({"pattern": f"https://[*.]{site}", "filter": rule}) for site in sites
    ]}


# --- verbs ---------------------------------------------------------------------------------------------------

def _write_secret(path: str, data: bytes) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as handle:
        handle.write(data)


def _fresh_db(db: str) -> None:
    shutil.rmtree(db, ignore_errors=True)
    os.makedirs(db, mode=0o700)
    os.chmod(db, 0o700)


def _must(run: Run, argv: Sequence[str]) -> None:
    try:
        code = run(argv, TOOL_TIMEOUT_S)
    except OSError:
        raise Refused(FAILED, EXIT_FAILED) from None
    if code != 0:
        raise Refused(FAILED, EXIT_FAILED)


def nss_install(stdin: TextIO, run: Run, home: str) -> None:
    data = _read_json(stdin)
    _exact_keys(data, frozenset({"p12_b64", "password"}))
    p12, password = _p12_bytes(data["p12_b64"]), _password(data["password"])
    db, scratch = os.path.join(home, NSS_DIR), tempfile.mkdtemp(prefix=".roost-cert-", dir=home)
    try:
        os.chmod(scratch, 0o700)
        p12_path, pw_path = os.path.join(scratch, "c.p12"), os.path.join(scratch, "pw")
        _write_secret(p12_path, p12)
        _write_secret(pw_path, password.encode("utf-8"))
        _fresh_db(db)
        _must(run, [CERTUTIL, "-N", "-d", f"sql:{db}", "--empty-password"])
        _must(run, [PK12UTIL, "-i", p12_path, "-d", f"sql:{db}", "-w", pw_path])
    except OSError:
        raise Refused(FAILED, EXIT_FAILED) from None
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


def nss_clear(home: str) -> None:
    shutil.rmtree(os.path.join(home, NSS_DIR), ignore_errors=True)


def policy_set(stdin: TextIO, policy_file: str) -> None:
    data = _read_json(stdin)
    _exact_keys(data, frozenset({"patterns", "issuer_cn", "subject_cn"}))
    policy = build_policy(_sites(data["patterns"]), _name(data["issuer_cn"]), _name(data["subject_cn"]))
    folder = os.path.dirname(policy_file)
    fd, tmp = tempfile.mkstemp(prefix=".certs-", dir=folder)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(policy, handle)
        os.chmod(tmp, 0o644)
        os.replace(tmp, policy_file)
    except OSError:
        raise Refused(FAILED, EXIT_FAILED) from None
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def policy_clear(policy_file: str) -> None:
    try:
        os.unlink(policy_file)
    except FileNotFoundError:
        pass
    except OSError:
        raise Refused(FAILED, EXIT_FAILED) from None


VERB_UIDS = {"nss-install": COMP_UID, "nss-clear": COMP_UID, "policy-set": ROOT_UID, "policy-clear": ROOT_UID}


def main(argv: Sequence[str], *, stdin: TextIO = sys.stdin, err: TextIO = sys.stderr, run: Run = _run,
         geteuid: Callable[[], int] = os.geteuid, home: str = HOME, policy_file: str = POLICY_FILE) -> int:
    try:
        if len(argv) != 1 or argv[0] not in VERB_UIDS:
            raise Refused(BAD_ARGUMENTS, EXIT_BAD)
        verb = argv[0]
        if geteuid() != VERB_UIDS[verb]:
            raise Refused(WRONG_USER, EXIT_WRONG_USER)
        if verb == "nss-install":
            nss_install(stdin, run, home)
        elif verb == "nss-clear":
            nss_clear(home)
        elif verb == "policy-set":
            policy_set(stdin, policy_file)
        else:
            policy_clear(policy_file)
    except Refused as refused:
        err.write(refused.word + "\n")
        return refused.code
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
