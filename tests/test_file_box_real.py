"""Real-browser check of ``put_file`` (marker ``desk``; owner 2026-12-05: "photo upload is important").

A throwaway headless Brave (its own temp profile, CDP on a random 127.0.0.1 port, never 9222) loads a small page
like a portfolio form: a hidden ``<input type=file>`` behind an Upload button whose ``change`` handler reads the
file. ``put_file`` must give that page the exact JPEG bytes, by the input's backend node and by the node
``Page.fileChooserOpened`` reports after a real click, and must refuse a PNG-only box.

Run explicitly: ``uv run pytest -m desk tests/test_file_box_real.py -q``.
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import io
import json
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any

import pytest
import websockets
from PIL import Image

from roost.desk.file_box import BOX_OFF, NOT_IMAGES, PUT, put_file

pytestmark = pytest.mark.desk

_BRAVE = "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser"
_START_TIMEOUT_S = 20
_PAGE = """<!doctype html><html><body>
<button id="up" onclick="document.getElementById('f').click()">Upload</button>
<input id="f" type="file" accept="image/*,.pdf" style="display:none">
<input id="png" type="file" accept="image/png">
<input id="off" type="file" accept="image/*" disabled>
<input id="clears" type="file" accept="image/jpg,image/jpeg,image/png,image/gif" style="display:none">
<script>
window.got = null;
document.getElementById('f').addEventListener('change', async (e) => {
  const file = e.target.files[0];
  const bytes = new Uint8Array(await file.arrayBuffer());
  window.got = {name: file.name, type: file.type, size: file.size, head: Array.from(bytes.slice(0, 3))};
});
window.taken = null;
document.getElementById('clears').addEventListener('change', (e) => {
  window.taken = e.target.files[0] ? e.target.files[0].size : -1;
  e.target.value = '';   // like Upwork: read the pick, then empty the box so the same file can be picked again
});
</script></body></html>"""


class _Cdp:
    """The smallest flat-session CDP client: replies are whole messages, like Roost's ``CdpSender``."""

    def __init__(self, socket: Any) -> None:
        self._socket = socket
        self._next = 0
        self.events: list[dict] = []

    async def send(self, method: str, params: dict | None = None, session_id: str | None = None) -> dict:
        self._next += 1
        message: dict[str, Any] = {"id": self._next, "method": method, "params": params or {}}
        if session_id:
            message["sessionId"] = session_id
        await self._socket.send(json.dumps(message))
        while True:
            reply = json.loads(await self._socket.recv())
            if reply.get("id") == self._next:
                return reply
            self.events.append(reply)

    async def event(self, method: str, timeout_s: float = 5.0) -> dict:
        deadline = time.monotonic() + timeout_s
        while time.monotonic() < deadline:
            for found in self.events:
                if found.get("method") == method:
                    return found
            with contextlib.suppress(asyncio.TimeoutError):
                self.events.append(json.loads(await asyncio.wait_for(self._socket.recv(), 0.5)))
        raise AssertionError(f"no {method}")


def _jpeg() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (40, 30), (200, 80, 40)).save(out, "JPEG")
    return out.getvalue()


