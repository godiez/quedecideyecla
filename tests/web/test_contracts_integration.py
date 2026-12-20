import json
import re

import pytest

from actas import cli, contract_public
from actas.web import privacy
from actas.web.build import build_site
from actas.web.publish import publish
from actas.web.texts import NOTICE, SOURCE

from test_build import _broken_links
from test_pages_public_contracts import PERSON_NAME, PERSON_NIF, _contract

CASE_FILE = "4567890K"
CONTRACTS = [
    _contract("1", "alcaldia", "Recogida de basura enero", "2026-02-10", "B30000001",
              "Actúa, Servicios y Medio Ambiente, S.L.", 1000, expediente="1186986R"),
    _contract("2", "junta-de-gobierno", "Recogida de basura marzo", "2026-03-20", "B30000001",
              "Actúa, Servicios y Medio Ambiente, S.L.", 500),
    _contract("3", "alcaldia", "Pintura de la fachada", "2026-04-01", "B30999999", "Pinturas Nuevas, S.L.", 800,
              expediente=CASE_FILE),
    _contract("4", "alcaldia", f"Clases de {PERSON_NAME}", "2026-05-01", PERSON_NIF, PERSON_NAME, 300),
]


@pytest.fixture
def site(mini_analysis, tmp_path):
    a, db = mini_analysis
    out = tmp_path / "web"
    build_site(a.parent, db, out, public_contracts=CONTRACTS)
    return out


def _read(out, path):
    return (out / path / "index.html").read_text(encoding="utf-8")


def _new_slug(out):
    return next(d.name for d in (out / "entidad").iterdir() if "pinturas" in d.name)


def test_entity_page_has_contracts_block(site):
    h = _read(site, "entidad/" + next(d.name for d in (site / "entidad").iterdir() if d.name.startswith("actua")))
    assert "<h2>Contratos menores</h2>" in h
    assert "1.210,00 €" in h and "605,00 €" in h
    assert 'data-page-size="25"' in h
    assert h.index("Recogida de basura marzo") < h.index("Recogida de basura enero")
    assert re.search(r'href="\.\./\.\./decision/[^"]+">Junta de Gobierno, 07/01/2026 →</a>', h)
    assert "Mediana de días entre un contrato y el siguiente: 38" in h
    assert "NIF B30000001" in h
    assert "Datos abiertos de la Plataforma de Contratación" in h


def test_new_entity_page(site):
    slug = _new_slug(site)
    h = _read(site, f"entidad/{slug}")
    assert "Pinturas Nuevas, S.L." in h and "NIF B30999999" in h and "Empresa" in h
    assert "<h2>Contratos menores</h2>" in h and "968,00 €" in h
    assert "solo en la Plataforma de Contratación" in h
    assert f'href="../../entidad/{slug}/"' in _read(site, "2026/contratos-menores")
    directory = _read(site, "entidad")
    assert f'href="../entidad/{slug}/"'.replace("../entidad/", "") in directory
    assert _broken_links(site) == []


def test_decision_links_contract(site):
    h = _read(site, "decision/2026-01-07_JGL_01-0")
    assert "En la Plataforma de Contratación: contrato menor, expediente 1186986R →" in h
    assert h.count("expediente 1186986R") == 1
    assert 'href="https://contrataciondelestado.es/ficha/1"' in h
    assert "expediente EXP-2" not in h


def test_decision_without_contract_has_no_line(site):
    assert "En la Plataforma de Contratación" not in _read(site, "decision/2026-01-07_JGL_01-1")


def test_search_index_has_company_nif_not_particular(site):
    rows = json.loads((site / "buscar" / "entidades.json").read_text(encoding="utf-8"))
    by_name = {r[1]: r for r in rows}
    assert by_name["Pinturas Nuevas, S.L."][4] == "B30999999" and by_name["Pinturas Nuevas, S.L."][3] == 2026
    assert by_name["Actúa, Servicios y Medio Ambiente, S.L."][4] == "B30000001"
    assert by_name["Sociedad Protectora de Animales de Yecla (SPANDY)"][4] == ""
    assert all(len(r) == 5 for r in rows)
    text = (site / "buscar" / "entidades.json").read_text(encoding="utf-8")
    assert PERSON_NIF not in text and "Perico" not in text


def test_search_js_matches_nif_without_spaces():
    from actas.web.template import static_file
    js = static_file("search.js").decode()
    assert 'replace(/[\\s.-]/g, "").toUpperCase()' in js and "x.nif === nifQuery" in js
    assert r"/^[A-Z]\d{7}[0-9A-Z]$/" in js and "indexOf(nifQuery)" not in js


def test_case_files_allowed(site):
    assert privacy._findings(CASE_FILE, set())
    assert CASE_FILE in (site / "datos" / "contratos-menores-2026.csv").read_text(encoding="utf-8")


