import re
from datetime import date
from types import SimpleNamespace
from pathlib import Path

import pytest

from actas import contract_public
from actas.contract_stats import resolve_keys
from actas.contracts import rows as contract_rows
from actas.web import routes
from actas.web.contract_links import link
from actas.web.pages import data
from actas.web.pages import public_contracts as pages
from actas.web.texts import UNOFFICIAL

PERSON_NIF = "12345678Z"
PERSON_NAME = "Perico Delgado Pérez"


def _contract(id_, body, title, day, nif, name, amount, kind="Servicios", cpv="50110000", expediente=None):
    return {"id": id_, "actualizado": f"{day}T10:00:00+01:00", "expediente": expediente or f"EXP-{id_}",
            "organo": body, "titulo": title, "tipo": kind, "cpv": cpv, "presupuesto_sin_iva": amount,
            "url": f"https://contrataciondelestado.es/ficha/{id_}",
            "adjudicaciones": [{"fecha": day, "nif": nif, "adjudicatario": name, "importe_sin_iva": amount,
                                "importe_con_iva": round(amount * 1.21, 2), "pyme": True, "ofertas": 1}]}


CONTRACTS = [
    _contract("1", "alcaldia", "Reparación de vehículos municipales enero", "2024-01-15", "B30111111",
              "Talleres Ejemplo, S.L.", 3000, expediente="339928Y"),
    _contract("2", "alcaldia", "Reparación de vehículos municipales marzo", "2024-03-10", "B30111111",
              "Talleres Ejemplo, S.L.", 4000),
    _contract("3", "alcaldia", "Reparación de vehículos municipales junio", "2024-06-20", "B30111111",
              "Talleres Ejemplo, S.L.", 9000),
    _contract("4", "alcaldia", f"Clases de pintura de {PERSON_NAME}", "2025-02-01", PERSON_NIF, PERSON_NAME, 1000,
              cpv="80000000"),
    _contract("5", "junta-de-gobierno", "Pavimentación del camino de prueba", "2025-05-05", "A30222222",
              "Construcciones Ejemplo, S.A.", 39000, kind="Obras", cpv="45233000"),
    _contract("6", "junta-de-gobierno", "Bacheo del camino de prueba", "2025-07-07", "A30222222",
              "Construcciones Ejemplo, S.A.", 5000, kind="Obras", cpv="45233000"),
    _contract("7", "alcaldia", "Taller de otra persona", "2025-08-01", "87654321X", "Otra Persona Física", 500),
]


def _site(year, years):
    return SimpleNamespace(year=year, years=years, period=(date(2024, 1, 1), date(2025, 12, 31)))


def _archive(years=(2025, 2024, 2023), entities=(), decisions=()):
    sites = {y: _site(y, list(years)) for y in years}
    return SimpleNamespace(
        sites=sites, latest=sites[max(years)], years=list(years),
        entities={s: SimpleNamespace(slug=s, name=n) for s, n in entities},
        decisions={s: SimpleNamespace(slug=s, case_file=c, session_doc="jgl") for s, c in decisions},
        sessions={"jgl": SimpleNamespace(body="JGL", date=date(2024, 1, 28))})


def _public(contracts):
    return contract_public.public_rows(resolve_keys(contract_rows(contracts)))


def _build(contracts=CONTRACTS, **kw):
    archive = _archive(**kw)
    rows = _public(contracts)
    links = link(rows, archive)
    return archive, rows, dict(pages.generate(archive, rows, links))


@pytest.fixture
def generated():
    return _build(entities=[("talleres-ejemplo", "Talleres Ejemplo, S.L.")], decisions=[("d1", "339928Y")])[2]


def test_routes():
    assert routes.contracts(2025) == "2025/contratos-menores/"
    assert routes.contracts_index() == "contratos-menores/"
    assert routes.contracts_winners() == "contratos-menores/adjudicatarios/"
    assert routes.contracts_repeated() == "contratos-menores/repetidos/"
    assert routes.contracts_csv(2025) == "datos/contratos-menores-2025.csv"
    assert routes.section("contracts", 2024) == "2024/contratos-menores/"


def test_generated_paths(generated):
    assert set(generated) == {"contratos-menores/", "contratos-menores/adjudicatarios/",
                              "contratos-menores/repetidos/", "2025/contratos-menores/",
                              "2024/contratos-menores/", "2023/contratos-menores/"}


def test_index_per_year(generated):
    h = generated["contratos-menores/"]
    assert 'href="../2024/contratos-menores/"' in h and 'href="../2025/contratos-menores/"' in h
    assert "adjudicatarios/" in h and "repetidos/" in h
    assert "16.000,00 €" not in h and "19.360,00 €" in h


