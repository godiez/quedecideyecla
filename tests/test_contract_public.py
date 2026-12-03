from copy import deepcopy

import pytest

from actas.contract_public import PARTICULAR, is_company_nif, is_person, leftover_names, leftover_persons, public_rows
from actas.web.privacy import redact
from actas.web.texts import EMAIL


@pytest.mark.parametrize("nif", ["12345678Z", "X1234567L", "***4567**", "", None, "5123", "DE123456789", "PT123456789",
                                 "FR12345678901", "NL123456789B01", "B3035051"])
def test_is_person(nif):
    assert is_person(nif)


@pytest.mark.parametrize("nif", ["B30350516", "E30123456", "J30123456", "G30123456", "Q2866001G", "b-30.350.516",
                                 " B 30350516 "])
def test_is_not_person(nif):
    assert not is_person(nif) and is_company_nif(nif)


def row(**kw):
    base = {"id": "1", "titulo": "Obra", "nif": "B30350516", "adjudicatario": "CONSTRUCCIONES SL", "clave": "B30350516"}
    return base | kw


def test_public_rows_hides_person():
    rows = [row(id="1", nif="12345678Z", clave="12345678Z", adjudicatario="GALVEZ CAÑETE ELOY ARTURO",
                titulo="Actuación de Eloy Arturo Gálvez 12345678Z"),
            row(id="2")]
    before = deepcopy(rows)
    a, b = public_rows(rows)
    assert rows == before
    assert a["particular"] and a["adjudicatario"] == PARTICULAR and a["nif"] == ""
    assert "ELOY" not in str(a.values()).upper() and "12345678" not in str(a.values())
    assert not b["particular"] and b["adjudicatario"] == "CONSTRUCCIONES SL" and b["clave"] == "B30350516"


def test_title_name_any_order():
    r = row(nif="12345678Z", clave="12345678Z", adjudicatario="GALVEZ CAÑETE ELOY ARTURO",
            titulo="Actuación de Eloy Arturo Gálvez en fiestas")
    assert public_rows([r])[0]["titulo"] == "Actuación de un particular en fiestas"


def test_particular_clave_is_opaque_and_stable():
    rows = [row(id=str(i), nif=n, clave=n, adjudicatario="A B") for i, n in
            enumerate(["12345678Z", "11111111H", "12345678Z"])]
    out = public_rows(rows)
    assert [r["clave"] for r in out] == ["particular-1", "particular-2", "particular-1"]
    assert "12345678" not in str([list(r.values()) for r in out])


def test_redacts_plates_and_ids():
    out = redact("reparación vehículo 7365-GFV")
    assert "[dato oculto]" in out and "7365" not in out


def test_leftover_names():
    orig = [row(id="9", nif="12345678Z", adjudicatario="GALVEZ CAÑETE ELOY ARTURO"), row(id="10")]
    pub = [row(id="10", titulo="Servicio de Eloy Arturo Gálvez Cañete")]
    assert leftover_names(orig, pub) == ["10: GALVEZ CAÑETE ELOY ARTURO"]
    assert leftover_names(orig, public_rows(orig)) == []


@pytest.mark.parametrize("text,gone", [
    ("pago a 12345678Z", "12345678"),
    ("pago a X1234567L", "1234567"),
    ("llamar al 968 79 12 34", "968"),
    ("escribir a juan@example.com", "juan@"),
    ("finca 1234567AB1234C0001XY", "1234567AB"),
    ("DNI 12345678&amp;#173;Z", "12345678"),
    ("DNI 1234\u00ad5678Z", "12345678"),
    ("DNI 12345\u200b678Z", "12345"),
])
def test_redact_replaces(text, gone):
    out = redact(text)
    assert "[dato oculto]" in out and gone not in out


def test_redact_keeps_site_email():
    assert redact(f"contacto {EMAIL}") == f"contacto {EMAIL}"


@pytest.mark.parametrize("text", [
    "Obra de 1.222.463 m² de superficie",
    "Suministro por 12.345,67 euros",
    "Servicio por importe de 3.114.363 a 3.281.026",
])
def test_redact_false_positives(text):
    assert redact(text) == text


