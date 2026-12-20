from collections import defaultdict

from actas.contract_stats import OTHER_LIMIT, WORKS_LIMIT, over_threshold, repeated, total_amount, winners
from actas.web import routes
from actas.web.contract_links import Links
from actas.web.fmt import e, eur, plain, rel, thousands
from actas.web.pages.contract_parts import (BODIES, acts_links, SOURCE, amount, contract_link, count, date_text, dates, filter_box,
                                            month_label, sort_cell, table, years_label, years_table, cell)
from actas.web.pages.data import contracts_csv
from actas.web.template import page
from actas.web.texts import section_title

VAT = "importe_con_iva"
BODY_ROWS = ("alcaldia", "junta-de-gobierno")


def _entity_cell(path: str, links: Links, r: dict, name_key: str = "adjudicatario") -> str:
    if r.get("particular"):
        # Only the Plataforma, the official source the title links to, shows who it is.
        return "un particular" + (f'<span class="meta"><a href="{e(r["url"])}" target="_blank" rel="noopener">'
                                  "Su nombre está en la Plataforma →</a></span>" if r.get("url") else "")
    name = e(r.get(name_key) or r.get("nif") or "—")
    slug = links.entity.get(r["clave"])
    link = f'<a href="{e(rel(path, routes.entity(slug)))}">{name}</a>' if slug else name
    return link + (f'<span class="meta">{e(r["nif"])}</span>' if r.get("nif") else "")


def _summary(rows: list[dict]) -> str:
    cells = []
    for b in BODY_ROWS:
        mine = [r for r in rows if r["organo"] == b]
        cells.append(f"{BODIES[b]}: {count(len(mine), 'contrato', 'contratos')}, "
                     f"{eur(total_amount(mine, VAT))} con IVA")
    return "; ".join(cells)


def _more(path: str, year: int | None = None) -> str:
    items = [(routes.contracts_winners(), "Adjudicatarios"), (routes.contracts_repeated(), "Repetidos")]
    if year is not None:
        items.append((routes.contracts_csv(year), f"Descargar {year} (CSV)"))
    return ('<p class="more">' + " · ".join(f'<a href="{e(rel(path, dst))}">{label}</a>' for dst, label in items)
            + "</p>")


def _source() -> str:
    return f'<p class="hint">{SOURCE}</p>'


def _index(archive, rows: list[dict]) -> str:
    path = routes.contracts_index()
    def label(y: int) -> str:
        return f'<a href="{e(rel(path, routes.contracts(y)))}">{y}</a>' if y in archive.sites else str(y)

    return ("<h1>Contratos menores</h1>"
            '<p class="lede">Contratos que el Ayuntamiento adjudica directamente, de la Alcaldía y de la Junta de '
            "Gobierno, según la Plataforma de Contratación del Sector Público.</p>"
            + (years_table(rows, label) if rows else '<p class="note">No hay datos de contratos cargados.</p>')
            + _more(path) + _source())


