"""The door's device list: which phones may come in."""

from __future__ import annotations

import logging
import os
from pathlib import Path

import pytest

from roost.door.devices import Device, DeviceList, allowed_fingerprints
from roost.door.paths import DoorError, DoorPaths, door_paths

FP_A = "a" * 64
FP_B = "b" * 64
FP_C = "c" * 64


def _paths(tmp_path: Path) -> DoorPaths:
    return door_paths(tmp_path / "data")


def _device(device_id: str, user_id: str, fingerprint: str) -> Device:
    return Device(id=device_id, user_id=user_id, label="Phone · 11 Dec 2026",
                  fingerprint=fingerprint, created_at="2026-12-11T10:00:00+00:00")


def test_an_empty_list_lets_nobody_in(tmp_path: Path) -> None:
    paths = _paths(tmp_path)
    assert DeviceList.load(paths) == ()
    assert allowed_fingerprints(paths) == frozenset()
    assert DeviceList.remove(paths, "u1", "d1") is False


def test_add_list_remove_is_per_user(tmp_path: Path) -> None:
    paths = _paths(tmp_path)
    mine, theirs = _device("d1", "u1", FP_A), _device("d2", "u2", FP_B)
    DeviceList.add(paths, mine)
    DeviceList.add(paths, theirs)
    assert DeviceList.load(paths) == (mine, theirs)
    assert allowed_fingerprints(paths) == frozenset({FP_A, FP_B})

    assert DeviceList.remove(paths, "u1", "d2") is False  # another user's phone
    assert DeviceList.load(paths) == (mine, theirs)
    assert DeviceList.remove(paths, "u2", "d2") is True
    assert DeviceList.load(paths) == (mine,)
    assert allowed_fingerprints(paths) == frozenset({FP_A})
    assert DeviceList.remove(paths, "u2", "d2") is False


def test_the_same_phone_is_not_added_twice(tmp_path: Path) -> None:
    paths = _paths(tmp_path)
    DeviceList.add(paths, _device("d1", "u1", FP_A))
    with pytest.raises(DoorError):
        DeviceList.add(paths, _device("d1", "u2", FP_B))
    with pytest.raises(DoorError):
        DeviceList.add(paths, _device("d3", "u1", FP_A))
    assert allowed_fingerprints(paths) == frozenset({FP_A})


@pytest.mark.parametrize("fingerprint", ["", "A" * 64, "a" * 63, "g" * 64])
def test_a_device_needs_a_real_fingerprint(fingerprint: str) -> None:
    with pytest.raises(ValueError):
        _device("d1", "u1", fingerprint)


def test_a_device_needs_its_ids() -> None:
    with pytest.raises(ValueError):
        _device("", "u1", FP_A)
    with pytest.raises(ValueError):
        _device("d1", "", FP_A)


def test_a_half_written_file_keeps_the_last_good_set(tmp_path: Path) -> None:
    warm, cold = _paths(tmp_path / "warm"), _paths(tmp_path / "cold")
    DeviceList.add(warm, _device("d1", "u1", FP_A))
    assert allowed_fingerprints(warm) == frozenset({FP_A})
    warm.devices.write_text('{"devices": [{"id": "d1", "us')
    assert allowed_fingerprints(warm) == frozenset({FP_A})
    assert allowed_fingerprints(warm) == frozenset({FP_A})
    with pytest.raises(DoorError):
        DeviceList.load(warm)
    with pytest.raises(DoorError):  # a write never papers over a broken file
        DeviceList.add(warm, _device("d2", "u1", FP_B))

    cold.root.mkdir(parents=True)
    cold.devices.write_text("garbage")
    assert allowed_fingerprints(cold) == frozenset()  # nobody comes in, and no crash
    for text in ("[]", '{"devices": [{"id": "d1"}]}', '{"devices": 3}'):
        cold.devices.write_text(text)
        assert allowed_fingerprints(cold) == frozenset()


def test_a_change_on_disk_is_seen_and_a_good_file_heals_the_cache(tmp_path: Path) -> None:
    paths = _paths(tmp_path)
    DeviceList.add(paths, _device("d1", "u1", FP_A))
    assert allowed_fingerprints(paths) == frozenset({FP_A})
    DeviceList.add(paths, _device("d2", "u1", FP_B))
    assert allowed_fingerprints(paths) == frozenset({FP_A, FP_B})
    paths.devices.write_text("garbage")
    assert allowed_fingerprints(paths) == frozenset({FP_A, FP_B})
    paths.devices.unlink()
    DeviceList.add(paths, _device("d3", "u1", FP_C))
    assert allowed_fingerprints(paths) == frozenset({FP_C})
    assert DeviceList.remove(paths, "u1", "d3") is True
    assert allowed_fingerprints(paths) == frozenset()


def test_writes_are_atomic_and_0600(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    paths = _paths(tmp_path)
    DeviceList.add(paths, _device("d1", "u1", FP_A))
    assert paths.devices.stat().st_mode & 0o777 == 0o600
    assert paths.root.stat().st_mode & 0o777 == 0o700
    good = paths.devices.read_bytes()

    replaced: list[tuple[Path, Path]] = []
    real_replace = os.replace

    def spy(src, dst, **kwargs):  # noqa: ANN001, ANN003
        src_path = Path(src)
        assert src_path.parent == paths.root and src_path != paths.devices
        assert src_path.stat().st_mode & 0o777 == 0o600
        assert paths.devices.read_bytes() == good  # the old file is whole until the swap
        replaced.append((src_path, Path(dst)))
        real_replace(src, dst, **kwargs)

    monkeypatch.setattr(os, "replace", spy)
    DeviceList.add(paths, _device("d2", "u1", FP_B))
    assert [dst for _src, dst in replaced] == [paths.devices]
    assert sorted(p.name for p in paths.root.iterdir()) == [paths.devices.name]  # no temp file left

    def broken(src, dst, **kwargs):  # noqa: ANN001, ANN003
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", broken)
    after_two = paths.devices.read_bytes()
    with pytest.raises(OSError):
        DeviceList.add(paths, _device("d3", "u1", FP_C))
    assert paths.devices.read_bytes() == after_two
    assert sorted(p.name for p in paths.root.iterdir()) == [paths.devices.name]


def test_an_unreadable_file_is_warned_about_once_per_change(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    paths = _paths(tmp_path)
    DeviceList.add(paths, _device("d1", "u1", FP_A))
    assert allowed_fingerprints(paths) == frozenset({FP_A})

    def warnings() -> int:
        return sum(1 for r in caplog.records if r.name == "roost.door.devices" and r.levelno == logging.WARNING)

    with caplog.at_level(logging.WARNING, logger="roost.door.devices"):
        paths.devices.write_text("garbage")
        for _ in range(5):  # the door asks on every handshake
            assert allowed_fingerprints(paths) == frozenset({FP_A})
        assert warnings() == 1
        paths.devices.write_text("other garbage, a new stamp")
        for _ in range(3):
            assert allowed_fingerprints(paths) == frozenset({FP_A})
        assert warnings() == 2
        paths.devices.unlink()
        DeviceList.add(paths, _device("d2", "u1", FP_B))
        assert allowed_fingerprints(paths) == frozenset({FP_B})
        paths.devices.write_text("garbage")
        assert allowed_fingerprints(paths) == frozenset({FP_B})
        assert allowed_fingerprints(paths) == frozenset({FP_B})
        assert warnings() == 3
