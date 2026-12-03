"""Internal review section: names and NIFs as the Plataforma publishes them. Never published (see publish.py)."""
from collections import defaultdict
from datetime import date

from actas.contract_stats import (OTHER_LIMIT, WORKS_LIMIT, over_threshold, repeated, resolve_keys, row_key,
                                  total_amount, winners)
from actas.web.fmt import date_with_year, e, eur, eur_short, plain, rel, slug, thousands
from actas.web.pages.contract_parts import (BODIES, amount, contract_link, count, date_text, dates, filter_box,
                                            month_label, table, years_label)
from actas.web.template import full_title, mailto, version
from actas.web.texts import EMAIL, NOTICE, SITE_NAME, TOWN, UNOFFICIAL

ROOT = "interno/contratos-menores/"
KINDS = {"adjudicatarios": "Adjudicatarios", "repetidos": "Repetidos"}
FOOTER = ("Datos: Plataforma de Contratación del Sector Público (datos abiertos de contratos menores). "
          "Página interna de revisión, no se publica.")


class _Data:
    def __init__(self, rows: list[dict]) -> None:
        self.rows = rows
        by_body = {b: [r for r in rows if b == "todos" or r["organo"] == b] for b in BODIES}
        self.by_body = {b: rs for b, rs in by_body.items() if rs}
        self.years = {b: sorted({r["anio"] for r in rs}, reverse=True) for b, rs in self.by_body.items()}
        self.slugs: dict[str, str] = {}
        taken: set[str] = set()
        for key in sorted({row_key(r) for r in rows if row_key(r)}):
            base = s = slug(key)
            n = 1
            while s in taken:
                n += 1
                s = f"{base}-{n}"
            taken.add(s)
            self.slugs[key] = s


def _body(b: str) -> str:
    return f"{ROOT}{b}/"


def _year(b: str, y: int) -> str:
    return f"{ROOT}{b}/{y}/"


def _winner(s: str) -> str:
    return f"{ROOT}adjudicatario/{s}/"


def _target(data: _Data, b: str, kind) -> str:
    if isinstance(kind, int):
        return _year(b, kind) if kind in data.years[b] else _body(b)
    return f"{ROOT}{b}/{kind}/" if kind in KINDS else _body(b)


def _nav(path: str, data: _Data, body: str | None, kind) -> str:
    def a(dst: str) -> str:
        return e(rel(path, dst))

    def current(on: bool) -> str:
        return ' aria-current="page"' if on else ""

    bodies = "".join(f'<li><a href="{a(_target(data, b, kind))}"{current(b == body)}>{label}</a></li>'
                     for b, label in BODIES.items() if b in data.by_body)
    base = body or "todos"
    second = [(str(y), _year(base, y), kind == y) for y in data.years.get(base, [])]
    second += [(label, f"{ROOT}{base}/{k}/", kind == k) for k, label in KINDS.items() if base in data.by_body]
    links = "".join(f'<li><a href="{a(dst)}"{current(on)}>{label}</a></li>' for label, dst, on in second)
    return (f'<nav class="menu" aria-label="Órgano"><ul>{bodies}</ul></nav>'
            f'<nav class="years" aria-label="Año y listas"><ul>{links}</ul></nav>')


def _page(path: str, title: str, content: str, nav: str) -> str:
    def a(dst: str) -> str:
        return e(rel(path, dst))

    notice = e(NOTICE).replace(EMAIL, f'<a href="{mailto()}">{EMAIL}</a>')
    return f"""<!doctype html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow">
<title>{e(full_title(title))}</title>
<link rel="icon" href="data:,">
<link rel="stylesheet" href="{a("static/style.css")}?v={version("style.css")}">
</head>
<body>
<a class="skip-link" href="#contenido">Saltar al contenido</a>
<div class="notice" role="note"><p>{notice}</p><button type="button" class="close-notice" hidden aria-label="Cerrar el aviso">×</button></div>
<header class="masthead">
<a class="brand" href="{a(ROOT)}"><span class="t">{SITE_NAME}</span><span class="s">{TOWN} · Contratos menores</span></a>
</header>
{nav}
<main id="contenido" tabindex="-1">
<p class="breadcrumb"><a href="{a("")}">← Volver a la web</a></p>
{content}
</main>
<footer class="site-footer">
<p>{FOOTER}</p>
<p>{UNOFFICIAL}</p>
</footer>
<a class="to-top" href="#" hidden><svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true" focusable="false"><path d="M12 19V5M5 12l7-7 7 7" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/></svg><span class="visually-hidden">Ir arriba del todo</span></a>
<script src="{a("static/filters.js")}?v={version("filters.js")}" defer></script>
</body>
</html>
"""


