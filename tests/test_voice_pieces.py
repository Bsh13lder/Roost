"""Pieces (faster calls F1): a voice still being made is cut where it is quiet, never inside a word."""

from __future__ import annotations

from array import array

from roost.voice.constants import VOICE_PIECE_MAX_S, VOICE_PIECE_MIN_S
from roost.voice.pieces import cut_piece, piece_min_s

RATE = 24000


def _loud(seconds: float) -> bytes:
    return array("h", [8000, -8000] * int(seconds * RATE / 2)).tobytes()


def _quiet(seconds: float) -> bytes:
    return b"\x00\x00" * int(seconds * RATE)


def _seconds(pcm: bytes) -> float:
    return len(pcm) / 2 / RATE


def test_nothing_is_cut_before_the_least_length():
    sound = _loud(0.2) + _quiet(0.1)
    assert cut_piece(sound, RATE, 0) == (None, sound)


def test_a_piece_ends_in_the_quiet_after_the_least_length():
    sound = _loud(0.7) + _quiet(0.2) + _loud(0.3)
    piece, rest = cut_piece(sound, RATE, 0)
    assert piece is not None and 0.7 < _seconds(piece) < 0.9
    assert piece + rest == sound


def test_a_loud_run_waits_for_a_quiet_point():
    sound = _loud(VOICE_PIECE_MIN_S[0] + 0.5)
    assert cut_piece(sound, RATE, 0) == (None, sound)


def test_a_run_with_no_quiet_point_is_never_cut_inside_a_word():
    sound = _loud(VOICE_PIECE_MAX_S + 1)
    assert cut_piece(sound, RATE, 0) == (None, sound)


def test_the_quietest_dip_is_taken_once_the_run_is_long():
    dip = array("h", [900, -900] * int(0.1 * RATE / 2)).tobytes()
    sound = _loud(1.5) + dip + _loud(VOICE_PIECE_MAX_S)
    piece, rest = cut_piece(sound, RATE, 0)
    assert piece is not None and 1.5 < _seconds(piece) < 1.6
    assert piece + rest == sound


def test_later_pieces_are_longer_so_there_are_few_joins():
    assert piece_min_s(0) == VOICE_PIECE_MIN_S[0]
    assert piece_min_s(1) > piece_min_s(0)
    assert piece_min_s(99) == VOICE_PIECE_MIN_S[-1]


def test_a_cut_never_splits_a_sample():
    piece, rest = cut_piece(_loud(0.7) + _quiet(0.2) + _loud(0.3), RATE, 0)
    assert piece is not None and len(piece) % 2 == 0 and len(rest) % 2 == 0
