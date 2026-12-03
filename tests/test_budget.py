import json
from datetime import date

import pytest

from actas import budget


def _row(code, name, planned, executed, population=34037):
    return [code, "Gastos", f"<a class='articulo' data-code='{code}'>{name}</a>", "", "", "", planned, executed,
            0.0, population, ""]


def _payload(rows, month=12, day=31):
    return {"data": rows, "monthData": month, "dayData": day, "dataQuarter": 4}


def test_parse_table_cleans_codes_and_names():
    rows, population = budget.parse_table(_payload([
        _row("G22", "22.Material, suministros y otros", 100.0, 90.5),
        _row("G12", "12.Funcionarios &amp; laborales", 50.0, 49.0, population=34100)]))
    assert rows == [{"codigo": "12", "nombre": "Funcionarios & laborales", "previsto_eur": 50.0, "ejecutado_eur": 49.0},
                    {"codigo": "22", "nombre": "Material, suministros y otros", "previsto_eur": 100.0,
                     "ejecutado_eur": 90.5}]
    assert population == 34037
    assert budget.parse_table({"data": []}) == ([], None)


class FakeFetcher:
    def __init__(self):
        self.urls = []

    def get_json(self, url):
        self.urls.append(url)
        if "yyyy=2014" in url:
            return _payload([])
        month, day = (9, 30) if "yyyy=2026" in url else (12, 31)
        code = {"politics": "13", "expense": "G12", "income": "I11"}[url.split("trimloc=")[1].split("&")[0]]
        return _payload([_row(code, f"{code[-2:]}.Algo", 10.0, 8.0)], month, day)


def test_fetch_skips_years_without_data_and_keeps_the_cut_date():
    f = FakeFetcher()
    years = budget.fetch(f, "https://pueblo.example/", [2014, 2025, 2026])
    assert list(years) == ["2025", "2026"]
    assert years["2026"]["datos_hasta"] == "2026-09-30" and years["2025"]["datos_hasta"] == "2025-12-31"
    assert years["2025"]["habitantes"] == 34037
    assert years["2025"]["programas"][0]["codigo"] == "13" and years["2025"]["ingresos"][0]["codigo"] == "11"
    assert all(u.startswith("https://pueblo.example/politicas/getDataTable.jsp?yyyy=") for u in f.urls)


def test_save_and_load_with_chapters_and_notes(tmp_path):
    years = {"2025": {"datos_hasta": "2025-12-31", "habitantes": 1000,
                      "programas": [{"codigo": "33", "nombre": "Cultura", "previsto_eur": 5, "ejecutado_eur": 6}],
                      "gastos": [{"codigo": "12", "nombre": "a", "previsto_eur": 10, "ejecutado_eur": 9},
                                 {"codigo": "13", "nombre": "b", "previsto_eur": 5, "ejecutado_eur": 5},
                                 {"codigo": "62", "nombre": "c", "previsto_eur": 0, "ejecutado_eur": 7}],
                      "ingresos": [{"codigo": "11", "nombre": "d", "previsto_eur": 15, "ejecutado_eur": 20}]},
             "2026": {"datos_hasta": "2026-09-30", "habitantes": 1000,
                      "programas": [{"codigo": "33", "nombre": "Cultura", "previsto_eur": 5, "ejecutado_eur": 0}],
                      "gastos": [], "ingresos": []}}
    budget.save(tmp_path / budget.FILENAME, "https://pueblo.example/", years, date(2026, 11, 29))
    text = (tmp_path / budget.FILENAME).read_text(encoding="utf-8")
    assert '{"codigo": "12", "nombre": "a", "previsto_eur": 10, "ejecutado_eur": 9}' in text
    (tmp_path / budget.NOTES).write_text(json.dumps({"_nota": "x", "2026": "Cifras prorrogadas."}), encoding="utf-8")
    b = budget.load(tmp_path)
    y = b[2025]
    assert y.complete and y.programs_executed and y.note == ""
    assert (y.planned, y.executed, y.income_executed) == (15, 21, 20)
    assert [(c.code, c.name, c.planned, c.executed) for c in y.expense_chapters] == [
        ("1", "Personal", 15, 14), ("6", "Inversiones", 0, 7)]
    assert y.income_chapters[0].name == "Impuestos directos"
    assert not b[2026].complete and not b[2026].programs_executed and b[2026].note == "Cifras prorrogadas."


