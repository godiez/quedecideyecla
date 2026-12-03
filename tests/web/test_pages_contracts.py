import json
import re

import pytest

from actas import cli
from actas.contracts import rows
from actas.web import privacy
from actas.web.build import MARKER, build_site
from actas.web.pages import contracts as pages
from actas.web.publish import publish
from actas.web.texts import UNOFFICIAL

from test_build import _broken_links

PERSON_NIF = "12345678Z"


def _contract(id_, body, title, day, nif, name, amount, kind="Servicios", cpv="50110000"):
    return {"id": id_, "actualizado": f"{day}T10:00:00+01:00", "expediente": f"EXP-{id_}", "organo": body,
            "titulo": title, "tipo": kind, "cpv": cpv, "presupuesto_sin_iva": amount,
            "url": f"https://contrataciondelestado.es/ficha/{id_}",
            "adjudicaciones": [{"fecha": day, "nif": nif, "adjudicatario": name, "importe_sin_iva": amount,
                                "importe_con_iva": amount * 1.21, "pyme": True, "ofertas": 1}]}


CONTRACTS = [
    _contract("1", "alcaldia", "Reparación de vehículos municipales enero", "2024-01-15", "B30111111",
              "Talleres Ejemplo, S.L.", 3000),
    _contract("2", "alcaldia", "Reparación de vehículos municipales marzo", "2024-03-10", "B30111111",
              "Talleres Ejemplo, S.L.", 4000),
    _contract("3", "alcaldia", "Reparación de vehículos municipales junio", "2024-06-20", "B30111111",
              "Talleres Ejemplo, S.L.", 9000),
    _contract("4", "alcaldia", "Clases de pintura para mayores", "2025-02-01", PERSON_NIF,
              "Persona Física Ejemplo", 1200, cpv="80000000"),
    _contract("5", "junta-de-gobierno", "Pavimentación del camino de prueba", "2025-05-05", "A30222222",
              "Construcciones Ejemplo, S.A.", 39000, kind="Obras", cpv="45233000"),
    _contract("6", "junta-de-gobierno", "Bacheo del camino de prueba", "2025-07-07", "A30222222",
              "Construcciones Ejemplo, S.A.", 5000, kind="Obras", cpv="45233000"),
]


@pytest.fixture
def generated():
    return dict(pages.generate(rows(CONTRACTS)))


def test_routes_for_each_body_and_year(generated):
    paths = set(generated)
    expected = {"interno/contratos-menores/", "interno/contratos-menores/todos/", "interno/contratos-menores/alcaldia/",
                "interno/contratos-menores/junta-de-gobierno/", "interno/contratos-menores/todos/2024/",
                "interno/contratos-menores/todos/2025/", "interno/contratos-menores/alcaldia/2024/",
                "interno/contratos-menores/alcaldia/2025/", "interno/contratos-menores/junta-de-gobierno/2025/",
                "interno/contratos-menores/adjudicatario/b30111111/", "interno/contratos-menores/adjudicatario/a30222222/",
                f"interno/contratos-menores/adjudicatario/{PERSON_NIF.lower()}/"}
    for body in ("todos", "alcaldia", "junta-de-gobierno"):
        expected |= {f"interno/contratos-menores/{body}/adjudicatarios/", f"interno/contratos-menores/{body}/repetidos/"}
    assert expected <= paths
    assert "interno/contratos-menores/junta-de-gobierno/2024/" not in paths
    assert len(pages.generate(rows(CONTRACTS))) == len(paths)


def test_listing_filters_by_body(generated):
    alcaldia = generated["interno/contratos-menores/alcaldia/2025/"]
    assert "Clases de pintura" in alcaldia and "Pavimentación" not in alcaldia
    todos = generated["interno/contratos-menores/todos/2025/"]
    assert "Clases de pintura" in todos and "Pavimentación" in todos and "<th>Órgano</th>" in todos
    assert "<th>Órgano</th>" not in alcaldia
    assert 'data-singular="contrato"' in alcaldia and 'data-page-size="50"' in alcaldia
    assert 'href="https://contrataciondelestado.es/ficha/4" target="_blank" rel="noopener"' in alcaldia
    assert re.search(r"<td>01/02/2025</td>", alcaldia)