def _listing(path: str, year: int, rows: list[dict], links: Links) -> str:
    if not rows:
        note = ("Los datos abiertos de la Plataforma que usamos empiezan en 2020." if year < 2020
                else "No hay contratos menores en los datos de este año.")
        return (f"<h1>Contratos menores en {year}</h1>"
                f'<p class="note">{note}</p>'
                + _more(path) + _source())
    rows = sorted(rows, key=lambda r: (r["fecha"], r["id"]), reverse=True)
    lines = []
    for r in rows:
        text = plain(" · ".join(r.get(k) or "" for k in ("titulo", "adjudicatario", "nif", "expediente")))
        acts = acts_links(path, links, r)
        # The classes and labels only show on phones, where each row is a card (style.css).
        lines.append(f'<tr data-text="{e(text)}" data-type="{e(r["tipo"])}">'
                     f'{sort_cell(r["fecha"], date_text(r["fecha"]), cls="c-date")}'
                     f'<td class="c-body" data-label="Órgano">{BODIES[r["organo"]]}</td>'
                     f'<td class="c-title">{contract_link(r)}</td><td class="c-type">{e(r["tipo"])}</td>'
                     f'<td class="c-who" data-label="Adjudicatario">{_entity_cell(path, links, r)}</td>'
                     f'{sort_cell(r[VAT], amount(r[VAT]), num=True, cls="c-amount", label="Importe con IVA")}'
                     f'<td class="c-acts{"" if acts != "—" else " c-none"}" data-label="En las actas">{acts}</td></tr>')
    head = ["Fecha", "Órgano", "Contrato", "Tipo", "Adjudicatario", "#Importe con IVA", "En las actas"]
    return (f"<h1>Contratos menores en {year}</h1>"
            f'<p class="lede">{_summary(rows)}.</p>'
            + filter_box("contratos", "contrato", "contratos", "Título, adjudicatario, NIF o expediente",
                         sorted({r["tipo"] for r in rows}))
            + table(head, "".join(lines), "contratos", 50, sortable=(0, 5), sorted_by=0, cls="cards contracts")
            + '<p class="hint">Del más reciente al más antiguo, salvo que ordenes por otra columna. El título enlaza con la ficha de la Plataforma de '
              "Contratación.</p>" + _more(path, year) + _source())


def _winners(path: str, rows: list[dict], links: Links) -> str:
    companies = [r for r in rows if not r["particular"]]
    persons = [r for r in rows if r["particular"]]
    ws = winners(companies, VAT)
    lines = "".join(
        f'<tr data-text="{e(plain((w["nombre"] or "") + " · " + (w["nif"] or "")))}">'
        + cell(_entity_cell(path, links, {"clave": w["clave"], "nombre": w["nombre"], "nif": w["nif"]}, "nombre"),
               "c-full c-main")
        + sort_cell(w["contratos"], thousands(w["contratos"]), num=True, cls="c-sep", label="Contratos")
        + sort_cell(w["total"], eur(w["total"]), num=True, cls="c-sep c-end c-big", label="Importe con IVA")
        + cell(years_label(w["anios"]), "c-full", "Años")
        + sort_cell(w["primera"], date_text(w["primera"]), label="Primero")
        + sort_cell(w["ultima"], date_text(w["ultima"]), cls="c-end", label="Último")
        + sort_cell(w["dias_mediana"], "—" if w["dias_mediana"] is None else w["dias_mediana"], num=True,
                    label="Días entre contratos")
        + sort_cell(w["max_mes"], month_label(w), cls="c-end", label="Máximo en un mes") + "</tr>" for w in ws)
    if persons:
        people = len({r["clave"] for r in persons})
        lines += ("<tr data-pinned>" + cell(f"Particulares ({count(people, 'persona', 'personas')})", "c-full c-main")
                  + cell(thousands(len(persons)), "num c-sep", "Contratos")
                  + cell(eur(total_amount(persons, VAT)), "num c-sep c-end c-big", "Importe con IVA")
                  + "<td></td><td></td><td></td><td class=\"num\">—</td><td></td></tr>")
    head = ["Adjudicatario", "#Contratos", "#Importe con IVA", "Años", "Primero", "Último",
            "#Días entre contratos", "Máximo en un mes"]
    return ("<h1>Adjudicatarios de contratos menores</h1>"
            f'<p class="lede">{count(len(ws), "adjudicatario", "adjudicatarios")}.</p>'
            + filter_box("adjudicatarios", "adjudicatario", "adjudicatarios", "Nombre o NIF")
            + table(head, lines, "adjudicatarios", 50, sortable=(1, 2, 4, 5, 6, 7), sorted_by=1, cls="cards")
            + '<p class="hint">De más a menos contratos, salvo que ordenes por otra columna. Los particulares van '
              "siempre al final. Mediana de días: entre un contrato y el siguiente de la misma empresa. "
              "Máximo en un mes: el mes con más contratos.</p>" + _more(path) + _source())


