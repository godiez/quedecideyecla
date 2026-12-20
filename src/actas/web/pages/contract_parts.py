"""Table, filter and cell helpers shared by the public and the internal contracts pages."""
from datetime import date

from actas import municipality
from actas.contract_stats import MONTHS, total_amount
from actas.web import routes
from actas.web.fmt import e, eur, rel, thousands

SOURCE = ("Datos abiertos de la Plataforma de Contratación del Sector Público. "
          "El órgano y la fecha son los que publica la Plataforma.")
BODIES = {"todos": "Todos", **dict(municipality.load().contract_bodies.values())}


def date_text(s: str | None) -> str:
    return date.fromisoformat(s).strftime("%d/%m/%Y") if s else "—"


def acts_links(path: str, links, row: dict) -> str:
    """One link per decision of the minutes with this contract's case file, named by its meeting."""
    slugs = links.decisions.get(row["id"], ()) if links else ()
    return " ".join(f'<a href="{e(rel(path, routes.decision(s)))}">{e(links.decision_labels.get(s, "Acta"))} →</a>'
                    for s in dict.fromkeys(slugs)) or "—"


def amount(x: float | None) -> str:
    return eur(x) if x is not None else "—"


def count(n: int, singular: str, plural: str) -> str:
    return f"1 {singular}" if n == 1 else f"{thousands(n)} {plural}"


def table(head: list[str], rows: str, table_id: str = "", page_size: int = 0, sortable: tuple[int, ...] = (),
          sorted_by: int | None = None, cls: str = "") -> str:
    """A heading that starts with «#» is a number column. Sortable columns need a `sort_cell` in every row;
    `sorted_by` is the column the rows already come sorted by, from high to low."""
    def th(i: int, h: str) -> str:
        cls = ' class="num"' if h.startswith("#") else ""
        sort = (" data-sort" + (' aria-sort="descending"' if i == sorted_by else "")) if i in sortable else ""
        return f"<th{cls}{sort}>{h.lstrip('#')}</th>"
    cells = "".join(th(i, h) for i, h in enumerate(head))
    attrs = ((f' id="{table_id}"' if table_id else "") + (f' class="{cls}"' if cls else "")
             + (f' data-page-size="{page_size}"' if page_size else ""))
    return (f'<div class="table-scroll"><table{attrs}><thead><tr>{cells}</tr></thead>'
            f"<tbody>{rows}</tbody></table></div>")


def cell(html, cls: str = "", label: str = "") -> str:
    """A table cell; the class and the label only show on phones, where the rows of a `cards` table are cards."""
    return f'<td{f' class="{cls}"' if cls else ""}{f' data-label="{label}"' if label else ""}>{html}</td>'


def years_table(rows: list[dict], label=str) -> str:
    """Contracts and amount with VAT of each body, per year; `label(year)` is the first cell."""
    bodies = [b for b in ("alcaldia", "junta-de-gobierno") if any(r["organo"] == b for r in rows)]
    lines = []
    for y in sorted({r["anio"] for r in rows}, reverse=True):
        cells = ""
        for b in bodies:
            part = [r for r in rows if r["anio"] == y and r["organo"] == b]
            # On phones the body is a subtitle above both cells (style.css); the empty one keeps them aligned.
            cells += (f'<td class="num c-sep" data-group="{BODIES[b]}" data-label="Nº de contratos">'
                      f"{thousands(len(part))}</td>"
                      f'<td class="num c-sep c-end" data-group="" data-label="Importe con IVA">'
                      f'{eur(total_amount(part, "importe_con_iva"))}</td>')
        lines.append(f'<tr><th class="c-full">{label(y)}</th>{cells}</tr>')
    groups = "".join(f'<th colspan="2" class="group">{BODIES[b]}</th>' for b in bodies)
    subs = '<th class="num">Nº de contratos</th><th class="num">Importe con IVA</th>' * len(bodies)
    return (f'<div class="table-scroll"><table class="cards"><thead><tr><th rowspan="2">Año</th>{groups}</tr>'
            f'<tr>{subs}</tr></thead><tbody>{"".join(lines)}</tbody></table></div>')


def sort_cell(key, html: str, num: bool = False, cls: str = "", label: str = "") -> str:
    """A cell that sorts by `key` (a number or an ISO date); None sorts last in both directions."""
    value = "" if key is None else str(key)
    classes = " ".join(c for c in ("num" if num else "", cls) if c)
    return (f'<td{f' class="{classes}"' if classes else ""}{f' data-label="{label}"' if label else ""} '
            f'data-value="{e(value)}">{html}</td>')


def filter_box(table_id: str, singular: str, plural: str, placeholder: str, kinds: list[str] = ()) -> str:
    select = ""
    if kinds:
        options = "".join(f'<option value="{e(k)}">{e(k)}</option>' for k in kinds)
        select = (f'<div><label for="{table_id}-tipo">Tipo</label><select id="{table_id}-tipo">'
                  f'<option value="">Todos los tipos</option>{options}</select></div>')
    return (f'<div class="list-filter" data-filter-for="{table_id}" data-singular="{singular}" '
            f'data-plural="{plural}" hidden><div><label for="{table_id}-texto">Buscar</label>'
            f'<input type="search" id="{table_id}-texto" autocomplete="off" placeholder="{e(placeholder)}"></div>'
            f'{select}<p class="counter" aria-live="polite"></p></div>')


def contract_link(r: dict) -> str:
    title = e(r.get("titulo") or "Sin título")
    return f'<a href="{e(r["url"])}" target="_blank" rel="noopener">{title}</a>' if r.get("url") else title


def years_label(years: list[int]) -> str:
    span = str(years[0]) if len(years) == 1 else f"{years[0]}–\u2060{years[-1]}"  # word joiner: keep the span on one line
    return f'{span}<span class="meta">{count(len(years), "año", "años")}</span>'


def month_label(w: dict) -> str:
    y, m = w["mes_max"].split("-")
    return f'{w["max_mes"]}<span class="meta">{MONTHS[int(m) - 1]} de {y}</span>'


def dates(dates: list[str]) -> str:
    items = "".join(f"<li>{date_text(d)}</li>" for d in dates)
    return (f'{date_text(dates[0])} – {date_text(dates[-1])}<details class="dates"><summary>Las '
            f"{len(dates)} fechas</summary><ul>{items}</ul></details>")