def test_body_switcher_keeps_the_kind_of_page(generated):
    jgl = generated["interno/contratos-menores/junta-de-gobierno/2025/"]
    assert 'href="../../alcaldia/2025/"' in jgl and 'href="../../todos/2025/"' in jgl
    old = generated["interno/contratos-menores/alcaldia/2024/"]
    assert 'href="../../junta-de-gobierno/"' in old  # no 2024 for the Junta de Gobierno: its index
    rep = generated["interno/contratos-menores/alcaldia/repetidos/"]
    assert 'href="../../junta-de-gobierno/repetidos/"' in rep and 'aria-current="page">Alcaldía' in rep


def test_repeated_and_over_threshold(generated):
    rep = generated["interno/contratos-menores/alcaldia/repetidos/"]
    assert "Talleres Ejemplo" in rep and "título parecido" in rep
    assert '"meta">mismo código CPV' not in rep  # the same three contracts as the title group
    assert "también «Privado» y «Otros»" in rep
    jgl = generated["interno/contratos-menores/junta-de-gobierno/repetidos/"]
    assert "44.000,00 €" in jgl and "40.000,00 €" in jgl
    winners = generated["interno/contratos-menores/alcaldia/adjudicatarios/"]
    assert '2024<span class="meta">1 año</span>' in winners
    assert '<td>1<span class="meta">enero de 2024</span></td>' in winners
    assert '3<span class="meta">enero de 2024' not in winners


def test_repeated_by_cpv_shows_an_example_title():
    same_cpv = [_contract(str(n), "alcaldia", title, f"2024-0{n}-01", "B30111111", "Talleres Ejemplo, S.L.", 100)
                for n, title in enumerate(("Cambio de aceite", "Neumáticos", "Frenos"), 1)]
    rep = dict(pages.generate(rows(same_cpv)))["interno/contratos-menores/alcaldia/repetidos/"]
    cpv_cell = re.search(r"<td>([^<]*)<span class=\"meta\">mismo código CPV 50110000", rep)
    assert cpv_cell and cpv_cell.group(1).strip()  # an example title, the code alone says nothing


def test_winner_page(generated):
    page = generated["interno/contratos-menores/adjudicatario/b30111111/"]
    assert "<h1>Talleres Ejemplo, S.L.</h1>" in page and "B30111111" in page
    assert "16.000,00 €" in page and '<td class="num">55</td>' in page  # days between 15/01 and 10/03
    contracts = page.split("Todos sus contratos")[1]
    assert contracts.index("10/03/2024") < contracts.index("15/01/2024")  # newest first


def test_winner_slugs_do_not_collide():
    twins = [_contract("7", "alcaldia", "Uno", "2024-01-01", "B30.111.111", "Uno, S.L.", 10),
             _contract("8", "alcaldia", "Dos", "2024-01-02", "B30/111/111", "Dos, S.L.", 10)]
    paths = [p for p, _ in pages.generate(rows(twins)) if "/adjudicatario/" in p]
    assert sorted(paths) == ["interno/contratos-menores/adjudicatario/b30-111-111-2/",
                             "interno/contratos-menores/adjudicatario/b30-111-111/"]


def test_pages_have_noindex_and_no_absolute_links(generated):
    for path, html in generated.items():
        assert '<meta name="robots" content="noindex, nofollow">' in html, path
        assert 'href="/' not in html and 'src="/' not in html, path
        assert UNOFFICIAL in html and "no se publica" in html, path
        assert "og:" not in html, path


def test_privacy_check_skips_folders(tmp_path):
    (tmp_path / "interno" / "contratos-menores").mkdir(parents=True)
    (tmp_path / "interno" / "contratos-menores" / "index.html").write_text(PERSON_NIF)
    (tmp_path / "index.html").write_text(PERSON_NIF)
    assert privacy.check(tmp_path, set(), skip=("interno",)) == [f"index.html: {PERSON_NIF}"]