def test_single_name_word_is_left_alone():
    r = row(nif="12345678Z", clave="12345678Z", adjudicatario="GALVEZ CAÑETE ELOY ARTURO",
            titulo="Obra en calle Eloy IV")
    assert public_rows([r])[0]["titulo"] == "Obra en calle Eloy IV"


def test_leftover_two_word_match_is_not_flagged():
    orig = [row(id="9", nif="12345678Z", adjudicatario="GALVEZ CAÑETE ELOY ARTURO")]
    assert leftover_names(orig, [row(id="10", titulo="Calle Eloy Arturo")]) == []


def person(name, nif="12345678Z", **kw):
    return row(id=kw.pop("id", name), nif=nif, clave=nif, adjudicatario=name, titulo=kw.pop("titulo", "Obra"), **kw)


@pytest.mark.parametrize("title,gone", [
    ("Recurso P.A. 80/2020 interpuesto por Lidia Olmos Hernández (Sala Mambo).", ["LIDIA", "OLMOS", "HERN"]),
    ("Traslado José Ramón López Cuarteto de Jazz 2022", ["RAMÓN", "LOPEZ", "LÓPEZ"]),
    ("Edición catálogos exposición Óleos María José Soler Soler.", ["MARÍA", "SOLER"]),
    ("Grabacio0n y edición conferencia Francisco López Albaladejo. Casa de Cultura.", ["FRANCISCO", "ALBALADEJO"]),
])
def test_third_party_name_in_company_title(title, gone):
    people = [person("OLMOS HERNANDEZ LIDIA", nif="11111111H"), person("LOPEZ BERNAL JOSE RAMON", nif="22222222J"),
              person("SOLER SOLER MARIA JOSE", nif="33333333P"), person("LOPEZ ALBALADEJO FRANCISCO", nif="44444444A")]
    out = public_rows(people + [row(id="c", titulo=title)])[-1]["titulo"]
    assert PARTICULAR in out and not any(g in out.upper() for g in gone)


def test_third_party_names_in_another_particular_title():
    people = [person("CERDAN VIDAL INMACULADA", nif="11111111H", titulo="P.A. 112/2021 Inmaculada Cerdán Vidal, Ana Mª Gomis Mas, Juan Cerdán Vidal."),
              person("GOMIS MAS ANA MARIA", nif="22222222J"), person("CERDAN VIDAL JUAN", nif="33333333P")]
    out = public_rows(people)[0]["titulo"]
    assert not any(w in out.upper() for w in ["CERD", "VIDAL", "GOMIS", "INMACULADA"])
    assert leftover_names(people, public_rows(people)) == []


def test_repeated_words_are_not_a_name():
    people = [person("LUNA PARA ELVIRA"), person("ROMERO PINA JUAN MANUEL", nif="11111111H"),
              person("VAL SERNA JUAN MANUEL", nif="22222222J")]
    titles = ["Suministros de material didáctico para para para Curso SEPE",
              "Calles Infante D. Juan Manuel y Numancia"]
    out = public_rows(people + [row(id=str(i), titulo=t) for i, t in enumerate(titles)], REVIEWED)[3:]
    assert [r["titulo"] for r in out] == titles
    assert leftover_names(people, out) == []


def test_leftover_reports_three_distinct_words_only():
    orig = [person("GALVEZ CAÑETE ELOY ARTURO")]
    assert leftover_names(orig, [row(id="1", titulo="Eloy Arturo Gálvez")]) == ["1: GALVEZ CAÑETE ELOY ARTURO"]
    assert leftover_names(orig, [row(id="1", titulo="Eloy Eloy Arturo Arturo")]) == []


REVIEWED = {"Infante D. Juan Manuel": "calle", "Don Juan Tenorio": "obra", "José Antonio Abellán": "cargo público",
            "Don Lucio": "calle"}


def company_title(title, reviewed=REVIEWED):
    return public_rows([row(titulo=title)], reviewed)[0]["titulo"]