@pytest.fixture
def brave_ws(tmp_path: Path):
    if not Path(_BRAVE).exists():
        pytest.skip("Brave is not installed")
    profile = tmp_path / "profile"
    process = subprocess.Popen([_BRAVE, "--headless=new", f"--user-data-dir={profile}", "--remote-debugging-port=0",
                                "--remote-debugging-address=127.0.0.1", "--no-first-run",
                                "--no-default-browser-check", "about:blank"],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        port_file = profile / "DevToolsActivePort"
        deadline = time.monotonic() + _START_TIMEOUT_S
        while not port_file.exists() and time.monotonic() < deadline:
            time.sleep(0.2)
        lines = port_file.read_text().split()
        assert int(lines[0]) != 9222
        yield f"ws://127.0.0.1:{lines[0]}{lines[1]}"
    finally:
        process.terminate()
        with contextlib.suppress(subprocess.TimeoutExpired):
            process.wait(10)
        shutil.rmtree(profile, ignore_errors=True)


async def _open_page(cdp: _Cdp) -> str:
    target = await cdp.send("Target.createTarget", {"url": "about:blank"})
    attached = await cdp.send("Target.attachToTarget", {"targetId": target["result"]["targetId"], "flatten": True})
    session = attached["result"]["sessionId"]
    await cdp.send("Page.enable", {}, session_id=session)
    url = "data:text/html;base64," + base64.b64encode(_PAGE.encode()).decode()
    await cdp.send("Page.navigate", {"url": url}, session_id=session)
    await cdp.event("Page.loadEventFired")
    return session


async def _backend_id(cdp: _Cdp, session: str, selector: str) -> int:
    root = await cdp.send("DOM.getDocument", {}, session_id=session)
    node = await cdp.send("DOM.querySelector", {"nodeId": root["result"]["root"]["nodeId"], "selector": selector},
                          session_id=session)
    described = await cdp.send("DOM.describeNode", {"nodeId": node["result"]["nodeId"]}, session_id=session)
    return described["result"]["node"]["backendNodeId"]


async def _got(cdp: _Cdp, session: str) -> dict | None:
    for _ in range(20):
        reply = await cdp.send("Runtime.evaluate", {"expression": "window.got", "returnByValue": True},
                               session_id=session)
        value = reply["result"]["result"].get("value")
        if value:
            return value
        await asyncio.sleep(0.1)
    return None


async def test_a_hidden_file_box_gets_the_exact_jpeg_and_the_page_reads_it(brave_ws):
    data = _jpeg()
    async with websockets.connect(brave_ws, max_size=None) as socket:
        cdp = _Cdp(socket)
        session = await _open_page(cdp)
        node = await _backend_id(cdp, session, "#f")
        assert await put_file(cdp, session, node, "picture-1.jpg", "image/jpeg", data) == PUT
        got = await _got(cdp, session)
    assert got == {"name": "picture-1.jpg", "type": "image/jpeg", "size": len(data), "head": [0xFF, 0xD8, 0xFF]}


async def test_the_box_a_real_click_opened_takes_the_picture_and_no_picker_shows(brave_ws):
    data = _jpeg()
    async with websockets.connect(brave_ws, max_size=None) as socket:
        cdp = _Cdp(socket)
        session = await _open_page(cdp)
        await cdp.send("Page.setInterceptFileChooserDialog", {"enabled": True}, session_id=session)
        box = await cdp.send("Runtime.evaluate", {
            "expression": "JSON.stringify(document.getElementById('up').getBoundingClientRect())",
            "returnByValue": True}, session_id=session)
        rect = json.loads(box["result"]["result"]["value"])
        x, y = rect["x"] + rect["width"] / 2, rect["y"] + rect["height"] / 2
        for kind in ("mousePressed", "mouseReleased"):
            await cdp.send("Input.dispatchMouseEvent", {"type": kind, "x": x, "y": y, "button": "left",
                                                        "clickCount": 1}, session_id=session)
        opened = await cdp.event("Page.fileChooserOpened")
        node = opened["params"]["backendNodeId"]
        assert node == await _backend_id(cdp, session, "#f")
        assert await put_file(cdp, session, node, "picture-2.jpg", "image/jpeg", data) == PUT
        got = await _got(cdp, session)
    assert got is not None and got["size"] == len(data) and got["name"] == "picture-2.jpg"


async def test_a_png_only_box_gets_nothing(brave_ws):
    async with websockets.connect(brave_ws, max_size=None) as socket:
        cdp = _Cdp(socket)
        session = await _open_page(cdp)
        node = await _backend_id(cdp, session, "#png")
        assert await put_file(cdp, session, node, "picture-1.jpg", "image/jpeg", _jpeg()) == NOT_IMAGES
        count = await cdp.send("Runtime.evaluate", {"expression": "document.getElementById('png').files.length",
                                                    "returnByValue": True}, session_id=session)
    assert count["result"]["result"]["value"] == 0


async def test_a_box_the_page_empties_after_reading_it_still_counts_as_put(brave_ws):
    data = _jpeg()
    async with websockets.connect(brave_ws, max_size=None) as socket:
        cdp = _Cdp(socket)
        session = await _open_page(cdp)
        node = await _backend_id(cdp, session, "#clears")
        assert await put_file(cdp, session, node, "picture-1.jpg", "image/jpeg", data) == PUT
        taken = await cdp.send("Runtime.evaluate", {"expression": "window.taken", "returnByValue": True},
                               session_id=session)
    assert taken["result"]["result"]["value"] == len(data)


async def test_a_switched_off_box_gets_nothing_and_says_so(brave_ws):
    async with websockets.connect(brave_ws, max_size=None) as socket:
        cdp = _Cdp(socket)
        session = await _open_page(cdp)
        node = await _backend_id(cdp, session, "#off")
        assert await put_file(cdp, session, node, "picture-1.jpg", "image/jpeg", _jpeg()) == BOX_OFF


async def test_a_pdf_goes_into_a_box_that_lists_pdf_and_a_png_box_names_its_list(brave_ws):
    """upload_file (2026-12-19): any file by its own mime and extension; a box that leaves it out says what it takes."""
    data = b"%PDF-1.4\n" + b"x" * 64
    async with websockets.connect(brave_ws, max_size=None) as socket:
        cdp = _Cdp(socket)
        session = await _open_page(cdp)
        node = await _backend_id(cdp, session, "#f")
        assert await put_file(cdp, session, node, "cv.pdf", "application/pdf", data) == PUT
        got = await _got(cdp, session)
        png = await _backend_id(cdp, session, "#png")
        assert await put_file(cdp, session, png, "cv.pdf", "application/pdf", data) == "not_kind:image/png"
    assert got is not None and got["name"] == "cv.pdf" and got["type"] == "application/pdf"
