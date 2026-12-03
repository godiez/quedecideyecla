import pytest

from actas.readers import generico

PAGE = """
<h2>Actas del Pleno 2024</h2>
<a href="/docs/convocatoria_pleno_12_2024.pdf">Convocatoria del Pleno nº 12</a>
<a href="/docs/orden-del-dia-12.pdf">Orden del día</a>
<a href="/docs/acta_12.pdf">Acta nº 12, sesión ordinaria del 3 de marzo de 2024</a>
<a href="https://sede.villanueva.example/docs/2024-04-07_pleno.pdf?v=2">Ver acta</a>
<a href="/docs/Acta%2014%2028-05-2024.pdf"><span>Descargar</span></a>
<a href="/docs/acta_12.pdf">Acta nº 12 (copia)</a>
<a href="/docs/memoria.pdf">Memoria anual</a>
<a href="/otra-pagina/">Acta nº 15, 3 de junio de 2024</a>
"""


def test_reads_the_minutes_linked_in_any_page():
    links = generico.parse_listing(PAGE, "https://www.villanueva.example/plenos/", "plenary_minutes")
    assert [(m.url, m.date, m.number) for m in links] == [
        ("https://www.villanueva.example/docs/acta_12.pdf", "2024-03-03", 12),
        ("https://sede.villanueva.example/docs/2024-04-07_pleno.pdf?v=2", "2024-04-07", None),
        ("https://www.villanueva.example/docs/Acta%2014%2028-05-2024.pdf", "2024-05-28", 14),
    ]
    assert {m.kind for m in links} == {"plenary_minutes"}
    assert links[0].title == "Acta nº 12, sesión ordinaria del 3 de marzo de 2024"


@pytest.mark.parametrize("name, expected", [
    ("acta_12_03-03-2024.pdf", ("2024-03-03", 12)),
    ("Acta 03-03-2024.pdf", ("2024-03-03", None)),  # the day is not the number
    ("Sesión 3 de marzo de 2024", ("2024-03-03", None)),
    ("ACTA PLENO Nº 18(29-12-2022).pdf", ("2022-12-29", 18)),
    ("2018_12_28_acta_jgl.pdf", ("2018-12-28", None)),
    ("pleno-ordinario-numero-7-2023.pdf", (None, 7)),
    ("acta_03_03_24.pdf", ("2024-03-03", None)),
    ("documento.pdf", (None, None)),
])
def test_date_and_number_from_a_name(name, expected):
    assert generico.session_from_filename(name) == expected


def test_a_call_is_not_minutes():
    assert generico.looks_like_call("Convocatoria Pleno 12.pdf")
    assert not generico.looks_like_call("Acta Pleno 12.pdf")
