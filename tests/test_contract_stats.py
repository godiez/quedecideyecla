from actas.contract_stats import normalize_title, over_threshold, repeated, resolve_keys, winner_key, winners


def row(fecha="2024-01-01", nif="B12345678", nombre="Flores SL", titulo="Flores", importe=1000.0,
        tipo="Suministros", cpv=None, organo="alcaldia"):
    return {
        "fecha": fecha, "anio": int(fecha[:4]), "nif": nif, "adjudicatario": nombre,
        "titulo": titulo, "importe_sin_iva": importe, "tipo": tipo, "cpv": cpv, "organo": organo,
    }


def test_winner_key():
    assert winner_key("b-12345678 ", "X") == "B12345678"
    assert winner_key(None, "Ana Pérez SL") == "nombre-ana-perez-sl"


def test_single_contract_has_no_gap():
    (w,) = winners([row()])
    assert w["dias_mediana"] is None
    assert w["contratos"] == 1
    assert w["clave"] == "B12345678"


def test_gaps_and_month_peak():
    three = winners([row("2024-03-01"), row("2024-03-11"), row("2024-03-21"), row("2024-01-05")])[0]
    assert three["dias_mediana"] == 10
    assert three["max_mes"] == 3
    assert three["mes_max"] == "2024-03"
    assert three["primera"] == "2024-01-05" and three["ultima"] == "2024-03-21"
    assert three["anios"] == [2024]
    assert three["organos"] == {"alcaldia": 4}


def test_same_day_gap_is_zero():
    assert winners([row("2024-03-01"), row("2024-03-01"), row("2024-03-01")])[0]["dias_mediana"] == 0


def test_winners_sorted_and_skips_anonymous():
    rs = [row(nif="A1"), row(nif="B2"), row(nif="B2"), row(nif=None, nombre=None)]
    assert [w["clave"] for w in winners(rs)] == ["B2", "A1"]


def test_normalize_title():
    a = normalize_title("CM Suministro de flores Feria 2024")
    assert a == normalize_title("C.M. suministro de flores feria 2025")
    assert normalize_title("Co.menor de Servicio de limpieza, marzo") == normalize_title("CSU.M servicio de limpieza abril")
    assert normalize_title("CMSU: contrato menor de suministro de tóner") == normalize_title("Suministro de tóner")
    assert normalize_title("C.M.Se. Mantenimiento de ascensores") == "mantenimiento de ascensores"
    assert normalize_title("CMO Bacheo de caminos") == "bacheo de caminos"
    assert normalize_title("CMS: Suministro de agua") == normalize_title("C.M.S.U. suministro de agua")
    assert normalize_title("CMSe servicio de poda") == "servicio de poda"
    assert normalize_title("Obras de cmo") == "obras de cmo"


def test_repeated_needs_three():
    two = [row("2024-01-01", titulo="CM flores 2024"), row("2024-02-01", titulo="CM flores 2025")]
    assert repeated(two) == []
    three = two + [row("2024-03-01", titulo="C.M. Flores", importe=500.0)]
    (g,) = repeated(three)
    assert g["criterio"] == "titulo" and g["contratos"] == 3 and g["total"] == 2500.0
    assert g["fechas"] == ["2024-01-01", "2024-02-01", "2024-03-01"]


def test_repeated_by_cpv():
    titles = ["Obra a", "Obra b", "Obra b"]
    rs = [row(titulo=t, cpv="111", fecha=f"2024-0{n}-01") for n, t in enumerate(titles, 1)]
    (g,) = repeated(rs)
    assert g["criterio"] == "cpv" and g["objeto"] == "111" and g["ejemplo"] == "Obra b"


def test_over_threshold():
    services = [row(importe=9000.0, tipo="Servicios"), row(importe=9000.0, tipo="Servicios")]
    (o,) = over_threshold(services)
    assert o["limite"] == 15000 and o["total"] == 18000.0 and o["contratos"] == 2
    works = [row(importe=19000.0, tipo="Obras"), row(importe=19000.0, tipo="Obras")]
    assert over_threshold(works) == []


def test_masked_nif_two_names_two_keys():
    rs = resolve_keys([row(nif="***7041**", nombre="Ana López Ruiz"), row(nif="***7041**", nombre="Pedro Gil")])
    keys = [r["clave"] for r in rs]
    assert keys == ["***7041**-ana-lopez-ruiz", "***7041**-pedro-gil"]
    assert {w["nif"] for w in winners(rs)} == {"***7041**"}


def test_masked_nif_resolved_by_name_and_digits():
    masked = row("2025-01-01", nif="***7041**", nombre="JOSE PASTOR MIRALLES")
    full = row("2020-01-01", nif="12370418Y", nombre="Pastor Miralles, José")
    original = dict(masked)
    rs = resolve_keys([masked, full])
    assert masked == original and "clave" not in masked
    assert [r["clave"] for r in rs] == ["12370418Y", "12370418Y"]
    (w,) = winners(rs)
    assert w["contratos"] == 2 and w["nif"] == "12370418Y"


def test_masked_nif_not_resolved_when_digits_differ():
    rs = resolve_keys([row(nif="***7041**", nombre="Jose Pastor"), row(nif="12370518Z", nombre="Pastor Jose")])
    assert [r["clave"] for r in rs] == ["***7041**-jose-pastor", "12370518Z"]
    assert len(winners(rs)) == 2


def test_masked_nif_not_resolved_when_ambiguous():
    rs = resolve_keys([row(nif="***7041**", nombre="Jose Gil"), row(nif="11170410A", nombre="Jose Gil"),
                       row(nif="22270412B", nombre="Gil Jose")])
    assert rs[0]["clave"] == "***7041**-jose-gil"


def test_repeated_and_over_threshold_use_resolved_key():
    rs = resolve_keys([row(f"2024-0{n}-01", nif="***7041**", nombre="Jose Gil", titulo="Flores", importe=6000.0)
                       for n in (1, 2)] + [row("2024-03-01", nif="12270410A", nombre="Gil Jose", titulo="Flores",
                                               importe=6000.0)])
    (g,) = repeated(rs)
    assert g["clave"] == "12270410A" and g["nif"] == "12270410A" and g["contratos"] == 3
    (o,) = over_threshold(rs)
    assert o["clave"] == "12270410A" and o["nif"] == "12270410A" and o["total"] == 18000.0


def test_resolve_keys_keeps_a_key_already_resolved():
    rs = resolve_keys([row(nif="***7041**", nombre="Jose Gil"), row(nif="12270410A", nombre="Gil Jose")])
    assert [r["clave"] for r in resolve_keys(rs[:1])] == ["12270410A"]


def test_repeated_drops_cpv_group_with_the_same_contracts():
    same = [row(f"2024-0{n}-01", titulo="Flores", cpv="111") for n in (1, 2, 3)]
    assert [g["criterio"] for g in repeated(same)] == ["titulo"]
    more = same + [row("2024-04-01", titulo="Plantas", cpv="111")]
    assert sorted(g["criterio"] for g in repeated(more)) == ["cpv", "titulo"]


def test_repeated_total_field():
    rows = [{"clave": "B1", "adjudicatario": "X", "titulo": "Reparación de coches", "cpv": "1", "fecha": f"2024-0{i}-01",
             "anio": 2024, "importe_sin_iva": 100.0, "importe_con_iva": 121.0} for i in (1, 2, 3)]
    assert repeated(rows)[0]["total"] == 300.0
    assert round(repeated(rows, field="importe_con_iva")[0]["total"], 2) == 363.0