@pytest.mark.parametrize("title,expected", [
    ("Defensa Jurídica Ayuntamiento en P.A. 230/2019 interpuesto por D. José Pascual Carrión Olivares",
     "Defensa Jurídica Ayuntamiento en P.A. 230/2019 interpuesto por un particular"),
    ("Defensa en P.O. 335/2019 interpuesto por Dña. Rosa Lerma Ortega.", "Defensa en P.O. 335/2019 interpuesto por un particular."),
    ("Defensa en P.A. 93/2020 interpuesto por Juan Lerma Pastor (indemnización jubilación).",
     "Defensa en P.A. 93/2020 interpuesto por un particular (indemnización jubilación)."),
    ("LETRADO en P.O. 453/2022 interpuesto por Beatriz Mira Román. VISTA 29/05/2023.",
     "LETRADO en P.O. 453/2022 interpuesto por un particular. VISTA 29/05/2023."),
    ("Letrado en P.A. 353/2019 interpuesto por Alicia Ferrer Sánchez.", "Letrado en P.A. 353/2019 interpuesto por un particular."),
    ("LETRADA en P.O. 16/2023 interpuesto por Manuel Gil Hernández. VISTA 21/03/2024.",
     "LETRADA en P.O. 16/2023 interpuesto por un particular. VISTA 21/03/2024."),
    ("LETRADO en P.A. 330/2023 interpuesto por Juan Luis Osterman Bellido.", "LETRADO en P.A. 330/2023 interpuesto por un particular."),
    ("LETRADA en DSP 678/2023 interpuesto por Mª José Ribera Davó", "LETRADA en DSP 678/2023 interpuesto por un particular"),
    ("Recurso INTERPUESTOS POR Isidoro David Llorens Saez", "Recurso INTERPUESTOS POR un particular"),
    ("Defensa a instancia de Raúl Barceló Carpio", "Defensa a instancia de un particular"),
    ("Defensa en P.A. 357/2021. Josefa Martín Ortiz.", "Defensa en P.A. 357/2021. un particular."),
    ("Defensa en P.O. 423/2019 interpuesto por Mª Engracia Vergara García.", "Defensa en P.O. 423/2019 interpuesto por un particular."),
    ("Sustitución de limpiadora por baja laboral (Isabel Lerma)", "Sustitución de limpiadora por baja laboral (un particular)"),
    ("Corona de Flores fallecimiento Miguel Iniesta", "Corona de Flores fallecimiento un particular"),
    ("Contrato menor atenciones protocolarias funeral D. Miguel Sarrió", "Contrato menor atenciones protocolarias funeral un particular"),
    ("Suministro floristería funeral D. José Benlloch", "Suministro floristería funeral un particular"),
    ("Curso ARCGIS PRO por auxiliar delineante municipal D. Gabriel López Villena.",
     "Curso ARCGIS PRO por auxiliar delineante municipal un particular."),
    ("Gastos conferencia D. Jaime Ruiz Montoya Derechos de la Infancia 2024",
     "Gastos conferencia un particular Derechos de la Infancia 2024"),
    ("Gastos conferencias D. Antonio llorens Botella, día 9 de mayo", "Gastos conferencias un particular, día 9 de mayo"),
    ("Defensa D.F. 427/2020 OBRAS PROYECTA, S.L. (Miguel Mulero Pastor)", "Defensa D.F. 427/2020 OBRAS PROYECTA, S.L. (un particular)"),
])
def test_third_party_person_in_title(title, expected):
    assert company_title(title) == expected
    assert public_rows([person("OTRO NOMBRE CUALQUIERA", titulo=title)], REVIEWED)[0]["titulo"] == expected


@pytest.mark.parametrize("title", [
    "LETRADO en P.O. 10/2023 interpuesto por Lopez Montes Logistica, S.L. VISTA 22/02/2024.",
    "Defensa interpuesto por Construcciones López, S.L.",
    "Defensa en P.A. 186/2020 interpuesto por Sindicato Policias Locales y Bomberos.",
    "Defensa interpuesto por Comunidad de Regantes Del Carche",
    "Defensa en P.A. 27/2019 interpuesto por SPPLB",
    "Recurso de Apelación PEP Ext. efectos sentencia 143/2021",
    "Recurso de Casación por unificación de doctrina",
    "Bacheo calles Justina, Pintor Aguirre, Infante D. Juan Manuel y Numancia",
    "Obra de teatro Don Juan Tenorio30-10-21 Teatro Concha Segura",
    "Representación teatral \"DON JUAN TENORIO\" 15-11-25",
    "Reparación de pozo en cl. San Pascual con cl. Don Lucio",
    "Traslados a petición de la Sra. Alcaldesa,",
    "Informe del Sr. Alcalde sobre obras",
    "Actuación Agrupación Musical \"Ntra. Sra. de las Angustias\" 30 marzo 2024",
    "Material para el C.D. Las Teresas",
    "Proyecto a instancias de la CARM",
    "Alquiler (Sala Mambo)",
    "Defensa en P.O. 84/2023 Energía Renovable Región de Murcia, S.A.",
    "Procuradora en P.A. 449/2024 Puntuaciones Bolsa Empleo Periodista",
    "Procuradora en P.A. 54/2025 Daños por Alcantarillado. Responsabilidad Patrimonial.",
])
def test_non_person_titles_unchanged(title):
    assert company_title(title) == title