def test_listing_hides_particulars(generated):
    _, rows, _ = _build()
    texts = list(generated.values()) + [data.contracts_csv(rows, y) for y in (2024, 2025)]
    for text in texts:
        for secret in (PERSON_NIF, PERSON_NAME, "Perico", "Delgado", "87654321X", "Otra Persona"):
            assert secret not in text
    assert "un particular" in generated["2025/contratos-menores/"]


def test_opaque_token_never_rendered(generated):
    _, rows, _ = _build()
    for text in list(generated.values()) + [data.contracts_csv(rows, 2025)]:
        assert "particular-" not in text


def test_particulars_row_in_winners(generated):
    h = generated["contratos-menores/adjudicatarios/"]
    assert "Particulares (2 personas)" in h
    last = re.findall(r"<tr.*?</tr>", h, re.S)[-1]
    assert "Particulares (2 personas)" in last and "<a " not in last
    assert "1.815,00 €" in last
    assert "Mediana de días: entre un contrato y el siguiente de la misma empresa" in h


def test_repeated_only_companies(generated):
    h = generated["contratos-menores/repetidos/"]
    assert "Talleres Ejemplo" in h
    assert "un particular" not in h and "Particulares" not in h
    assert "sin IVA" in h


def test_links_to_entity_and_decision(generated):
    h = generated["2024/contratos-menores/"]
    assert 'href="../../entidad/talleres-ejemplo/"' in h
    assert '<a href="../../decision/d1/">Junta de Gobierno, 28/01/2024 →</a>' in h
    assert 'href="https://contrataciondelestado.es/ficha/1"' in h
    assert 'data-page-size="50"' in h and "list-filter" in h
    assert 'aria-current="page"' in generated["2024/contratos-menores/"]


def test_new_entity_link_uses_linked_slug():
    archive, rows, out = _build()
    links = link(rows, archive)
    slug = links.entity["B30111111"]
    assert slug in links.new_entities
    assert f'href="../../entidad/{slug}/"' in out["2024/contratos-menores/"]
    assert f'href="../../entidad/{links.entity["A30222222"]}/"' in out["contratos-menores/adjudicatarios/"]


def test_amounts_with_vat(generated):
    h = generated["2024/contratos-menores/"]
    assert "3.630,00 €" in h and "3.000,00 €" not in h
    assert "19.360,00 €" in h
    assert "Contratos menores" in generated["2025/contratos-menores/"]
    assert "Alcaldía" in h and "Junta de Gobierno" in h


def test_year_without_contracts(generated):
    h = generated["2023/contratos-menores/"]
    assert "No hay contratos menores en los datos de este año" in h
    assert "<table" not in h


def test_source_line_and_year_nav(generated):
    for path, h in generated.items():
        assert "Datos abiertos de la Plataforma de Contratación del Sector Público" in h, path
        assert UNOFFICIAL in h, path
    assert 'aria-current="page"' in generated["2024/contratos-menores/"]
    assert "2025/contratos-menores/" in generated["2024/contratos-menores/"].replace("../", "")


def test_values_are_escaped():
    evil = [_contract("9", "alcaldia", "Obra <b>&", "2024-02-02", "B30111111", "Flores <i>SL", 100)]
    archive, rows, out = _build(contracts=evil)
    for path, h in out.items():
        assert "<b>&" not in h and "<i>SL" not in h, path
    assert "Obra &lt;b&gt;&amp;" in out["2024/contratos-menores/"]
    assert "&lt;i&gt;" in out["contratos-menores/adjudicatarios/"]


def test_csv_neutralizes_and_hides():
    evil = [_contract("9", "alcaldia", "=HYPERLINK(1)", "2024-02-02", "B30111111", "+Flores SL", 100),
            _contract("8", "alcaldia", f"Clases {PERSON_NAME}", "2024-02-03", PERSON_NIF, PERSON_NAME, 50)]
    rows = _public(evil)
    text = data.contracts_csv(rows, 2024)
    lines = text.lstrip("﻿").split("\r\n")
    assert lines[0] == ("Fecha;Órgano;Contrato;Tipo;Adjudicatario;NIF;Importe con IVA (€);Importe sin IVA (€);"
                        "Expediente;Enlace")
    assert "'=HYPERLINK(1)" in text and "'+Flores SL" in text
    assert PERSON_NIF not in text and "Perico" not in text and "particular-" not in text
    particular = next(l for l in lines if "un particular" in l)
    assert particular.split(";")[5] == ""
    assert "121,00" in text and "100,00" in text
    assert data.contracts_csv(rows, 2030).count("\r\n") == 1


