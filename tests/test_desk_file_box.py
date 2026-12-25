"""``roost/desk/file_box.py`` (upload_picture, 2026-12-05): the picture goes into the one file input named by its
backend node id, in the isolated world ``roost-box``, as a ``DataTransfer`` with the page's own change events; a box
that is not a file input, refuses pictures, is gone or threw gets nothing."""

from __future__ import annotations

import base64

from roost.desk.box_text import BOX_WORLD
from roost.desk.file_box import NOT_FILE_BOX, NOT_IMAGES, PUT, REFUSED, put_file
from test_desk_box_text import _Cdp


async def test_the_picture_goes_into_that_input_in_its_own_world():
    cdp = _Cdp(PUT)
    assert await put_file(cdp, "S1", 42, "picture-1.jpg", "image/jpeg", b"\xff\xd8jpeg") == PUT
    assert cdp.params("Page.createIsolatedWorld")["worldName"] == BOX_WORLD
    assert cdp.params("DOM.resolveNode")["backendNodeId"] == 42
    call = cdp.params("Runtime.callFunctionOn")
    body = call["functionDeclaration"]
    assert "DataTransfer" in body and '"change"' in body and 'type).toLowerCase() !== "file"' in body
    assert [a["value"] for a in call["arguments"]] == [
        "picture-1.jpg", "image/jpeg", base64.b64encode(b"\xff\xd8jpeg").decode("ascii")]


async def test_any_other_answer_puts_nothing():
    assert await put_file(_Cdp(NOT_FILE_BOX), "S1", 1, "p.jpg", "image/jpeg", b"x") == NOT_FILE_BOX
    assert await put_file(_Cdp(NOT_IMAGES), "S1", 1, "p.jpg", "image/jpeg", b"x") == NOT_IMAGES
    assert await put_file(_Cdp("something odd"), "S1", 1, "p.jpg", "image/jpeg", b"x") == REFUSED
    assert await put_file(_Cdp(gone=True), "S1", 1, "p.jpg", "image/jpeg", b"x") == REFUSED
    assert await put_file(_Cdp(threw=True), "S1", 1, "p.jpg", "image/jpeg", b"x") == REFUSED