def test_reviewed_phrases_are_needed():
    assert company_title("Bacheo calle Infante D. Juan Manuel", {}) == "Bacheo calle Infante un particular"


def test_leftover_persons_flags_honorific_and_context():
    pub = [row(id="7", titulo="Funeral D. Pedro Gómez"), row(id="8", titulo="P.A. 1/2020 interpuesto por Ana Ruiz Soler"),
           row(id="9", titulo="Calle Infante D. Juan Manuel"), row(id="10", titulo="Defensa interpuesto por un particular"),
           row(id="11", titulo="Defensa interpuesto por Construcciones López, S.L.")]
    found = leftover_persons(pub, REVIEWED)
    assert [f.split(":")[0] for f in found] == ["7", "8"]
    assert "D. Pedro Gómez" in found[0] and "Ana Ruiz Soler" in found[1]
    assert leftover_persons(public_rows(pub, REVIEWED), REVIEWED) == []


def test_name_with_particles_bridged():
    r = person("GARCIA DE LA FUENTE PEDRO", titulo="Actuación de Pedro García de la Fuente en fiestas")
    assert public_rows([r])[0]["titulo"] == "Actuación de un particular en fiestas"


def test_name_matches_ignoring_accents_and_case():
    r = person("GALVEZ CAÑETE ELOY ARTURO", titulo="Actuación de ELOY gálvez Canete")
    assert public_rows([r])[0]["titulo"] == "Actuación de un particular"


def test_context_name_with_particles_and_lower_case_context():
    assert company_title("Defensa interpuesto por María de la Cruz Pérez") == "Defensa interpuesto por un particular"
    assert company_title("Defensa Interpuesto Por Ana Ruiz") == "Defensa Interpuesto Por un particular"


def test_context_single_word_is_left_alone():
    assert company_title("Defensa interpuesto por Ana.") == "Defensa interpuesto por Ana."


def test_initial_before_a_hidden_name_goes_too():
    r = person("MONREAL ORTEGA MARIA JOSEFA", titulo="CM SUMISTROS , Mº Josefa Monreal Ortega ( MYD), libros")
    assert public_rows([r])[0]["titulo"] == "CM SUMISTROS , un particular ( MYD), libros"


def test_reviewed_phrase_must_contain_the_whole_name():
    assert company_title("Obra en D. Lucio García Pérez") == "Obra en un particular"
    assert company_title("Bacheo calle Don Lucio y cl Numancia") == "Bacheo calle Don Lucio y cl Numancia"
    assert company_title("Bacheo calle Infante D. Juan Manuel") == "Bacheo calle Infante D. Juan Manuel"
    found = leftover_persons([row(id="5", titulo="Obra en D. Lucio García Pérez"), row(id="6", titulo="calle Don Lucio"),
                              row(id="7", titulo="calle Infante D. Juan Manuel")], REVIEWED)
    assert [f.split(":")[0] for f in found] == ["5"]


FULL_REVIEWED = REVIEWED | {"Juan Carlos I": "avenida", "José Luis Castillo": "IES"}