def _repeated(path: str, rows: list[dict], links: Links) -> str:
    companies = [r for r in rows if not r["particular"]]
    groups = repeated(companies, field=VAT)
    lines = "".join(
        "<tr>" + cell(_entity_cell(path, links, {"clave": g["clave"], "nombre": g["nombre"], "nif": g["nif"]},
                                   "nombre"), "c-full c-main")
        + cell(f'{e(g["ejemplo"])}<span class="meta">'
               f'{"título parecido" if g["criterio"] == "titulo" else "mismo código CPV " + e(g["objeto"])}</span>',
               "c-full", "Encargo")
        + sort_cell(g["contratos"], thousands(g["contratos"]), num=True, cls="c-sep", label="Contratos")
        + sort_cell(g["total"], eur(g["total"]), num=True, cls="c-sep c-end c-big", label="Importe con IVA")
        + cell(dates(g["fechas"]), "c-full", "Fechas") + "</tr>" for g in groups)
    sums = "".join(
        "<tr>" + cell(_entity_cell(path, links, {"clave": o["clave"], "nombre": o["nombre"], "nif": o["nif"]},
                                   "nombre"), "c-full c-main")
        + sort_cell(o["anio"], o["anio"], cls="c-sep", label="Año") + cell(e(o["tipo"]), "c-sep c-end", "Tipo")
        + sort_cell(o["contratos"], thousands(o["contratos"]), num=True, label="Contratos")
        + sort_cell(o["total"], eur(o["total"]), num=True, cls="c-end c-big", label="Suma sin IVA")
        + cell(eur(o["limite"]), "num c-full", "Máximo de un contrato") + "</tr>"
        for o in over_threshold(companies))
    none = '<p class="note">Ninguno.</p>'
    return ("<h1>Contratos menores repetidos</h1><h2>Mismo adjudicatario, mismo encargo</h2>"
            '<p class="hint">Tres o más contratos de una misma empresa con un título parecido (sin fechas ni '
            "números) o con el mismo código CPV. Importes con IVA.</p>"
            + (table(["Adjudicatario", "Encargo", "#Contratos", "#Importe con IVA", "Fechas"], lines, page_size=50,
                     sortable=(2, 3), sorted_by=2, cls="cards")
               if groups else none)
            + "<h2>Suma anual por encima del máximo de un contrato menor</h2>"
            f'<p class="hint">Cada contrato menor tiene un máximo de {thousands(OTHER_LIMIT)} € sin IVA '
            f"({thousands(WORKS_LIMIT)} € en obras). Esta tabla suma, por año, los contratos de una misma empresa "
            "y tipo. Esta tabla usa importes sin IVA, como el máximo.</p>"
            + (table(["Adjudicatario", "Año", "Tipo", "#Contratos", "#Suma sin IVA", "#Máximo de un contrato"],
                     sums, page_size=50, sortable=(1, 3, 4), sorted_by=4,
                     cls="cards") if sums else none)
            + _more(path) + _source())


def generate(archive, rows: list[dict], links: Links) -> list[tuple[str, str]]:
    by_year = defaultdict(list)
    for r in rows:
        by_year[r["anio"]].append(r)
    latest = archive.latest
    out = []

    def add(path: str, title: str, content: str, site) -> None:
        out.append((path, page(path, title, content, site, "contracts")))

    index, winners_path, repeated_path = routes.contracts_index(), routes.contracts_winners(), routes.contracts_repeated()
    add(index, "Contratos menores", _index(archive, rows), latest)
    add(winners_path, "Adjudicatarios de contratos menores", _winners(winners_path, rows, links), latest)
    add(repeated_path, "Contratos menores repetidos", _repeated(repeated_path, rows, links), latest)
    for y, site in archive.sites.items():
        path = routes.contracts(y)
        add(path, section_title("contracts", y), _listing(path, y, by_year.get(y, []), links), site)
    return out


def files(archive, rows: list[dict]) -> list[tuple[str, str]]:
    return [(routes.contracts_csv(y), contracts_csv(rows, y)) for y in archive.sites]
