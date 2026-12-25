"""The voice service's venv has no ``cryptography``: the config, and so the voice app, must load without it."""

from __future__ import annotations

import subprocess
import sys
import textwrap

import pytest

_REFUSE = textwrap.dedent(
    """
    import sys

    class Refuse:
        def find_spec(self, name, path=None, target=None):
            if name == "cryptography" or name.startswith("cryptography."):
                raise ImportError("cryptography is not installed here")
            return None

    sys.meta_path.insert(0, Refuse())
    """
)


def _run(body: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, "-c", _REFUSE + body], capture_output=True, text=True, check=False,
                          timeout=120)


def test_the_finder_really_refuses_cryptography() -> None:
    done = _run("import cryptography\n")

    assert done.returncode != 0
    assert "cryptography is not installed here" in done.stderr


@pytest.mark.parametrize("module", ["roost.config", "roost.door", "roost.door.paths", "roost.voice_host.app"])
def test_it_loads_without_cryptography(module: str) -> None:
    done = _run(f"import {module}\nassert 'cryptography' not in sys.modules\n")

    assert done.returncode == 0, done.stderr