@pytest.mark.parametrize("title,gone", [
    ("Defensa en P.O. 412/2019 demandante: Vanessa Lorca Pérez sobre reconocimiento trabajadora laboral indefinida.",
     ["Vanessa", "Lorca", "Pérez"]),
    ("Defensa en P.O. 408/2019 demandante: Mª del Mar Cuenca Andrés sobre reconocimiento trabajadora.",
     ["Mª", "Mar", "Cuenca", "Andrés"]),
    ("Defensa en P.O. 411/2019 demandante: Mª Esther Moreno Tormo sobre reconocimiento trabajadora fija.",
     ["Esther", "Moreno", "Tormo"]),
    ("Defensa en P.A. 221/2019 demandante: Antonio Ortega Belmonte sobre denegación permiso.", ["Antonio", "Ortega", "Belmonte"]),
    ("Defensa en P.A. 269/2019 demandante: Pedro López Alcaraz sobre Abono indemnización de jubilación.",
     ["Pedro", "López", "Alcaraz"]),
    ("Defensa en P.A. 205/2019 demandante: Carlos Ortega Galvan, sobre estupefacientes.", ["Carlos", "Ortega", "Galvan"]),
    ("Procuradora en P.A. 473/2019 demandante: Alicia Ferrer Sánchez.", ["Alicia", "Ferrer", "Sánchez"]),
    ("Defensa en P.O. 480/2019 demandante: Hermanos Hernández Ibarra. Expropiación.", ["Hernández", "Ibarra"]),
    ("Defensa Ayto. en P.O. 278/2022 interp. por José Emilio Morte y otros", ["José", "Emilio", "Morte"]),
    ("Defensa Ayto. en P.O. 380/2023 interp. por Mª Luisa Navarro Mejías.", ["Luisa", "Navarro", "Mejías"]),
    ("LETRADO del Ayuntamiento en P.A. 112/2021 un particular, Ana Mª Gomis Mas, un particular.", ["Ana", "Gomis", "Mas"]),
    ("Curso formación CAP para Alejandro Diaz Carrasco Conductor Brigada de Obras", ["Alejandro", "Diaz", "Carrasco"]),
    ("Curso formación CAP para Francisco Javier Ruiz Albert del Servicio de Brigada de Caminos",
     ["Francisco", "Javier", "Ruiz", "Albert"]),
    ("Jornada con ponente Ana Isabel Cuevas Villena", ["Ana", "Isabel", "Cuevas", "Villena"]),
    ("Taller de Nerea Blasco y Pedro García Arnau", ["Nerea", "Blasco", "Pedro", "García", "Arnau"]),
    ("LETRADO del Ayuntamiento en P.A. 165/2022 Jeremy Randal y Richard Omar.", ["Jeremy", "Randal", "Richard", "Omar"]),
    ("Actuación musical Fco. Ortín Esteba fiestas", ["Fco.", "Ortín", "Esteba"]),
    ("PROCURADOR del Ayuntamiento en P.O. 143/2021 Josefa Lerma y Ana, Jose Agustin, Francisco y Dolores sánchez Lerma.",
     ["Josefa", "Lerma", "Ana", "Jose", "Agustin", "Francisco", "Dolores", "sánchez"]),
])
def test_full_name_anywhere_in_title(title, gone):
    for out in (company_title(title, FULL_REVIEWED),
                public_rows([person("OTRO NOMBRE CUALQUIERA", titulo=title)], FULL_REVIEWED)[0]["titulo"]):
        assert PARTICULAR in out
        words = set(out.replace(",", " ").replace(".", " ").split())
        assert not any(g.rstrip(".") in words or g in out.split() for g in gone), out
        assert leftover_persons([row(titulo=out)], FULL_REVIEWED) == []


@pytest.mark.parametrize("title", [
    "Bacheo calle Pintor Juan Albert",
    "Mantenimiento IES José Luis Castillo-Puche",
    "Bacheo calle Infante D. Juan Manuel",
    "Obras de Construcciones José López, S.L.",
    "Señalización avenida Juan Carlos I",
    "Premio Antonio Ortega de pintura",
    "Material para el Colegio Pedro Martínez Chacón",
    "Arreglo en c/ José Esteve Mora",
    "Fiestas de San Pascual Bailón",
    "Procesión Virgen del Rosario",
])
def test_full_name_exemptions(title):
    assert company_title(title, FULL_REVIEWED) == title
    assert leftover_persons([row(titulo=title)], FULL_REVIEWED) == []


def test_only_the_run_attached_to_a_street_is_exempt():
    assert company_title("Bacheo calle Pintor Juan Albert y Juan Ortuño García", FULL_REVIEWED) == \
        "Bacheo calle Pintor Juan Albert y un particular"