def _winner_cell(path: str, data: _Data, r: dict, name_key: str = "adjudicatario") -> str:
    key = row_key(r)
    if not key:
        return "—"
    name = e(r.get(name_key) or r.get("nif") or "—")
    link = f'<a href="{e(rel(path, _winner(data.slugs[key])))}">{name}</a>' if key in data.slugs else name
    return link + (f'<span class="meta">{e(r["nif"])}</span>' if r.get("nif") else "")


def _overview(data: _Data) -> str:
    path = ROOT
    if not data.rows:
        return '<h1>Contratos menores</h1><p class="note">No hay contratos.</p>'
    days = sorted(r["fecha"] for r in data.rows)
    lede = ('<p class="lede">Un contrato menor se adjudica directamente y tiene un máximo de '
            f"{thousands(OTHER_LIMIT)} € sin IVA en servicios y suministros y {thousands(WORKS_LIMIT)} € en obras. "
            "Contratos menores de la Alcaldía y de la Junta de Gobierno desde el "
            f"{date_with_year(date.fromisoformat(days[0]))} hasta el "
            f"{date_with_year(date.fromisoformat(days[-1]))}.</p>")
    lines = []
    for y in data.years["todos"]:
        cells = ""
        for b in ("alcaldia", "junta-de-gobierno"):
            rs = [r for r in data.by_body.get(b, []) if r["anio"] == y]
            cells += f'<td class="num">{thousands(len(rs))}</td><td class="num">{eur(total_amount(rs))}</td>'
        total = total_amount([r for r in data.rows if r["anio"] == y])
        lines.append(f'<tr><th><a href="{e(rel(path, _year("todos", y)))}">{y}</a></th>{cells}'
                     f'<td class="num">{eur(total)}</td></tr>')
    head = ["Año", "#Alcaldía nº", "#Alcaldía importe", "#Junta de Gobierno nº", "#Junta de Gobierno importe",
            "#Total importe"]
    return (f"<h1>Contratos menores</h1>{lede}<h2>Cada año</h2>{table(head, ''.join(lines))}"
            '<p class="hint">Importes sin IVA.</p>')


def _body_index(data: _Data, b: str) -> str:
    path = _body(b)
    lines = []
    for y in data.years[b]:
        rs = [r for r in data.by_body[b] if r["anio"] == y]
        distinct = len({row_key(r) for r in rs if row_key(r)})
        lines.append(f'<tr><th><a href="{e(rel(path, _year(b, y)))}">{y}</a></th>'
                     f'<td class="num">{thousands(len(rs))}</td><td class="num">{eur(total_amount(rs))}</td>'
                     f'<td class="num">{thousands(distinct)}</td></tr>')
    more = "".join(f'<p class="more"><a href="{e(rel(path, f"{ROOT}{b}/{k}/"))}">{label}</a></p>'
                   for k, label in KINDS.items())
    return (f"<h1>Contratos menores: {BODIES[b]}</h1>"
            + table(["Año", "#Contratos", "#Importe sin IVA", "#Adjudicatarios distintos"], "".join(lines)) + more)


