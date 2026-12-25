import pytest

from roost.privacy.addresses import find_addresses, is_web_address


@pytest.mark.parametrize("text", [
    "Calle Mayor 12, 3ºB",
    "C/ Gran Vía 5",
    "Avda. de la Paz 20",
    "Plaza Mayor 1, 28012 Madrid",
    "221B Baker Street",
    "10 Downing St",
    "5 High Street, London SW1A 1AA",
])
def test_address_found(text):
    found = find_addresses(f"vivo en {text} desde ayer")
    assert len(found) == 1
    assert found[0].kind == "address" and found[0].value == text


def test_address_es_and_en_groups():
    assert find_addresses("Calle Mayor 12, 3ºB")[0].value == "Calle Mayor 12, 3ºB"
    assert find_addresses("5 High Street, London SW1A 1AA")[0].value == "5 High Street, London SW1A 1AA"


@pytest.mark.parametrize("text", ["Calle 5 menu", "12 St Patrick's Day", "Paz", "meet at 10 am", "3 cups"])
def test_address_not_a_price_or_time(text):
    assert find_addresses(text) == ()


@pytest.mark.parametrize("text", ["3 Big Way", "I bought 3 Big Way tickets", "go 2 Main Dr now", "4 Red Sq",
                                  "3 big way"])
def test_a_short_suffix_without_a_place_after_it_is_not_an_address(text):
    assert find_addresses(text) == ()


def test_a_short_suffix_followed_by_a_place_or_postcode_is_an_address():
    assert find_addresses("at 12 Abbey Way, London")[0].value == "12 Abbey Way"
    assert find_addresses("at 7 Elm Dr, Leeds LS1 4AP")[0].value == "7 Elm Dr, Leeds LS1 4AP"
    assert find_addresses("12 Abbey Way SW1A 1AA")[0].value == "12 Abbey Way"


@pytest.mark.parametrize("value", ["https://web.whatsapp.com", "https://web.whatsapp.com/", "http://a.es/x?y=1",
                                   "www.upwork.com", "web.whatsapp.com", "WhatsApp.com/", "booking.com/hotel/es"])
def test_a_web_address_is_never_a_street_address_or_a_name(value):
    """The local model once took https://web.whatsapp.com for a street address (Gela's watcher, 2026-12-09)."""
    assert is_web_address(value)


@pytest.mark.parametrize("value", ["Calle Mayor 12, 3ºB", "5 High Street, London SW1A 1AA", "María García",
                                   "J. Smith", "St. Patrick", "Dr. No", "Ana", "Plaza Mayor 3. Madrid"])
def test_a_street_address_or_a_name_is_not_a_web_address(value):
    assert not is_web_address(value)