def test_build_includes_public_pages_and_csv(mini_analysis, tmp_path):
    from actas.web.build import build_site
    from test_build import _broken_links
    a, db = mini_analysis
    out = tmp_path / "web"
    build_site(a.parent, db, out, public_contracts=[
        _contract("1", "alcaldia", f"Clases de {PERSON_NAME}", "2026-02-01", PERSON_NIF, PERSON_NAME, 1000),
        _contract("2", "alcaldia", "Reparación", "2026-02-02", "B30111111", "Talleres Ejemplo, S.L.", 100)])
    assert (out / "2026" / "contratos-menores" / "index.html").exists()
    assert (out / "datos" / "contratos-menores-2026.csv").exists()
    public = [out / "contratos-menores" / "index.html", out / "contratos-menores" / "adjudicatarios" / "index.html",
              out / "2026" / "contratos-menores" / "index.html", out / "datos" / "contratos-menores-2026.csv"]
    for f in public:
        text = f.read_text(encoding="utf-8")
        assert PERSON_NIF not in text and "Perico" not in text and "particular-" not in text, f
    assert _broken_links(out) == []


def test_empty_year_messages():
    archive = _archive(years=(2025, 2019))
    out = dict(pages.generate(archive, [], link([], archive)))
    assert "empiezan en 2020" in out["2019/contratos-menores/"]
    new = out["2025/contratos-menores/"]
    assert "empiezan en 2020" not in new and "No hay contratos menores en los datos de este año" in new
    assert "No hay contratos" not in out["contratos-menores/"]
    assert "No hay datos de contratos cargados" in out["contratos-menores/"]


def test_repeated_groups_with_vat_threshold_without():
    h = _build()[2]["contratos-menores/repetidos/"]
    groups, over = h.split("Suma anual")
    assert "16.000,00 €" not in groups and "19.360,00 €" in groups
    assert "16.000,00 €" in over and "19.360,00 €" not in over


def test_filter_text_does_not_look_like_a_plate():
    from actas.web import privacy
    rows = _build([_contract("1", "alcaldia", "Música Semana Santa 2024", "2025-01-02", "B30111111",
                             "CBM Servicios, S.L.", 100)])[2]
    html = "".join(t for p, t in rows.items() if "contratos-menores" in p)
    assert 'data-text="' in html and "2024 cbm" not in html.lower()
    assert privacy._findings(html, set()) == []


def test_year_listing_searches_company_nif_but_not_person_nif(generated):
    texts = re.findall(r'data-text="([^"]*)"', generated["2024/contratos-menores/"]
                       + generated["2025/contratos-menores/"])
    assert any("b30111111" in t for t in texts)
    assert not any(PERSON_NIF.lower() in t or "87654321x" in t for t in texts)


def _heads(html, table_id=None):
    if table_id:
        html = html[html.index(f'id="{table_id}"'):]
    return re.findall(r"<th([^>]*)>([^<]*)</th>", html[:html.index("</thead>")])


def test_year_listing_sorts_by_date_and_amount(generated):
    html = generated["2024/contratos-menores/"]
    heads = {label: attrs for attrs, label in _heads(html, "contratos")}
    assert 'data-sort aria-sort="descending"' in heads["Fecha"]
    assert "data-sort" in heads["Importe con IVA"] and "aria-sort" not in heads["Importe con IVA"]
    assert "data-sort" not in heads["Contrato"]
    assert '<td class="c-date" data-value="2024-06-20">20/06/2024</td>' in html
    assert '<td class="num c-amount" data-label="Importe con IVA" data-value="10890.0">' in html


def test_year_listing_rows_carry_the_phone_card_parts(generated):
    html = generated["2024/contratos-menores/"]
    assert '<table id="contratos" class="cards contracts" data-page-size="50">' in html
    row = re.search(r'<tr data-text="[^"]*339928y[^"]*".*?</tr>', html, re.S).group(0)
    for part in ('class="c-body" data-label="Órgano"', 'class="c-title"', 'class="c-type"',
                 'class="c-who" data-label="Adjudicatario"', 'class="c-acts" data-label="En las actas"'):
        assert part in row
    other = re.search(r'<tr data-text="[^"]*exp-2[^"]*".*?</tr>', html, re.S).group(0)
    assert 'class="c-acts c-none"' in other