def test_build_fails_on_leftover_name(mini_analysis, tmp_path, monkeypatch):
    a, db = mini_analysis
    out = tmp_path / "web"
    evil = CONTRACTS + [_contract("9", "alcaldia", f"Obra para {PERSON_NAME} en su casa", "2026-06-01", "B30999999",
                                  "Pinturas Nuevas, S.L.", 100)]
    # Substitution now hides the name; the net only fires if substitution lets one through.
    monkeypatch.setattr(contract_public, "public_rows", lambda rows, reviewed=None: [dict(r) for r in rows])
    with pytest.raises(ValueError, match="persona.*9"):
        build_site(a.parent, db, out, public_contracts=evil)
    assert not out.exists()


def test_build_fails_on_planted_honorific_name(mini_analysis, tmp_path, monkeypatch):
    a, db = mini_analysis
    out = tmp_path / "web"
    evil = CONTRACTS + [_contract("9", "alcaldia", "Floristería funeral D. Ramiro Gálvez", "2026-06-01", "B30999999",
                                  "Flores Nuevas, S.L.", 100)]
    monkeypatch.setattr(contract_public, "public_rows", lambda rows, reviewed=None: [dict(r) for r in rows])
    with pytest.raises(ValueError, match="persona.*9: D. Ramiro Gálvez"):
        build_site(a.parent, db, out, public_contracts=evil)
    assert not out.exists()


def test_build_hides_third_party_person(mini_analysis, tmp_path):
    a, db = mini_analysis
    out = tmp_path / "web"
    rows = CONTRACTS + [_contract("9", "alcaldia", "Defensa en P.A. 1/2026 interpuesto por Ramiro Gálvez Soto", "2026-06-01",
                                  "B30999999", "Abogados Nuevos, S.L.", 100)]
    build_site(a.parent, db, out, public_contracts=rows)
    text = "".join(f.read_text(encoding="utf-8") for f in out.rglob("*") if f.suffix in {".html", ".json", ".csv"})
    assert "interpuesto por un particular" in text and "Gálvez" not in text


def test_build_net_fails_on_planted_full_name(mini_analysis, tmp_path, monkeypatch):
    a, db = mini_analysis
    out = tmp_path / "web"
    evil = CONTRACTS + [_contract("9", "alcaldia", "Curso CAP para Ramiro Gálvez Soto", "2026-06-01", "B30999999",
                                  "Formación Nueva, S.L.", 100)]
    # Without the context rules, only the independent full-name net is left to catch it.
    monkeypatch.setattr(contract_public, "person_spans", lambda text, reviewed=None, company=None: [])
    monkeypatch.setattr(contract_public, "public_rows", lambda rows, reviewed=None: [dict(r) for r in rows])
    with pytest.raises(ValueError, match="persona.*9: Ramiro Gálvez Soto"):
        build_site(a.parent, db, out, public_contracts=evil)
    assert not out.exists()


def test_build_name_pair_net_fails_on_planted_nickname(mini_analysis, tmp_path, monkeypatch):
    a, db = mini_analysis
    out = tmp_path / "web"
    evil = CONTRACTS + [
        _contract("8", "alcaldia", "Visitas guiadas", "2026-06-01", "22222222J", "RODENAS MOLLA M. INMACULADA", 100),
        _contract("9", "alcaldia", "Visitas guiadas. Guía Oficial Inma Ródenas", "2026-06-02", "B30999999",
                  "Pinturas Nuevas, S.L.", 100)]
    # The substitution and the other nets bypassed: only the net with its own signal is left.
    monkeypatch.setattr(contract_public, "public_rows",
                        lambda rows, reviewed=None: [dict(r, particular=False) if r["id"] == "9" else
                                                     dict(r, titulo="Visitas", adjudicatario="un particular",
                                                          nif="", particular=True) for r in rows])
    for net in ("leftover_names", "leftover_persons", "leftover_full_names"):
        monkeypatch.setattr(contract_public, net, lambda *args, **kw: [])
    with pytest.raises(ValueError, match="parece llevar el nombre de una persona: 9: «Inma Ródenas»"):
        build_site(a.parent, db, out, public_contracts=evil)
    assert not out.exists()


def test_build_fails_without_reviewed_names(mini_analysis, tmp_path):
    a, db = mini_analysis
    (a.parent / "nombres_revisados.json").unlink()
    with pytest.raises(ValueError, match="nombres_revisados.json"):
        build_site(a.parent, db, tmp_path / "web", public_contracts=CONTRACTS)


def test_no_particular_reaches_any_file(site):
    for f in site.rglob("*"):
        if f.is_file() and f.suffix in {".html", ".json", ".csv"}:
            text = f.read_text(encoding="utf-8")
            for secret in (PERSON_NIF, PERSON_NAME, "Perico", "Delgado", "particular-"):
                assert secret not in text, (f, secret)


def test_internal_section_moved(mini_analysis, tmp_path):
    a, db = mini_analysis
    out = tmp_path / "web"
    build_site(a.parent, db, out, contracts=CONTRACTS, public_contracts=CONTRACTS)
    assert PERSON_NIF in (out / "interno" / "contratos-menores" / "alcaldia" / "2026" / "index.html").read_text(
        encoding="utf-8")
    assert "Perico" not in _read(out, "contratos-menores")
    assert _broken_links(out) == []
    with pytest.raises(ValueError, match="sin --contratos-menores"):
        publish(out, tmp_path)