def _listing(data: _Data, b: str, y: int) -> str:
    path = _year(b, y)
    rs = sorted((r for r in data.by_body[b] if r["anio"] == y), key=lambda r: (r["fecha"], r["id"]), reverse=True)
    everyone = b == "todos"
    lines = []
    for r in rs:
        text = plain(" · ".join(r.get(k) or "" for k in ("titulo", "adjudicatario", "nif", "expediente")))
        meta = " · ".join(e(x) for x in (r.get("expediente"), r.get("tipo")) if x)
        lines.append(f'<tr data-text="{e(text)}" data-type="{e(r["tipo"])}"><td>{date_text(r["fecha"])}</td>'
                     f'<td>{contract_link(r)}<span class="meta">{meta}</span></td>'
                     + (f'<td>{BODIES[r["organo"]]}</td>' if everyone else "")
                     + f'<td>{_winner_cell(path, data, r)}</td>'
                     f'<td class="num">{amount(r["importe_sin_iva"])}</td></tr>')
    head = ["Fecha", "Contrato"] + (["Órgano"] if everyone else []) + ["Adjudicatario", "#Importe sin IVA"]
    who = "" if everyone else f" de {BODIES[b]}"
    return (f"<h1>Contratos menores{who} en {y}</h1>"
            f'<p class="lede">{count(len(rs), "contrato", "contratos")}, {eur_short(total_amount(rs))} sin IVA.</p>'
            + filter_box("contratos", "contrato", "contratos", "Título, adjudicatario, NIF o expediente",
                      sorted({r["tipo"] for r in rs}))
            + table(head, "".join(lines), "contratos", 50)
            + '<p class="hint">Del más reciente al más antiguo. El título enlaza con la ficha de la Plataforma de '
              'Contratación.</p>')


def _winners(data: _Data, b: str) -> str:
    path = f"{ROOT}{b}/adjudicatarios/"
    ws = winners(data.by_body[b])
    lines = "".join(
        f'<tr data-text="{e(plain((w["nombre"] or "") + " · " + (w["nif"] or "")))}">'
        f'<td>{_winner_cell(path, data, w, "nombre")}</td><td class="num">{thousands(w["contratos"])}</td>'
        f'<td class="num">{eur(w["total"])}</td><td>{years_label(w["anios"])}</td>'
        f'<td>{date_text(w["primera"])}</td><td>{date_text(w["ultima"])}</td>'
        f'<td class="num">{w["dias_mediana"] if w["dias_mediana"] is not None else "—"}</td>'
        f'<td>{month_label(w)}</td></tr>' for w in ws)
    head = ["Adjudicatario", "#Contratos", "#Importe sin IVA", "Años", "Primero", "Último",
            "#Días entre contratos", "Máximo en un mes"]
    who = "" if b == "todos" else f" de {BODIES[b]}"
    return (f"<h1>Adjudicatarios de contratos menores{who}</h1>"
            f'<p class="lede">{count(len(ws), "adjudicatario", "adjudicatarios")}, de más a menos contratos.</p>'
            + filter_box("adjudicatarios", "adjudicatario", "adjudicatarios", "Nombre o NIF")
            + table(head, lines, "adjudicatarios", 50)
            + '<p class="hint">Días entre contratos: la mediana de los días que pasan entre un contrato y el '
              'siguiente. Máximo en un mes: el mes con más contratos.</p>')


def _repeated(data: _Data, b: str) -> str:
    path = f"{ROOT}{b}/repetidos/"
    rs = data.by_body[b]
    groups = repeated(rs)
    lines = "".join(
        f'<tr><td>{_winner_cell(path, data, g, "nombre")}</td>'
        f'<td>{e(g["ejemplo"])}<span class="meta">'
        f'{"título parecido" if g["criterio"] == "titulo" else "mismo código CPV " + e(g["objeto"])}</span></td>'
        f'<td class="num">{thousands(g["contratos"])}</td><td class="num">{eur(g["total"])}</td>'
        f'<td>{dates(g["fechas"])}</td></tr>' for g in groups)
    over = over_threshold(rs)
    sums = "".join(
        f'<tr><td>{_winner_cell(path, data, o, "nombre")}</td><td>{o["anio"]}</td><td>{e(o["tipo"])}</td>'
        f'<td class="num">{thousands(o["contratos"])}</td><td class="num">{eur(o["total"])}</td>'
        f'<td class="num">{eur(o["limite"])}</td></tr>' for o in over)
    none = '<p class="note">Ninguno.</p>'
    who = "" if b == "todos" else f" de {BODIES[b]}"
    return (f"<h1>Contratos menores repetidos{who}</h1>"
            "<h2>Mismo adjudicatario, mismo encargo</h2>"
            '<p class="hint">Tres o más contratos de un mismo adjudicatario con un título parecido (sin fechas ni '
            'números) o con el mismo código CPV.</p>'
            + (table(["Adjudicatario", "Encargo", "#Contratos", "#Importe sin IVA", "Fechas"], lines, page_size=50)
               if groups else none)
            + "<h2>Suma anual por encima del máximo de un contrato menor</h2>"
            f'<p class="hint">Cada contrato menor tiene un máximo de {thousands(OTHER_LIMIT)} € sin IVA '
            f'({thousands(WORKS_LIMIT)} € en obras). Esta tabla suma, por año, los contratos de un mismo '
            'adjudicatario y tipo.</p>'
            + (table(["Adjudicatario", "Año", "Tipo", "#Contratos", "#Suma sin IVA", "#Máximo de un contrato"],
                      sums, page_size=50) if over else none)
            + f'<p class="hint">El máximo de {thousands(OTHER_LIMIT)} € se aplica a todos los tipos que no son obras '
              '(también «Privado» y «Otros»).</p>')