def test_artists_and_unattached_streets_are_hidden_too():
    assert company_title("Exposición del pintor Juan Ortuño", FULL_REVIEWED) == "Exposición del pintor un particular"
    assert company_title("Bacheo calles Justina, Infante D. Juan Manuel y Juan Ortuño", FULL_REVIEWED) == \
        "Bacheo calles Justina, Infante D. Juan Manuel y un particular"


def test_net_flags_a_full_name():
    found = leftover_persons([row(id="3", titulo="Curso para Alejandro Diaz Carrasco"),
                              row(id="4", titulo="Bacheo calle Pintor Juan Albert")], FULL_REVIEWED)
    assert [f.split(":")[0] for f in found] == ["3"]


def test_full_name_net_is_its_own_detector():
    from actas.contract_public import full_names
    assert full_names("Curso para Alejandro Diaz Carrasco del Servicio", FULL_REVIEWED) == ["Alejandro Diaz Carrasco"]
    assert full_names("Taller de Nerea Blasco y Pedro García", FULL_REVIEWED) == ["Nerea Blasco", "Pedro García"]
    assert full_names("Señalización avenida Juan Carlos I y IES José Luis Castillo-Puche", FULL_REVIEWED) == []
    assert full_names("Obras de Construcciones José López, S.L.", FULL_REVIEWED) == []
    assert full_names("Defensa interpuesto por un particular", FULL_REVIEWED) == []


@pytest.mark.parametrize("title", [
    "Material Ferretería Tomás Marzo 2021",
    "Contrato M. Servicio de limpieza",
    "Adquisición Furgoneta Mercedes Benz",
    "Concierto Domingo de Resurrección",
    "Suministro albaranes Nutrimentos Juan Ibáñez e Hijos",
    "Gasóleo para el pabellón \"José Ortega Chumilla\".",
    "Contratación de Escuela de Familias y otras actividades",
    "Rótulos para la calle de San Valentín y otros dos rótulos",
    "Material según presupuesto de Construcciones S.L., Julio 2023",
    "Parcheo calles Cánovas del Castillo, Colón y Cruz de Piedra AD202120012387000",
])
def test_full_name_rule_leaves_these_alone(title):
    assert company_title(title, FULL_REVIEWED) == title
    assert leftover_persons([row(titulo=title)], FULL_REVIEWED) == []


def test_lower_case_given_name():
    assert company_title("Vinilo exposición carmen Galiano", FULL_REVIEWED) == "Vinilo exposición un particular"
    assert company_title("Festival 10 de julio Verano en Danza", FULL_REVIEWED) == "Festival 10 de julio Verano en Danza"


def test_all_rules_hide_the_whole_name_at_once():
    people = [person("CASTILLO BERMEJO SANTIAGO", nif="11111111H")]
    out = public_rows(people + [row(id="c", titulo="Alarma según Fra. Proforma Santiago Castillo BERMEJO. octubre")],
                      FULL_REVIEWED)[-1]["titulo"]
    assert out == "Alarma según Fra. Proforma un particular. octubre"


def own_title(name, title, nif="12345678Z"):
    return public_rows([person(name, nif=nif, titulo=title)], FULL_REVIEWED)[0]["titulo"]


