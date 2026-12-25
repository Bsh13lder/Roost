"""The keeper's audit log rotates by size like the other logs (2026-11-17: it had grown to 11 MB, one
``mac_grants`` line every 30 s)."""

from __future__ import annotations

import json

from roost.keeper.audit import AuditLog
from roost.log_rotation import LOG_BACKUP_COUNT


def test_the_audit_log_rotates_past_its_size_and_keeps_a_few(tmp_path):
    path = tmp_path / "keeper-audit.log"
    log = AuditLog(path, max_bytes=300)

    for n in range(40):
        log.record("mac_grants", f"bot-{n}", "ok")

    kept = sorted(p.name for p in tmp_path.iterdir())
    assert kept == ["keeper-audit.log", *(f"keeper-audit.log.{i}" for i in range(1, LOG_BACKUP_COUNT + 1))]
    assert path.stat().st_size <= 300
    last = json.loads(path.read_text().splitlines()[-1])
    assert last["bot_id"] == "bot-39"


def test_a_small_audit_log_is_one_file(tmp_path):
    path = tmp_path / "keeper-audit.log"
    AuditLog(path).record("input", "b", "ok", verb="click")

    assert [p.name for p in tmp_path.iterdir()] == ["keeper-audit.log"]
    assert json.loads(path.read_text())["verb"] == "click"
