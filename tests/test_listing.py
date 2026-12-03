import sys
import types

import pytest

from actas import listing
from actas.readers import generico, yecla


def test_the_reader_is_found_by_its_name():
    assert listing.reader("yecla") is yecla and listing.reader("generico") is generico


def test_a_reader_of_ones_own_is_a_python_module(monkeypatch):
    module = types.ModuleType("mi_lector")
    module.parse_listing = lambda page_html, base_url, kind: []
    monkeypatch.setitem(sys.modules, "mi_paquete.mi_lector", module)
    assert listing.reader("mi_paquete.mi_lector") is module
    assert listing.session_from_filename(module, "acta.pdf") == (None, None)
    assert not listing.looks_like_call(module, "convocatoria.pdf")


def test_without_a_reader_it_says_what_to_write():
    with pytest.raises(SystemExit, match="actas_por_año.lector"):
        listing.reader("")


def test_a_module_without_parse_listing_is_not_a_reader(monkeypatch):
    monkeypatch.setitem(sys.modules, "mi_paquete.vacio", types.ModuleType("vacio"))
    with pytest.raises(SystemExit, match="no tiene parse_listing"):
        listing.reader("mi_paquete.vacio")


def test_the_optional_functions_of_a_reader_are_used():
    assert listing.session_from_filename(yecla, "ACTA PLENO Nº 18(29-12-2022).pdf") == ("2022-12-29", 18)
    assert listing.looks_like_call(yecla, "CONVOPLENO.EXTRA.Nº10.pdf")