@pytest.mark.parametrize("title,expected", [
    ("Contrato menor de servicios Visitas guiadas Sept/Dic. Guía Oficial Inma Ródenas",
     "Contrato menor de servicios Visitas guiadas Sept/Dic. Guía Oficial un particular"),
    ("Suministro material, según albaranes adjuntos Digital Norte - JJ Benítez - septiembre 2021",
     "Suministro material, según albaranes adjuntos Digital Norte - un particular - septiembre 2021"),
    ("Edición y publicación video Exposición Juanjo Bernabé", "Edición y publicación video Exposición un particular"),
    ("Cartel de vinilo para exposición de Juanjo Ortiz", "Cartel de vinilo para exposición de un particular"),
    ("Catálogos exposición Acuarelas Encarni Rubio", "Catálogos exposición Acuarelas un particular"),
    ("Grabación y edición Exposición Marco Llamas.", "Grabación y edición Exposición un particular."),
    ("Reportaje fotográfico sobre mobiliario decorado por Paz Ros",
     "Reportaje fotográfico sobre mobiliario decorado por un particular"),
    ("Contrato menor privado espectáculo \"Instantes\" Estudio Danza Sheila Moya -Teatro Concha Segura marzo 2024",
     "Contrato menor privado espectáculo \"Instantes\" Estudio Danza un particular -Teatro Concha Segura marzo 2024"),
    ("Contrato menor privado Concierto Parade & Nacho Herrero el día 30 de enero de 2026 en el Auditorio Municipal",
     "Contrato menor privado Concierto Parade & un particular el día 30 de enero de 2026 en el Auditorio Municipal"),
    ("Contrato menor privado. La Jungla the music show by Javi Merino 13/05/2022 San Isidro 2022",
     "Contrato menor privado. La Jungla the music show by un particular 13/05/2022 San Isidro 2022"),
    ("Exposición Itinerante \"Andar para pintarlo\" de Zacarías Peral",
     "Exposición Itinerante \"Andar para pintarlo\" de un particular"),
    ("Edición ejemplares libro Maximiliano Gil Ferrando.", "Edición ejemplares libro un particular."),
    ("Unidad docente \" El pan nuestro de cada día\". J. Gèrard Programa U. Popular 2022-23",
     "Unidad docente \" El pan nuestro de cada día\". un particular Programa U. Popular 2022-23"),
    ("revisar climatizador, según presupuesto adjunto Ascensio R. sepbre 2020",
     "revisar climatizador, según presupuesto adjunto un particular sepbre 2020"),
    ("Vinilo Exposición fotografías José Luis navalón", "Vinilo Exposición fotografías un particular"),
])
def test_short_forms_rare_names_and_initials(title, expected):
    assert company_title(title, FULL_REVIEWED) == expected
    assert own_title("OTRO NOMBRE CUALQUIERA", title) == expected


def test_own_name_next_to_a_surname_in_own_contract():
    title = 'Servicio de limpieza del Aula de la Naturaleza "Coto Salinas", de Conesa Vidal, Abril 2022.'
    assert own_title("ANTONIA VIDAL REQUENA", title) == \
        'Servicio de limpieza del Aula de la Naturaleza "Coto Salinas", de un particular, Abril 2022.'


@pytest.mark.parametrize("name,title", [
    ("PEDRO BERNAL RICO", "Suministro de lavaderos Piletas Bernal"),
    ("JUAN BENIGNO RUIZ CASAS", "Material de ferretería según albarán de Ferretería Benigno, Noviembre 2023"),
    ("JUAN BENIGNO RUIZ CASAS", "Cerradura, copia de llave Ferretería Benigno Albarán F-V/1234"),
    ("JOSE ALCOLEA PEREZ", "Servicio de grúa según presupuesto de Grúas Alcolea"),
    ("ANTONIO IBORRA GARCIA", "Reparación de vehículo en Iborra Cars"),
    ("JOSE LORENTE LOPEZ", "Trabajos en la Casa Consistorial según presupuesto adjunto Carpintería Lorente junio 2021"),
    ("ANA BELDA LOPEZ", "Comida de convivencia en Tasca Ana"),
])
def test_sole_trader_trade_names_stay(name, title):
    assert own_title(name, title) == title


@pytest.mark.parametrize("title", [
    "Obras según presupuesto de Construcciones JJ Gómez junio 2021",
    "Obras según presupuesto de Construcciones J.J. Gómez Yecla",
])
def test_the_company_own_name_stays_in_its_contract(title):
    r = row(titulo=title, adjudicatario="CONSTRUCCIONES J. J. GOMEZ YECLA, SOCIEDAD LIMITADA")
    assert public_rows([r], FULL_REVIEWED)[0]["titulo"] == title
    assert leftover_persons([dict(r, particular=False)], FULL_REVIEWED) == []
    assert company_title(title.replace("Construcciones ", "")) != title.replace("Construcciones ", "")


@pytest.mark.parametrize("title", [
    "Fiestas en el Colegio S. José de Calasanz",
    "Arreglo trono Cristo de la Paz Semana Santa 2022",
    "Suministro bombillas Teatro >Concha Segura",
    "Suministro Ramos Flores Reinas y Damas San Isidro 2023",
    "Material de Construcciones Martínez Martínez, Febrero 2023",
    "Limpieza del Pabellón José Ortega Chumilla",
    "Campo nº2 del Complejo Juan Palao Azorín",
])
def test_places_and_businesses_stay(title):
    assert company_title(title, FULL_REVIEWED) == title


