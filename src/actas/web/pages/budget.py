from actas import budget as bd
from actas import municipality
from actas.web import routes
from actas.web.fmt import date_with_year, e, eur_short, eur_whole, rel
from actas.web.texts import INFO_PATH
from actas.web.template import FLAG, page

CHANGES_NOTE = ("Durante el año el presupuesto se modifica (por ejemplo, para gastar el dinero que sobró el año anterior "
                "o una subvención que llega), así que lo gastado puede ser más que lo presupuestado.")
SPENT_NOTE = "Gastado: los gastos ya hechos que el Ayuntamiento tiene que pagar (obligaciones reconocidas)."
RECOGNISED_NOTE = ("Reconocido: lo que el Ayuntamiento tiene derecho a cobrar ese año (derechos reconocidos), aunque "
                   "todavía no lo haya cobrado.")


def title(year: int) -> str:
    return f"El presupuesto de {year}"


def _until(b: bd.YearBudget) -> str:
    return "al cerrar el año" if b.complete else f"hasta el {date_with_year(b.until)}"


def _table(lines: list[bd.Line], first: str, planned: str, executed: str | None, show_diff: bool,
           hints: dict[str, str] | None = None) -> str:
    head = f'<th class="name">{first}</th><th class="num p">{planned}</th>'
    if executed:
        head += f'<th class="num x">{executed}</th>'
        if show_diff:
            head += '<th class="num diff">Diferencia</th>'
    rows = []
    for x in lines:
        hint = (hints or {}).get(x.code)
        name = e(x.name) + (f'<span class="meta">{e(hint)}</span>' if hint else "")
        cells = f'<td class="name">{name}</td><td class="num p">{eur_whole(x.planned)}</td>'
        if executed:
            cells += f'<td class="num x">{eur_whole(x.executed)}</td>'
            if show_diff:
                diff = x.executed - x.planned
                cells += f'<td class="num diff">{"+" if diff > 0 else ""}{eur_whole(diff)}</td>'
        rows.append(f"<tr>{cells}</tr>")
    kind = "budget" if executed else "budget single"
    return (f'<div class="table-scroll"><table class="{kind}"><thead><tr>{head}</tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table></div>')


def _years_table(path: str, budgets: dict[int, bd.YearBudget], linked: set[int], current: int) -> str:
    rows = []
    notes = "".join(f'<p class="hint flag-note">* {y}: {"está explicado en el aviso de arriba." if y == current else e(b.note)}</p>'
                    for y, b in sorted(budgets.items(), reverse=True) if b.note)
    for y, b in sorted(budgets.items(), reverse=True):
        year = f'<a href="{e(rel(path, routes.budget(y)))}">{y}</a>' if y in linked else str(y)
        year += FLAG if b.note else ""
        if not b.complete:
            year += f'<span class="meta">hasta {b.until.day:02}/{b.until.month:02}</span>'
        rows.append(f'<tr><td>{year}</td><td class="num">{eur_short(b.planned)}</td>'
                    f'<td class="num">{eur_short(b.executed)}</td><td class="num">{eur_short(b.income_executed)}</td></tr>')
    return ('<div class="table-scroll"><table class="budget-years"><thead><tr><th>Año</th><th class="num">Presu&shy;puestado</th>'
            '<th class="num">Gastado</th><th class="num">Ingresos</th></tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table></div>' + notes)


def content(site, budgets: dict[int, bd.YearBudget]) -> str:
    b = budgets[site.year]
    path = routes.budget(site.year)
    m = municipality.load()
    per_person = f" ({eur_whole(b.planned / b.population)} por habitante)" if b.population else ""
    spent = (f"Al cerrar el año se habían gastado <b>{eur_short(b.executed)}</b>." if b.complete else
             f"Hasta el {date_with_year(b.until)} se habían gastado <b>{eur_short(b.executed)}</b>.")
    t = site.totals
    named = t["companies"] + t["associations"] + t["pending"]
    programs = sorted(b.programs, key=lambda x: (x.executed if b.programs_executed else x.planned), reverse=True)
    programs_note = ("" if b.programs_executed else
                     f'<p class="hint">Lo gastado por políticas de {site.year} todavía no está publicado.</p>')
    official = (f' Los documentos oficiales (presupuesto, liquidación y ejecución trimestral, en PDF) están en la '
                f'<a href="{e(m.budget_page_url)}">página de presupuestos del Ayuntamiento</a>.'
                if m.budget_page_url else "")
    source = (f'<a href="{e(m.budget_data_url)}">{e(m.budget_data_url.split("//")[-1].rstrip("/"))}</a>'
              if m.budget_data_url else "el portal de presupuestos del Ayuntamiento")
    revised = (f' Lo presupuestado de {site.year} sale del <a href="{e(b.source)}">documento oficial</a>, porque el '
               f'portal tiene otras cifras.' if b.source else "")
    diff = b.complete
    return f"""<h1>{title(site.year)}</h1>
<p class="lede">El presupuesto de {site.year} preveía gastar <b>{eur_short(b.planned)}</b>{FLAG if b.note else ""}{per_person}. {spent}</p>
{f'<div class="callout"><p>* {e(b.note)}</p></div>' if b.note else ""}
<p class="hint">{CHANGES_NOTE} {SPENT_NOTE}</p>
<h2>Lo que se decide en las actas</h2>
<p>En las actas de {site.year} hay <b>{eur_short(named)}</b> comprometidos con empresas, asociaciones e instituciones
con nombre. <a href="{e(rel(path, routes.money(site.year)))}">Quién recibe ese dinero →</a></p>
<p class="hint">No es una parte del presupuesto: un contrato adjudicado un año puede pagarse en varios, y una parte del
gasto, como las nóminas o la deuda, no sale en las actas con nombre y cantidad.</p>
<h2>En qué se gasta</h2>
<p class="note">Por políticas de gasto, ordenadas de más a menos {"gastado" if b.programs_executed else "presupuestado"}.</p>
{_table(programs, "Política", "Presupuestado", "Gastado" if b.programs_executed else None, diff)}
{programs_note}
<h2>Por tipo de gasto</h2>
<p class="note">Gastado {_until(b)}.</p>
{_table(b.expense_chapters, "Capítulo", "Presupuestado", "Gastado", diff,
        {c: bd.chapter_hint(c) for c in bd.EXPENSE_CHAPTERS})}
<h2>De dónde sale el dinero</h2>
<p class="lede">Se preveía ingresar <b>{eur_short(b.income_planned)}</b>. {"Al cerrar el año" if b.complete else "Hasta el " + date_with_year(b.until)} el Ayuntamiento tenía reconocidos <b>{eur_short(b.income_executed)}</b>.</p>
<p class="note">Reconocido {_until(b)}.</p>
{_table(b.income_chapters, "Capítulo", "Previsto", "Reconocido", diff,
        {c: bd.chapter_hint(c, income=True) for c in bd.INCOME_CHAPTERS})}
<p class="hint">{RECOGNISED_NOTE}</p>
<h2>Año a año</h2>
{_years_table(path, budgets, {y for y in site.years if y in budgets}, site.year)}
<p class="hint">Fuente: {source}, el portal de datos de presupuesto que enlaza el Ayuntamiento.
Presupuestado: lo aprobado al empezar el año.{revised}{official}
<a href="{e(rel(path, INFO_PATH))}#glosario">Qué significa cada palabra</a>.</p>"""


def generate(site, budgets: dict[int, bd.YearBudget]) -> list[tuple[str, str]]:
    if site.year not in budgets:
        return []
    path = routes.budget(site.year)
    return [(path, page(path, title(site.year), content(site, budgets), site, "money"))]