def test_publish_accepts_public_contracts_only(mini_analysis, tmp_path):
    import subprocess
    a, db = mini_analysis
    out = tmp_path / "web"
    build_site(a.parent, db, out, public_contracts=CONTRACTS)
    assert not (out / "interno").exists()
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "-C", str(repo), "init", "-q", "-b", "main"], check=True)
    subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@e.com", "commit", "-q",
                    "--allow-empty", "-m", "x"], check=True)
    publish(out, repo, env={"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@e.com", "GIT_COMMITTER_NAME": "t",
                            "GIT_COMMITTER_EMAIL": "t@e.com"})


def test_cli_web_loads_public_contracts(mini_analysis, tmp_path, monkeypatch, capsys):
    a, db = mini_analysis
    monkeypatch.setattr(cli, "ROOT", a.parent.parent)
    monkeypatch.setattr(cli, "CONTRACTS_DIR", tmp_path / "contratos_menores")
    out = tmp_path / "web"
    cli.main(["--db", str(db), "web", "--out", str(out)])
    assert "no está" in capsys.readouterr().out
    assert "No hay datos de contratos cargados" in _read(out, "contratos-menores")
    (tmp_path / "contratos_menores").mkdir()
    (tmp_path / "contratos_menores" / "contratos.json").write_text(json.dumps(CONTRACTS), encoding="utf-8")
    cli.main(["--db", str(db), "web", "--out", str(out)])
    assert "Aviso" not in capsys.readouterr().out
    assert "Pinturas Nuevas" in _read(out, "contratos-menores/adjudicatarios")
    assert not (out / "interno").exists()


def test_notice_cites_platform(site):
    assert "datos abiertos de la Plataforma de Contratación" in NOTICE
    assert "datos abiertos de contratos menores de la Plataforma de Contratación del Sector Público" in SOURCE
    h = _read(site, "como-se-ha-hecho")
    assert "Plataforma de Contratación del Sector Público" in h and "contratos-menores-2026.csv" in h
    assert "Plataforma de Contratación" in _read(site, "aviso-legal")
    assert re.search(r"datos abiertos de contratos menores", _read(site, "decision/2026-01-07_JGL_01-0"))


@pytest.mark.parametrize("case_file", ["X1234567L", "12345678Z"])
def test_only_case_file_shapes_are_allowed(mini_analysis, tmp_path, case_file):
    a, db = mini_analysis
    out = tmp_path / "web"
    contracts = [_contract("1", "alcaldia", "Pintura", "2026-04-01", "B30999999", "Pinturas Nuevas, S.L.", 800,
                           expediente=case_file)]
    with pytest.raises(ValueError, match="privacidad"):
        build_site(a.parent, db, out, public_contracts=contracts)


def test_contracts_csv_link_only_in_years_with_contracts(site):
    h = _read(site, "como-se-ha-hecho")
    assert "contratos-menores-2026.csv" in h and "desde 2020" not in h


def test_publish_refuses_without_contracts_file(mini_analysis, tmp_path, monkeypatch):
    a, db = mini_analysis
    monkeypatch.setattr(cli, "ROOT", a.parent.parent)
    monkeypatch.setattr(cli, "CONTRACTS_DIR", tmp_path / "contratos_menores")
    with pytest.raises(SystemExit, match="no se publica sin contratos menores"):
        cli.main(["--db", str(db), "publish", "--out", str(tmp_path / "web"), "--to", str(tmp_path / "pub")])
    assert not (tmp_path / "web").exists()


def test_company_nif_bodies_never_a_particular():
    from actas.web.build import company_nif_bodies
    rows = [{"nif": "Q2866001G", "particular": False}, {"nif": "87654321X", "particular": True},
            {"nif": "", "particular": True}, {"nif": "12345678Z", "particular": False},
            {"nif": "87654321X", "particular": False}, {"nif": "DE123456789", "particular": False},
            {"nif": "b-30.350.516", "particular": False}]
    assert company_nif_bodies(rows) == {"2866001G", "30350516"}


def test_build_passes_with_company_cif_and_fails_without_it(mini_analysis, tmp_path, monkeypatch):
    a, db = mini_analysis
    cif = [_contract("8", "alcaldia", "Servicio de prueba", "2026-06-01", "Q2866001G", "Entidad Pública", 100)]
    out = tmp_path / "web"
    build_site(a.parent, db, out, public_contracts=CONTRACTS + cif)
    assert "Q2866001G" in "".join(p.read_text(encoding="utf-8") for p in out.rglob("*.html"))
    monkeypatch.setattr("actas.web.build.company_nif_bodies", lambda rows: set())
    with pytest.raises(ValueError, match="2866001G"):
        build_site(a.parent, db, tmp_path / "web2", public_contracts=CONTRACTS + cif)