def test_two_surnames_without_a_given_name():
    people = [person("JOSE RAMON TAMBO RIUS", nif="11111111H")]
    out = public_rows(people + [row(id="c", titulo="Desmontaje de la exposición de Tambó Rius")], FULL_REVIEWED)
    assert out[-1]["titulo"] == "Desmontaje de la exposición de un particular"


def test_sra_and_s_no_longer_attach_a_name():
    assert company_title("Homenaje a la Sra. Ana López Pérez", FULL_REVIEWED) == "Homenaje a la un particular"
    assert company_title("Visita s. Juan García Pérez", FULL_REVIEWED) == "Visita s. un particular"


def test_name_pair_net_has_its_own_signal():
    from actas.contract_public import leftover_name_pairs, name_pairs, net_names
    original = [person("RODENAS MOLLA M. INMACULADA", nif="22222222J"), row(id="c", titulo="Obra")]
    names, weak = net_names(original)
    assert "RODENAS" in names
    assert name_pairs("Visitas guiadas. Guía Oficial Inma Ródenas", names, weak) == ["Inma Ródenas"]
    assert name_pairs("Pintura Teatro Concha Segura", names | {"SEGURA"}, weak) == []
    assert name_pairs("Obras en c/Inma Ródenas", names, weak) == []
    assert name_pairs("Obras de Inma Ródenas, S.L.", names, weak) == []
    assert name_pairs("Obras de Inma Ródenas", names, weak, company="INMA RODENAS SL") == []
    assert name_pairs("Obras de Inma Ródenas", names, weak, {"Inma Ródenas": "calle"}) == []
    # The substitution bypassed: the net still finds the name.
    planted = [row(id="c", titulo="Guía Oficial Inma Ródenas", particular=False)]
    assert leftover_name_pairs(original, planted) == ["c: «Inma Ródenas» en «Guía Oficial Inma Ródenas»"]
    assert leftover_name_pairs(original, public_rows(original + planted[:1])) == []


@pytest.mark.parametrize("title,expected", [
    ("Traslado 42 cuadros desde Elche de la donación Paz ROS", "Traslado 42 cuadros desde Elche de la donación un particular"),
    ("Programación Teatro, Monólogo Mar Saura 5 abril 2025", "Programación Teatro, Monólogo un particular 5 abril 2025"),
    ("Servicio técnico para conferencia Derechos de la Infancia 2023. Mar Riquelme, 13 de noviembre",
     "Servicio técnico para conferencia Derechos de la Infancia 2023. un particular, 13 de noviembre"),
    ("Desayuno con directores de los centros educativos y Mar Riquelme",
     "Desayuno con directores de los centros educativos y un particular"),
    ("Catálogo de la exposición de la Paz Ros", "Catálogo de la exposición de la un particular"),
    ("Concierto Dani Lerma fiestas", "Concierto un particular fiestas"),
    ("Taller de Santi Valls", "Taller de un particular"),
    ("Vinilo exposición tere Valls", "Vinilo exposición un particular"),
])
def test_given_names_that_are_common_words_before_a_surname(title, expected):
    assert company_title(title, FULL_REVIEWED) == expected


@pytest.mark.parametrize("title", [
    "Adquisición Furgoneta Mercedes Benz.",
    "Vigilancia del Campamento de los Reyes Magos",
    "Contrato menor privado Espectáculo Mar Nuestro 29-10-21",
    "Traslado autobús grupo de danza Virgen del Mar Festival Folclores",
    "Arreglo trono Cristo de la Paz Semana Santa 2022",
    "Bombillas Teatro Concha Segura",
])
def test_common_word_names_without_a_surname_stay(title):
    assert company_title(title, FULL_REVIEWED) == title


def test_name_pair_net_has_no_bare_article_exemption():
    from actas.contract_public import name_pairs
    names = {"INMA", "RODENAS", "VERA", "CRUZ"}
    assert name_pairs("Taller de la Inma Ródenas", names, set()) == ["Inma Ródenas"]
    assert name_pairs("Exposición Caminos de la Vera Cruz", names, set()) == []


def test_the_town_and_its_places_name_shops_not_people():
    from actas.contract_public import _common_nouns
    assert {"YECLA", "MURCIA", "VILLENA"} <= _common_nouns()
