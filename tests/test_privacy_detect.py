"""The privacy pass (owner, 2026-11-14): what counts as a contact detail or an account number."""

from __future__ import annotations

import pytest

from roost.privacy.detect import Found, find_private


def kinds(text: str) -> list[tuple[str, str]]:
    return [(found.kind, found.value) for found in find_private(text)]


@pytest.mark.parametrize("text, value", [
    ("write to ana.lopez@gmail.com today", "ana.lopez@gmail.com"),
    ("Contact: J_Doe+news@mail.example.co.uk.", "J_Doe+news@mail.example.co.uk"),
])
def test_emails(text, value):
    assert kinds(text) == [("email", value)]


@pytest.mark.parametrize("text, value", [
    ("call +34 612 345 678 now", "+34 612 345 678"),
    ("US: +1 (555) 123-4567.", "+1 (555) 123-4567"),
    ("mobile 612 345 678", "612 345 678"),
    ("office (555) 123-4567", "(555) 123-4567"),
    ("fax 555-123-4567", "555-123-4567"),
    ("whatsapp +34612345678", "+34612345678"),
])
def test_phone_numbers(text, value):
    assert kinds(text) == [("phone", value)]


@pytest.mark.parametrize("text", [
    "due 2026-11-14 at 14:30",
    "spent €1,234.56 on 12/11/2026",
    "order 123456789 shipped",
    "server 192.168.100.200 is up",
    "version 1.2.3 and 10 000 steps",
    "@handle and user@ alone",
    "ticket 1731600000",
])
def test_ordinary_numbers_and_words_stay(text):
    assert kinds(text) == []


def test_ibans_need_a_valid_check():
    assert kinds("pay ES91 2100 0418 4502 0005 1332 please") == [("iban", "ES91 2100 0418 4502 0005 1332")]
    assert kinds("GB82WEST12345698765432") == [("iban", "GB82WEST12345698765432")]
    assert kinds("ES00 2100 0418 4502 0005 1332") == []


def test_card_numbers_need_a_valid_luhn():
    assert kinds("card 4111 1111 1111 1111 exp") == [("card", "4111 1111 1111 1111")]
    assert kinds("card 4111-1111-1111-1112") == []


def test_spanish_dni_and_nie_need_their_letter():
    assert kinds("DNI 12345678Z") == [("id", "12345678Z")]
    assert kinds("NIE X1234567L.") == [("id", "X1234567L")]
    assert kinds("ref 12345678A") == []


def test_several_in_one_text_come_in_order_and_never_overlap():
    found = find_private("ana@x.es, +34 612 345 678 and ES91 2100 0418 4502 0005 1332")
    assert [f.kind for f in found] == ["email", "phone", "iban"]
    assert all(a.end <= b.start for a, b in zip(found, found[1:]))
    assert isinstance(found[0], Found)


# Review round 1 (2026-11-14): a value followed by more words or numbers, more phone formats, fewer false hits.
@pytest.mark.parametrize("text, found", [
    ("IBAN: ES91 2100 0418 4502 0005 1332 BIC: CAIXESBBXXX", ("iban", "ES91 2100 0418 4502 0005 1332")),
    ("ES91 2100 0418 4502 0005 1332 EUR", ("iban", "ES91 2100 0418 4502 0005 1332")),
    ("ES9121000418450200051332 THANKS", ("iban", "ES9121000418450200051332")),
    ("es91 2100 0418 4502 0005 1332", ("iban", "es91 2100 0418 4502 0005 1332")),
    ("ES91-2100-0418-4502-0005-1332", ("iban", "ES91-2100-0418-4502-0005-1332")),
    ("4111 1111 1111 1111 123", ("card", "4111 1111 1111 1111")),
    ("Card 4111 1111 1111 1111 12 27", ("card", "4111 1111 1111 1111")),
    ("+34 612 345 678 28013", ("phone", "+34 612 345 678")),
    ("Tel:612345678", ("phone", "612345678")),
    ("móvil 612345678.", ("phone", "612345678")),
    ("call 555.123.4567", ("phone", "555.123.4567")),
    ("t. 612.345.678", ("phone", "612.345.678")),
    ("uk 07700 900123", ("phone", "07700 900123")),
    ("uk 07700 900 123", ("phone", "07700 900 123")),
])
def test_values_with_more_after_them_and_more_phone_formats(text, found):
    assert kinds(text)[:1] == [found]


@pytest.mark.parametrize("text", [
    "logo@2x.png and icon@3x.webp",
    "https://shop.example/item/4111111111111111/",
    "Order #123-456-789",
    "price 123 456 789 €",
    "order 612345678 shipped",
    "Ref 1234 5678 9012",
    "100-200-300-400",
])
def test_file_names_ids_in_addresses_order_numbers_and_amounts_stay(text):
    assert kinds(text) == []
