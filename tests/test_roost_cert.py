"""roost-cert (docs/plans/2026-12-03-roost-vault-certificates.md C4, C5): the certificate inside the computer.

Pure tests with a fake ``run`` and temp folders: nothing here starts certutil, pk12util, Brave or Docker. They pin
the argv of every NSS call, the uid each verb must run as, the strict site rule, the policy Roost builds itself,
and that no secret ever reaches stderr or survives the call on disk."""

from __future__ import annotations

import base64
import importlib.util
import io
import json
import os
import sys
from pathlib import Path

import pytest

_DIR = Path(__file__).resolve().parents[1] / "docker" / "computer"


def _load():
    spec = importlib.util.spec_from_file_location("roost_cert", _DIR / "roost_cert.py")
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    sys.modules["roost_cert"] = module
    spec.loader.exec_module(module)
    return module


rc = _load()

P12 = b"\x30\x82fake-p12-bytes"
PASSWORD = "one-time-Secret-Value-123"
ISSUER = "AC FNMT Usuarios"
SUBJECT = "GARCIA LOPEZ JUAN - 12345678Z"


class FakeRun:
    """Records each argv and what the temp files held at that moment; ``codes`` scripts the exit codes."""

    def __init__(self, codes: list[int] | None = None) -> None:
        self.calls: list[list[str]] = []
        self.seen: dict[str, bytes] = {}
        self.codes = list(codes or [])

    def __call__(self, argv, timeout_s) -> int:
        argv = list(argv)
        self.calls.append(argv)
        for flag in ("-i", "-w"):
            if flag in argv:
                path = argv[argv.index(flag) + 1]
                self.seen[flag] = Path(path).read_bytes()
                assert os.stat(path).st_mode & 0o777 == 0o600
                assert os.stat(Path(path).parent).st_mode & 0o777 == 0o700
        return self.codes.pop(0) if self.codes else 0


def _main(verb, payload, *, uid, tmp_path, run=None, raw: str | None = None):
    err = io.StringIO()
    stdin = io.StringIO(raw if raw is not None else json.dumps(payload))
    code = rc.main([verb], stdin=stdin, err=err, run=run or FakeRun(), geteuid=lambda: uid,
                   home=str(tmp_path / "home"), policy_file=str(tmp_path / "run" / "certs.json"))
    return code, err.getvalue()


@pytest.fixture(autouse=True)
def _dirs(tmp_path):
    (tmp_path / "home").mkdir()
    (tmp_path / "run").mkdir()


def _install_body(**over):
    return {"p12_b64": base64.b64encode(P12).decode(), "password": PASSWORD, **over}


def _policy_body(**over):
    return {"patterns": ["gob.es", "seg-social.es"], "issuer_cn": ISSUER, "subject_cn": SUBJECT, **over}


# --- nss-install ---------------------------------------------------------------------------------------------

def test_install_recreates_the_database_and_imports_with_a_password_file(tmp_path):
    old = tmp_path / "home" / ".pki" / "nssdb"
    old.mkdir(parents=True)
    (old / "stale.db").write_text("old")
    run = FakeRun()
    code, err = _main("nss-install", _install_body(), uid=10002, tmp_path=tmp_path, run=run)
    assert (code, err) == (0, "")
    db = f"sql:{tmp_path / 'home' / '.pki' / 'nssdb'}"
    certutil, pk12util = run.calls
    assert certutil == ["/usr/bin/certutil", "-N", "-d", db, "--empty-password"]
    assert pk12util[:2] == ["/usr/bin/pk12util", "-i"] and pk12util[3:5] == ["-d", db] and pk12util[5] == "-w"
    assert run.seen == {"-i": P12, "-w": PASSWORD.encode()}
    assert not (old / "stale.db").exists()
    assert os.stat(old).st_mode & 0o777 == 0o700
    assert PASSWORD not in " ".join(sum(run.calls, []))