def test_no_file_no_budget(tmp_path):
    assert budget.load(tmp_path) == {}


def test_mismatches_between_policies_and_chapters():
    line = lambda planned, executed: {"codigo": "1", "nombre": "x", "previsto_eur": planned, "ejecutado_eur": executed}
    years = {"2016": {"programas": [line(100, 90)], "gastos": [line(100, 80)]},
             "2017": {"programas": [line(120, 90)], "gastos": [line(100, 90)]},
             "2025": {"programas": [line(100, 90)], "gastos": [line(100.4, 90)]},
             "2026": {"programas": [line(100, 0)], "gastos": [line(100, 50)]}}
    assert budget.mismatches(years) == ["2016: lo gastado suma 90.00 € por políticas y 80.00 € por capítulos",
                                        "2017: lo presupuestado suma 120.00 € por políticas y 100.00 € por capítulos"]


def _year(tmp_path, revision=None):
    line = lambda code, planned, executed: {"codigo": code, "nombre": code, "previsto_eur": planned,
                                            "ejecutado_eur": executed}
    years = {"2026": {"datos_hasta": "2026-09-30", "habitantes": 10,
                      "programas": [line("13", 60, 0), line("33", 40, 0)],
                      "gastos": [line("12", 60, 30), line("22", 40, 20)],
                      "ingresos": [line("11", 100, 70)]}}
    budget.save(tmp_path / budget.FILENAME, "https://pueblo.example/", years, date(2026, 11, 29))
    if revision is not None:
        (tmp_path / budget.REVISION).write_text(json.dumps({"_nota": "x", "2026": revision}), encoding="utf-8")
    return years


def test_revision_replaces_what_was_budgeted_but_not_what_was_spent(tmp_path):
    _year(tmp_path, {"fuente": "https://pueblo.example/borm.pdf", "total_eur": 120,
                     "gastos_capitulos": {"1": 50, "2": 50, "6": 20}, "ingresos_capitulos": {"1": 120},
                     "programas": {"13": 70, "33": 50}})
    b = budget.load(tmp_path)[2026]
    assert [(c.code, c.planned, c.executed) for c in b.expense_chapters] == [("1", 50, 30), ("2", 50, 20), ("6", 20, 0)]
    assert (b.planned, b.executed, b.income_planned, b.income_executed) == (120, 50, 120, 70)
    assert [(x.code, x.planned) for x in b.programs] == [("13", 70), ("33", 50)]
    assert b.source == "https://pueblo.example/borm.pdf"


def test_empty_revision_changes_nothing(tmp_path):
    _year(tmp_path, {"fuente": "", "total_eur": 120, "gastos_capitulos": {}, "ingresos_capitulos": {}, "programas": {}})
    b = budget.load(tmp_path)[2026]
    assert (b.planned, b.programs[0].planned) == (100, 60)


def test_revision_that_does_not_add_up_stops_everything(tmp_path):
    _year(tmp_path, {"total_eur": 120, "gastos_capitulos": {"1": 50, "2": 60}})
    with pytest.raises(ValueError, match="gastos_capitulos: suma 110.00 € y el total es 120.00 €"):
        budget.load(tmp_path)


def test_revision_with_a_policy_the_portal_does_not_have(tmp_path):
    _year(tmp_path, {"total_eur": 120, "programas": {"13": 70, "99": 50}})
    with pytest.raises(ValueError, match="políticas de gasto que el portal no tiene: 99"):
        budget.load(tmp_path)


def test_revision_status_says_when_the_portal_caught_up(tmp_path):
    years = _year(tmp_path, {"total_eur": 100, "gastos_capitulos": {"1": 90}})
    assert budget.revision_status(tmp_path, years) == [
        "2026 gastos_capitulos: suma 90.00 € y el total es 100.00 €",
        "2026: el portal ya tiene el presupuesto de 100.00 €; la revisión de 2026 sobra"]
