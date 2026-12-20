from datetime import date
from types import SimpleNamespace

from actas.contract_stats import winners
from actas.web.contract_links import link


def row(id="1", nif="B12345678", nombre="Flores SL", expediente="", particular=False, importe=100.0, iva=121.0):
    return {
        "id": id, "clave": nif if not particular else f"particular-{id}", "nif": nif, "adjudicatario": nombre,
        "expediente": expediente, "particular": particular, "importe_sin_iva": importe, "importe_con_iva": iva,
        "fecha": "2024-01-01", "anio": 2024, "organo": "alcaldia",
    }


def archive(entities=(), decisions=(), sessions=None):
    sessions = sessions or {"jgl": SimpleNamespace(body="JGL", date=date(2020, 1, 28))}
    return SimpleNamespace(
        entities={e.slug: e for e in (SimpleNamespace(slug=s, name=n) for s, n in entities)},
        decisions={d.slug: d for d in (SimpleNamespace(slug=x[0], case_file=x[1], session_doc=(x[2:] or ("jgl",))[0])
                                       for x in decisions)},
        sessions=sessions,
    )


def test_joins_by_normalized_name():
    rows = [row(nombre="INFOMICRO COMUNICACIONES SL")]
    links = link(rows, archive(entities=[("infomicro", "Infomicro Comunicaciones, S.L.")]))
    assert links.entity == {"B12345678": "infomicro"}
    assert links.new_entities == {}


def test_ambiguous_name_is_not_joined():
    rows = [row(nombre="Flores SL")]
    links = link(rows, archive(entities=[("flores-a", "Flores S.L."), ("flores-b", "FLORES, SL")]))
    assert links.entity["B12345678"] not in ("flores-a", "flores-b")
    assert links.new_entities[links.entity["B12345678"]]["clave"] == "B12345678"


def test_names_pointing_to_different_entities_are_ambiguous():
    rows = [row("1", nombre="Flores SL"), row("2", nombre="Plantas SL")]
    links = link(rows, archive(entities=[("flores", "Flores SL"), ("plantas", "Plantas SL")]))
    assert links.entity["B12345678"] not in ("flores", "plantas")


def test_new_entity_slug_does_not_collide():
    rows = [row("1", "B11111111", "Flores SL"), row("2", "B22222222", "Flores SL"), row("3", "B33333333", "Flores SL")]
    links = link(rows, archive(entities=[("flores-sl", "Otra cosa")]))
    assert sorted(links.entity.values()) == ["flores-sl-2", "flores-sl-3", "flores-sl-4"]
    assert links.new_entities["flores-sl-2"] == {"nombre": "Flores SL", "nif": "B11111111", "clave": "B11111111"}


def test_new_entity_takes_most_frequent_name():
    rows = [row("1", nombre="Gamma SL"), row("2", nombre="Gamma S.L. "), row("3", nombre="Gamma S.L. ")]
    links = link(rows, archive())
    (info,) = links.new_entities.values()
    assert info["nombre"] == "Gamma S.L."


def test_new_entity_name_ties_break_alphabetically():
    rows = [row("1", nombre="Zeta SL"), row("2", nombre="Alfa SL")]
    (info,) = link(rows, archive()).new_entities.values()
    assert info["nombre"] == "Alfa SL"


def test_links_by_case_file():
    rows = [row("1", expediente="339928Y"), row("2", expediente="999999Z"), row("3", expediente="340001a ")]
    links = link(rows, archive(decisions=[("d1", "339928Y y 340001A"), ("d2", None)]))
    assert links.decisions == {"1": ["d1"], "3": ["d1"]}
    assert [r["id"] for r in links.contracts_by_decision["d1"]] == ["1", "3"]


def test_same_expediente_in_two_decisions():
    rows = [row("1", expediente="339928Y")]
    links = link(rows, archive(decisions=[("d1", "339928Y"), ("d2", "Expte. 339928Y")]))
    assert links.decisions == {"1": ["d1", "d2"]}
    assert [r["id"] for r in links.contracts_by_decision["d2"]] == ["1"]


def test_token_repeated_in_one_case_file_links_once():
    rows = [row("1", expediente="339928Y")]
    links = link(rows, archive(decisions=[("d1", "339928Y y 339928Y")]))
    assert links.decisions == {"1": ["d1"]}
    assert len(links.contracts_by_decision["d1"]) == 1


def test_particulars_never_linked():
    rows = [row("1", nif="", nombre="Flores SL", particular=True, expediente="339928Y")]
    links = link(rows, archive(entities=[("flores", "Flores SL")], decisions=[("d1", "339928Y")]))
    assert links.entity == {} and links.new_entities == {}
    assert links.decisions == {} and links.contracts_by_decision == {}


def test_winners_with_vat():
    rows = [row("1", importe=100.0, iva=121.0), row("2", importe=200.0, iva=242.0)]
    assert winners(rows)[0]["total"] == 300.0
    assert winners(rows, "importe_con_iva")[0]["total"] == 363.0


def test_decision_labels_name_body_and_date():
    from actas.web.pages.contract_parts import acts_links
    sessions = {"jgl": SimpleNamespace(body="JGL", date=date(2020, 1, 28)),
                "pleno": SimpleNamespace(body="PLENO", date=date(2020, 3, 2))}
    rows = [row("1", expediente="339928Y"), row("2")]
    links = link(rows, archive(decisions=[("d1", "339928Y", "jgl"), ("d2", "339928Y", "pleno")], sessions=sessions))
    assert links.decision_labels == {"d1": "Junta de Gobierno, 28/01/2020", "d2": "Pleno, 02/03/2020"}
    html = acts_links("2020/contratos-menores", links, rows[0])
    assert html.count("<a ") == 2
    assert "Junta de Gobierno, 28/01/2020 →</a>" in html and "Pleno, 02/03/2020 →</a>" in html
    assert 'decision/d1/"' in html and 'decision/d2/"' in html
    assert acts_links("2020/contratos-menores", links, rows[1]) == "—"