def test_build_with_contracts_skips_privacy_there(mini_analysis, tmp_path):
    a, db = mini_analysis
    out = tmp_path / "web"
    build_site(a.parent, db, out, contracts=CONTRACTS)
    page = (out / "interno" / "contratos-menores" / "alcaldia" / "2025" / "index.html").read_text(encoding="utf-8")
    assert PERSON_NIF in page
    assert _broken_links(out) == []


def test_build_without_contracts_has_no_section(mini_analysis, tmp_path):
    a, db = mini_analysis
    out = tmp_path / "web"
    build_site(a.parent, db, out)
    assert not (out / "interno" / "contratos-menores" / "todos").exists()
    assert not (out / "interno" / "contratos-menores" / "adjudicatario").exists()


def test_publish_refuses_contracts(tmp_path):
    out = tmp_path / "web"
    (out / "interno" / "contratos-menores" / "todos").mkdir(parents=True)
    (out / MARKER).write_text("x")
    with pytest.raises(ValueError, match="sin --contratos-menores"):
        publish(out, tmp_path)


def test_cli_web_flag_loads_json(mini_analysis, tmp_path, monkeypatch):
    a, db = mini_analysis
    monkeypatch.setattr(cli, "ROOT", a.parent.parent)
    monkeypatch.setattr(cli, "CONTRACTS_DIR", tmp_path / "contratos_menores")
    out = tmp_path / "web"
    with pytest.raises(SystemExit, match="uv run actas contratos"):
        cli.main(["--db", str(db), "web", "--out", str(out), "--contratos-menores"])
    (tmp_path / "contratos_menores").mkdir()
    (tmp_path / "contratos_menores" / "contratos.json").write_text(json.dumps(CONTRACTS), encoding="utf-8")
    cli.main(["--db", str(db), "web", "--out", str(out), "--contratos-menores"])
    assert (out / "interno" / "contratos-menores" / "index.html").exists()
    cli.main(["--db", str(db), "web", "--out", str(out)])
    assert not (out / "interno" / "contratos-menores" / "todos").exists()
    assert not (out / "interno" / "contratos-menores" / "adjudicatario").exists()


def test_cli_contratos_reads_zips_and_prints_counts(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cli, "CONTRACTS_DIR", tmp_path)
    (tmp_path / "zip").mkdir()
    for name in ("b.zip", "a.zip"):
        (tmp_path / "zip" / name).write_bytes(b"")
    seen = []
    monkeypatch.setattr("actas.contracts.read_zips", lambda paths: seen.append(paths) or CONTRACTS)
    cli.main(["contratos"])
    assert [p.name for p in seen[0]] == ["a.zip", "b.zip"]
    assert len(json.loads((tmp_path / "contratos.json").read_text(encoding="utf-8"))) == 6
    printed = capsys.readouterr().out
    assert "2024" in printed and "Alcaldía" in printed and "16.000" in printed


def test_cli_contratos_descargar(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cli, "CONTRACTS_DIR", tmp_path)
    calls = []

    def fake(dest, first_year, today):
        calls.append((dest, first_year))
        return [dest / "x.zip"]

    monkeypatch.setattr("actas.contracts.download", fake)
    cli.main(["contratos", "descargar", "--desde", "2022"])
    assert calls == [(tmp_path / "zip", 2022)]
    assert "x.zip" in capsys.readouterr().out


def test_filter_counter_nouns_are_configurable():
    from actas.web.template import static_file
    js = static_file("filters.js").decode()
    assert 'getAttribute("data-singular") || "entidad"' in js
    assert 'getAttribute("data-plural") || "entidades"' in js