def test_install_leaves_no_secret_files_behind_even_when_it_fails(tmp_path):
    code, err = _main("nss-install", _install_body(), uid=10002, tmp_path=tmp_path, run=FakeRun([0, 1]))
    assert (code, err.strip()) == (rc.EXIT_FAILED, "failed")
    leftovers = [p.name for p in (tmp_path / "home").iterdir() if p.name != ".pki"]
    assert leftovers == []


def test_install_failure_of_certutil_stops_before_the_import(tmp_path):
    run = FakeRun([1])
    code, _ = _main("nss-install", _install_body(), uid=10002, tmp_path=tmp_path, run=run)
    assert code == rc.EXIT_FAILED and len(run.calls) == 1


def test_a_run_that_cannot_start_is_a_failure_word_only(tmp_path):
    def broken(argv, timeout_s):
        raise OSError("no certutil")
    code, err = _main("nss-install", _install_body(), uid=10002, tmp_path=tmp_path, run=broken)
    assert (code, err.strip()) == (rc.EXIT_FAILED, "failed")


@pytest.mark.parametrize("body", [
    {}, {"password": PASSWORD}, _install_body(p12_b64="not base64!!"), _install_body(p12_b64=""),
    _install_body(password=7), _install_body(password="a\nb"), _install_body(password="x" * 257),
    _install_body(p12_b64=base64.b64encode(b"x" * 65537).decode()), _install_body(extra=1), [],
])
def test_a_bad_install_body_is_refused_and_never_echoed(tmp_path, body):
    run = FakeRun()
    code, err = _main("nss-install", body, uid=10002, tmp_path=tmp_path, run=run)
    assert (code, err.strip()) == (rc.EXIT_BAD, "bad_input")
    assert run.calls == [] and PASSWORD not in err


def test_stdin_that_is_not_json_or_too_long_is_refused(tmp_path):
    assert _main("nss-install", None, uid=10002, tmp_path=tmp_path, raw="{nope")[0] == rc.EXIT_BAD
    assert _main("nss-install", None, uid=10002, tmp_path=tmp_path, raw="x" * (rc.STDIN_MAX_BYTES + 1))[0] == rc.EXIT_BAD


def test_install_and_clear_refuse_root(tmp_path):
    for verb, body in (("nss-install", _install_body()), ("nss-clear", None)):
        code, err = _main(verb, body, uid=0, tmp_path=tmp_path, raw="" if body is None else None)
        assert (code, err.strip()) == (rc.EXIT_WRONG_USER, "wrong_user")


def test_clear_removes_the_database(tmp_path):
    db = tmp_path / "home" / ".pki" / "nssdb"
    db.mkdir(parents=True)
    (db / "cert9.db").write_text("x")
    assert _main("nss-clear", None, uid=10002, tmp_path=tmp_path, raw="") == (0, "")
    assert not db.exists()
    assert _main("nss-clear", None, uid=10002, tmp_path=tmp_path, raw="") == (0, "")   # nothing there: still fine


# --- policy-set / policy-clear -------------------------------------------------------------------------------

def test_policy_is_built_by_roost_one_pattern_per_site(tmp_path):
    code, err = _main("policy-set", _policy_body(), uid=0, tmp_path=tmp_path)
    assert (code, err) == (0, "")
    path = tmp_path / "run" / "certs.json"
    assert os.stat(path).st_mode & 0o777 == 0o644
    policy = json.loads(path.read_text())
    entries = [json.loads(e) for e in policy["AutoSelectCertificateForUrls"]]
    assert list(policy) == ["AutoSelectCertificateForUrls"]
    assert entries == [
        {"pattern": "https://[*.]gob.es", "filter": {"ISSUER": {"CN": ISSUER}, "SUBJECT": {"CN": SUBJECT}}},
        {"pattern": "https://[*.]seg-social.es", "filter": {"ISSUER": {"CN": ISSUER}, "SUBJECT": {"CN": SUBJECT}}},
    ]
    assert [p.name for p in (tmp_path / "run").iterdir()] == ["certs.json"]   # no temp file left