def test_winners_sort_keeps_particulares_pinned(generated):
    html = generated["contratos-menores/adjudicatarios/"]
    heads = {label: attrs for attrs, label in _heads(html, "adjudicatarios")}
    assert 'aria-sort="descending"' in heads["Contratos"]
    assert all("data-sort" in heads[h] for h in ("Importe con IVA", "Primero", "Último", "Días entre contratos",
                                                 "Máximo en un mes"))
    assert "data-sort" not in heads["Años"]
    assert '<tr data-pinned><td class="c-full c-main">Particulares' in html


def test_repeated_tables_are_sortable(generated):
    html = generated["contratos-menores/repetidos/"]
    assert html.count('data-sort aria-sort="descending"') == 2


def test_sortable_cell_without_value_sorts_last():
    from actas.web.pages.contract_parts import sort_cell
    assert sort_cell(None, "—", num=True) == '<td class="num" data-value="">—</td>'


def test_sort_script_keeps_pinned_rows_and_resets_the_pager():
    from actas.web.template import static_file
    js = static_file("filters.js").decode()
    assert 'hasAttribute("data-pinned")' in js
    assert 'getAttribute("aria-sort") !== "descending"' in js
    assert "table._pager.go(0)" in js


def test_particular_cell_points_to_the_contract_link(generated):
    html = generated["2025/contratos-menores/"]
    assert re.search(r'un particular<span class="meta"><a href="https://[^"]+" target="_blank" rel="noopener">'
                     r'Su nombre está en la Plataforma →</a></span>', html)
    assert PERSON_NAME not in html


def test_particular_cell_without_contract_link_has_no_pointer():
    assert pages._entity_cell("x/", None, {"particular": True, "url": ""}) == "un particular"


def test_list_filter_marks_the_matches_like_the_search_page():
    from actas.web.template import static_file
    js = static_file("filters.js").decode()
    assert 'document.createElement("mark")' in js
    assert "unmark();" in js
    assert "w.length >= 3" in js


def test_every_contract_table_is_a_card_on_phones(generated):
    winners = generated["contratos-menores/adjudicatarios/"]
    assert '<table id="adjudicatarios" class="cards"' in winners
    assert 'data-label="Contratos"' in winners and 'class="num c-sep c-end c-big" data-label="Importe con IVA"' in winners
    repeated = generated["contratos-menores/repetidos/"]
    assert repeated.count('class="cards"') == 2
    assert 'data-label="Encargo"' in repeated and 'data-label="Máximo de un contrato"' in repeated
    index = generated["contratos-menores/"]
    assert 'class="cards"' in index
    assert '<th class="c-full"><a href="../2025/contratos-menores/">2025</a></th>' in index
    assert 'data-group="Junta de Gobierno" data-label="Nº de contratos"' in index


def test_entity_block_uses_the_contract_cards():
    from actas.web.pages.entities import contracts_block
    html = contracts_block("entidad/x/", [r for r in _public(CONTRACTS) if r["nif"] == "B30111111"], None)
    assert html.count('class="cards"') == 1 and 'class="cards contracts"' in html
    assert 'class="c-body" data-label="Órgano"' in html and 'class="c-acts c-none"' in html


def test_sortable_number_headings_can_wrap_on_desktop():
    css = (Path(__file__).parents[2] / "src/actas/web/static/style.css").read_text()
    assert "th.num[data-sort] { white-space: normal; }" in css


def test_year_span_does_not_break_at_the_dash():
    from actas.web.pages.contract_parts import years_label
    assert years_label([2020, 2021, 2022]).startswith("2020–\u20602022")


def test_years_table_hides_a_body_without_contracts():
    from actas.web.pages.contract_parts import years_table
    rows = [{"anio": 2025, "organo": "alcaldia", "importe_con_iva": 100.0}]
    html = years_table(rows)
    assert 'data-group="Alcaldía" data-label="Nº de contratos"' in html and "Junta de Gobierno" not in html
    both = years_table(rows + [{"anio": 2024, "organo": "junta-de-gobierno", "importe_con_iva": 50.0}])
    assert both.count('data-group="Junta de Gobierno" data-label="Nº de contratos"') == 2


def test_years_table_groups_the_headings_by_body():
    from actas.web.pages.contract_parts import years_table
    html = years_table([{"anio": 2025, "organo": "alcaldia", "importe_con_iva": 100.0},
                        {"anio": 2025, "organo": "junta-de-gobierno", "importe_con_iva": 50.0}])
    assert '<th rowspan="2">Año</th>' in html
    assert '<th colspan="2" class="group">Alcaldía</th><th colspan="2" class="group">Junta de Gobierno</th>' in html
    assert html.count('<th class="num">Nº de contratos</th><th class="num">Importe con IVA</th>') == 2
    assert '<td class="num c-sep c-end" data-group="" data-label="Importe con IVA">' in html
