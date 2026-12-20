import json
import re
from datetime import date

import pytest

from actas import budget as bd
from actas.web import model
from actas.web.pages import budget as pb
from actas.web.pages import money as pm


def _line(code, name, planned, executed):
    return {"codigo": code, "nombre": name, "previsto_eur": planned, "ejecutado_eur": executed}


YEARS = {
    "2025": {"datos_hasta": "2025-12-31", "habitantes": 34000,
             "programas": [_line("33", "Cultura", 3_000_000, 3_500_000), _line("34", "Deporte", 2_000_000, 1_900_000)],
             "gastos": [_line("12", "Funcionarios", 3_400_000, 3_300_000), _line("62", "Obras", 1_600_000, 2_100_000)],
             "ingresos": [_line("11", "Impuestos sobre el capital", 4_000_000, 4_200_000)]},
    "2026": {"datos_hasta": "2026-09-30", "habitantes": 34037,
             "programas": [_line("33", "Cultura", 3_100_000, 0), _line("34", "Deporte", 3_200_000, 0)],
             "gastos": [_line("12", "Funcionarios", 6_300_000, 4_000_000)],
             "ingresos": [_line("11", "Impuestos sobre el capital", 6_300_000, 5_000_000)]},
}


@pytest.fixture
def with_budget(mini_analysis):
    a, db = mini_analysis
    bd.save(a.parent / bd.FILENAME, "https://yecla.conmisimpuestos.com/", YEARS, date(2026, 11, 29))
    return a, db


def _page(a, db, year=2026):
    archive = model.build_archive(a.parent, db)
    return dict(pb.generate(archive.sites[year], archive.budgets)), archive


def test_year_in_progress(with_budget):
    pages, archive = _page(*with_budget)
    h = pages["2026/presupuesto/"]
    assert "<h1>El presupuesto de 2026</h1>" in h
    assert "preveía gastar <b>6,30 M€</b> (185 € por habitante)" in h
    assert "Hasta el 30 de septiembre de 2026 se habían gastado <b>4,00 M€</b>." in h
    assert "Lo gastado por políticas de 2026 todavía no está publicado." in h
    # Only what was budgeted, biggest first; no difference column for a year that has not ended
    programs = re.search(r"En qué se gasta.*?</table>", h, re.S).group(0)
    assert programs.index("Deporte") < programs.index("Cultura")
    assert "Gastado" not in programs and "Diferencia" not in h
    assert "Reconocido hasta el 30 de septiembre de 2026." in h
    assert 'href="../../2025/presupuesto/"' not in h  # 2025 has no minutes in this site
    assert "hasta 30/09</span>" in h
    assert "https://yecla.es/area-juridica-y-economica/presupuestos-municipales/" in h


def test_closed_year_compares_budget_and_spending(with_budget, two_years):
    a, db = with_budget
    data = json.loads((a.parent / bd.FILENAME).read_text(encoding="utf-8"))
    data["años"]["2022"] = YEARS["2025"] | {"datos_hasta": "2022-12-31"}
    (a.parent / bd.FILENAME).write_text(json.dumps(data), encoding="utf-8")
    pages, _ = _page(a, db, 2022)
    h = pages["2022/presupuesto/"]
    assert "Al cerrar el año se habían gastado <b>5,40 M€</b>." in h
    programs = re.search(r"En qué se gasta.*?</table>", h, re.S).group(0)
    assert programs.index("Cultura") < programs.index("Deporte")
    assert '<td class="num diff">+500.000 €</td>' in programs and '<td class="num diff">-100.000 €</td>' in programs
    assert "Inversiones" in h and "obras, edificios, vehículos y equipos" in h


def test_note_on_a_year(with_budget):
    a, db = with_budget
    (a.parent / bd.NOTES).write_text(json.dumps({"2026": "Son las cifras del presupuesto prorrogado."}),
                                     encoding="utf-8")
    h = _page(a, db)[0]["2026/presupuesto/"]
    assert '<div class="callout"><p>* Son las cifras del presupuesto prorrogado.</p></div>' in h
    # Said once on its own page: the footnote of the years table points to the box above
    assert "* 2026: está explicado en el aviso de arriba." in h and h.count("presupuesto prorrogado") == 1


def test_money_home_links_to_the_budget_only_if_there_is_one(mini_analysis, with_budget):
    a, db = with_budget
    site = model.build_archive(a.parent, db).sites[2026]
    h = dict(pm.generate(site))["2026/"]
    assert 'href="presupuesto/">Presupuesto: en qué se gasta y de dónde sale →</a>' in h
    assert h.index("Presupuesto: en qué se gasta") < h.index('<ol class="bars">')  # right below the headline, no scrolling
    (a.parent / bd.FILENAME).unlink()
    archive = model.build_archive(a.parent, db)
    assert "presupuesto" not in dict(pm.generate(archive.sites[2026]))["2026/"]
    assert pb.generate(archive.sites[2026], archive.budgets) == []



def test_info_page_names_the_budget_source(archive):
    from actas.web.pages import info
    assert "no salen de las actas: salen de" in info.body(archive)


def test_revised_year_links_the_official_document(with_budget):
    a, db = with_budget
    (a.parent / bd.REVISION).write_text(json.dumps({"2026": {
        "fuente": "https://yecla.es/borm-2026.pdf", "total_eur": 7_000_000,
        "gastos_capitulos": {"1": 7_000_000}, "ingresos_capitulos": {"1": 7_000_000}, "programas": {}}}),
        encoding="utf-8")
    h = _page(a, db)[0]["2026/presupuesto/"]
    assert "preveía gastar <b>7,00 M€</b>" in h
    assert 'sale del <a href="https://yecla.es/borm-2026.pdf">documento oficial</a>' in h


def test_info_page_lists_the_latest_budget_only_if_there_is_one(with_budget):
    from actas.web.pages import info
    a, db = with_budget
    assert '<li><a href="../2026/presupuesto/">Presupuesto</a>: cuánto se presupuesta' in info.body(
        model.build_archive(a.parent, db))
    (a.parent / bd.FILENAME).unlink()
    assert ">Presupuesto</a>" not in info.body(model.build_archive(a.parent, db))