def test_build_policy_escapes_any_quote_in_a_name():
    policy = rc.build_policy(("gob.es",), 'A "B"', "C\\D")
    entry = json.loads(policy["AutoSelectCertificateForUrls"][0])
    assert entry["filter"] == {"ISSUER": {"CN": 'A "B"'}, "SUBJECT": {"CN": "C\\D"}}


@pytest.mark.parametrize("host", [
    "es", "gob.es.", ".gob.es", "GOB.ES", "gob..es", "-gob.es", "gob-.es", "*.gob.es", "gob.es/x", "gob.es:443",
    "https://gob.es", "1.2.3.4", "gob.es ", "góbierno.es", "a" * 64 + ".es", "",
])
def test_a_bad_site_is_refused(host):
    assert rc.valid_host(host) is False


@pytest.mark.parametrize("host", ["gob.es", "seg-social.es", "sede.agenciatributaria.gob.es", "x1.dgt.es"])
def test_a_good_site_passes(host):
    assert rc.valid_host(host) is True


@pytest.mark.parametrize("body", [
    _policy_body(patterns=[]), _policy_body(patterns=["es"]), _policy_body(patterns="gob.es"),
    _policy_body(patterns=["gob.es", "gob.es"]), _policy_body(patterns=[f"s{i}.es" for i in range(11)]),
    _policy_body(issuer_cn=""), _policy_body(subject_cn=None), _policy_body(subject_cn="a\x00b"),
    _policy_body(issuer_cn="x" * 257), _policy_body(extra=True),
])
def test_a_bad_policy_body_is_refused(tmp_path, body):
    code, err = _main("policy-set", body, uid=0, tmp_path=tmp_path)
    assert (code, err.strip()) == (rc.EXIT_BAD, "bad_input")
    assert not (tmp_path / "run" / "certs.json").exists()


def test_policy_verbs_refuse_the_computers_user(tmp_path):
    assert _main("policy-set", _policy_body(), uid=10002, tmp_path=tmp_path)[0] == rc.EXIT_WRONG_USER
    assert _main("policy-clear", None, uid=10002, tmp_path=tmp_path, raw="")[0] == rc.EXIT_WRONG_USER


def test_policy_clear_removes_the_file_and_is_fine_when_absent(tmp_path):
    _main("policy-set", _policy_body(), uid=0, tmp_path=tmp_path)
    assert _main("policy-clear", None, uid=0, tmp_path=tmp_path, raw="") == (0, "")
    assert not (tmp_path / "run" / "certs.json").exists()
    assert _main("policy-clear", None, uid=0, tmp_path=tmp_path, raw="") == (0, "")


@pytest.mark.parametrize("argv", [[], ["nope"], ["nss-clear", "extra"]])
def test_bad_arguments(tmp_path, argv):
    err = io.StringIO()
    code = rc.main(argv, stdin=io.StringIO(""), err=err, run=FakeRun(), geteuid=lambda: 0,
                   home=str(tmp_path / "home"), policy_file=str(tmp_path / "run" / "certs.json"))
    assert (code, err.getvalue().strip()) == (rc.EXIT_BAD, "bad_arguments")


def test_the_limits_match_roosts_constants():
    from roost.constants import VAULT_CERT_FILE_MAX_BYTES, VAULT_CERT_PASSWORD_MAX_CHARS, VAULT_CERT_SITES_MAX
    assert rc.P12_MAX_BYTES == VAULT_CERT_FILE_MAX_BYTES
    assert rc.PASSWORD_MAX_CHARS == VAULT_CERT_PASSWORD_MAX_CHARS
    assert rc.SITES_MAX == VAULT_CERT_SITES_MAX
    assert rc.COMP_UID == 10002