def test_masked_nif_joins_the_full_nif_across_bodies():
    person = [_contract("9", "alcaldia", "Taller de teatro", "2021-03-01", "12370418Y", "GIL PEREZ JOSE", 900),
              _contract("10", "junta-de-gobierno", "Taller de teatro", "2025-03-01", "***7041**", "JOSE GIL PEREZ",
                        900)]
    generated = dict(pages.generate(rows(person)))
    fichas = [p for p in generated if "/adjudicatario/" in p]
    assert fichas == ["interno/contratos-menores/adjudicatario/12370418y/"]
    assert "2 contratos menores" in generated[fichas[0]]
    jgl = generated["interno/contratos-menores/junta-de-gobierno/2025/"]
    assert 'href="../../adjudicatario/12370418y/"' in jgl



def test_build_keeps_only_contracts_since_the_given_year(mini_analysis, tmp_path):
    a, db = mini_analysis
    out = tmp_path / "web"
    build_site(a.parent, db, out, contracts=CONTRACTS, contracts_since=2025)
    assert (out / "interno" / "contratos-menores" / "todos" / "2025" / "index.html").exists()
    assert not (out / "interno" / "contratos-menores" / "todos" / "2024").exists()
    assert not (out / "interno" / "contratos-menores" / "adjudicatario" / "b30111111").exists()


def test_build_resolves_masks_with_older_contracts(mini_analysis, tmp_path):
    a, db = mini_analysis
    out = tmp_path / "web"
    person = [_contract("9", "alcaldia", "Taller", "2018-03-01", "12370418Y", "GIL PEREZ JOSE", 900),
              _contract("10", "alcaldia", "Taller", "2025-03-01", "***7041**", "JOSE GIL PEREZ", 900)]
    build_site(a.parent, db, out, contracts=person, contracts_since=2020)
    assert [p.name for p in (out / "interno" / "contratos-menores" / "adjudicatario").iterdir()] == ["12370418y"]


def test_cli_web_since_option(mini_analysis, tmp_path, monkeypatch):
    a, db = mini_analysis
    monkeypatch.setattr(cli, "ROOT", a.parent.parent)
    monkeypatch.setattr(cli, "CONTRACTS_DIR", tmp_path / "contratos_menores")
    (tmp_path / "contratos_menores").mkdir()
    (tmp_path / "contratos_menores" / "contratos.json").write_text(json.dumps(CONTRACTS), encoding="utf-8")
    out = tmp_path / "web"
    cli.main(["--db", str(db), "web", "--out", str(out), "--contratos-menores", "--contratos-desde", "2025"])
    assert not (out / "interno" / "contratos-menores" / "todos" / "2024").exists()
    cli.main(["--db", str(db), "web", "--out", str(out), "--contratos-menores"])
    assert (out / "interno" / "contratos-menores" / "todos" / "2024" / "index.html").exists()


def test_cli_contratos_counts_what_is_left_out(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(cli, "CONTRACTS_DIR", tmp_path)
    (tmp_path / "zip").mkdir()
    old = [_contract("20", "alcaldia", "Viejo", "2019-05-01", "B1", "Uno, S.L.", 10),
           _contract("21", "alcaldia", "Viejo", "2018-05-01", "B1", "Uno, S.L.", 10)]
    undated = _contract("22", "alcaldia", "Sin fecha", "2024-05-01", "B1", "Uno, S.L.", 10)
    undated["adjudicaciones"][0]["fecha"] = None
    monkeypatch.setattr("actas.contracts.read_zips", lambda paths: CONTRACTS + old + [undated])
    cli.main(["contratos"])
    printed = capsys.readouterr().out
    assert "2 adjudicaciones anteriores a 2020 no salen en la web" in printed
    assert "1 adjudicación sin fecha no sale en la web" in printed
    assert len(json.loads((tmp_path / "contratos.json").read_text(encoding="utf-8"))) == 9


def test_repeated_tables_show_the_nif(generated):
    rep = generated["interno/contratos-menores/alcaldia/repetidos/"]
    assert rep.count('<span class="meta">B30111111</span>') == 2  # one encargo group, one annual sum