def _winner_page(data: _Data, w: dict, rs: list[dict]) -> str:
    rs = sorted(rs, key=lambda r: (r["fecha"], r["id"]))
    gap = (f" Mediana de días entre un contrato y el siguiente: {w['dias_mediana']}."
           if w["dias_mediana"] is not None else "")
    lede = (f'<p class="lede">{count(w["contratos"], "contrato menor", "contratos menores")}, '
            f'{eur_short(w["total"])} sin IVA, entre el {date_text(w["primera"])} y el {date_text(w["ultima"])}.{gap}</p>')
    by_year = defaultdict(list)
    for r in rs:
        by_year[r["anio"]].append(r)
    years = ""
    for y in sorted(by_year, reverse=True):
        years += f"<tr><th>{y}</th>"
        for b in ("alcaldia", "junta-de-gobierno"):
            mine = [r for r in by_year[y] if r["organo"] == b]
            years += f'<td class="num">{thousands(len(mine))}</td><td class="num">{eur(total_amount(mine))}</td>'
        years += "</tr>"
    lines, previous = [], None
    for r in rs:
        day = date.fromisoformat(r["fecha"])
        since = str((day - previous).days) if previous else "—"
        previous = day
        lines.append(f'<tr><td>{date_text(r["fecha"])}</td><td>{BODIES[r["organo"]]}</td><td>{contract_link(r)}</td>'
                     f'<td>{e(r["tipo"])}</td><td class="num">{amount(r["importe_sin_iva"])}</td>'
                     f'<td class="num">{since}</td></tr>')
    lines.reverse()
    nif = f'<p class="summary-line">NIF {e(w["nif"])}</p>' if w.get("nif") else ""
    return (f"<h1>{e(w['nombre'] or w['nif'])}</h1>{nif}{lede}<h2>Cada año</h2>"
            + table(["Año", "#Alcaldía nº", "#Alcaldía importe", "#Junta de Gobierno nº",
                      "#Junta de Gobierno importe"], years)
            + "<h2>Todos sus contratos</h2>"
            + table(["Fecha", "Órgano", "Contrato", "Tipo", "#Importe sin IVA", "#Días desde el anterior"],
                     "".join(lines), page_size=50)
            + '<p class="hint">Del más reciente al más antiguo.</p>')


def generate(rows: list[dict]) -> list[tuple[str, str]]:
    # Before splitting by body, so that a person has one page whichever body awarded each contract.
    rows = resolve_keys(rows)
    data = _Data(rows)
    out = []

    def add(path: str, title: str, content: str, body: str | None, kind) -> None:
        out.append((path, _page(path, title, content, _nav(path, data, body, kind))))

    add(ROOT, "Contratos menores", _overview(data), None, None)
    for b, label in BODIES.items():
        if b not in data.by_body:
            continue
        add(_body(b), f"Contratos menores: {label}", _body_index(data, b), b, None)
        for y in data.years[b]:
            add(_year(b, y), f"Contratos menores: {label}, {y}", _listing(data, b, y), b, y)
        add(f"{ROOT}{b}/adjudicatarios/", f"Adjudicatarios: {label}", _winners(data, b), b, "adjudicatarios")
        add(f"{ROOT}{b}/repetidos/", f"Repetidos: {label}", _repeated(data, b), b, "repetidos")
    groups = defaultdict(list)
    for r in rows:
        if row_key(r):
            groups[row_key(r)].append(r)
    for w in winners(rows):
        add(_winner(data.slugs[w["clave"]]), w["nombre"] or w["nif"], _winner_page(data, w, groups[w["clave"]]),
            None, None)
    return out
