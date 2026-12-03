import html
import json
import re
from dataclasses import dataclass, field, replace
from datetime import date
from pathlib import Path

FILENAME = "presupuesto.json"
NOTES = "presupuesto_avisos.json"
REVISION = "presupuesto_revision.json"
VIEWS = {"programas": "politics", "gastos": "expense", "ingresos": "income"}

# Chapters of the Spanish local budget structure (Orden EHA/3565/2008), with what each one pays or brings in.
EXPENSE_CHAPTERS = {
    "1": ("Personal", "sueldos y cotizaciones de la plantilla municipal"),
    "2": ("Compras y servicios", "luz, agua, limpieza, mantenimiento, actividades y contratos de servicios"),
    "3": ("Intereses de la deuda", "intereses y gastos de los préstamos"),
    "4": ("Transferencias corrientes", "subvenciones y aportaciones a asociaciones, familias, empresas y otras "
                                       "administraciones"),
    "5": ("Fondo de contingencia", "reserva para imprevistos"),
    "6": ("Inversiones", "obras, edificios, vehículos y equipos"),
    "7": ("Transferencias de capital", "dinero para que otros hagan obras o inversiones"),
    "8": ("Activos financieros", "préstamos y anticipos que da el Ayuntamiento"),
    "9": ("Devolución de préstamos", "lo que se amortiza de la deuda"),
}
INCOME_CHAPTERS = {
    "1": ("Impuestos directos", "IBI, vehículos, actividades económicas y plusvalía"),
    "2": ("Impuestos indirectos", "sobre todo el impuesto de construcciones y obras"),
    "3": ("Tasas, precios públicos y otros", "basura, licencias, entradas, multas, intereses de demora…"),
    "4": ("Transferencias corrientes", "dinero del Estado y de la Comunidad Autónoma para el gasto corriente"),
    "5": ("Ingresos patrimoniales", "intereses, alquileres y concesiones"),
    "6": ("Venta de bienes", "venta de terrenos y edificios"),
    "7": ("Transferencias de capital", "subvenciones para obras e inversiones"),
    "8": ("Activos financieros", "devolución de préstamos que dio el Ayuntamiento"),
    "9": ("Préstamos recibidos", "deuda nueva"),
}


@dataclass(frozen=True)
class Line:
    code: str
    name: str
    planned: float
    executed: float


@dataclass(frozen=True)
class YearBudget:
    """planned: initial credits; executed: net recognised obligations (expense) or rights (income) up to `until`."""
    year: int
    until: date
    population: int
    programs: list[Line]
    expense: list[Line]
    income: list[Line]
    note: str = ""
    # From presupuesto_revision.json: official initial credits by chapter, when the portal has others.
    planned_expense: dict[str, float] = field(default_factory=dict)
    planned_income: dict[str, float] = field(default_factory=dict)
    source: str = ""

    @property
    def complete(self) -> bool:
        return self.until == date(self.year, 12, 31)

    @property
    def programs_executed(self) -> bool:
        return any(x.executed for x in self.programs)

    @property
    def expense_chapters(self) -> list[Line]:
        return _chapters(self.expense, EXPENSE_CHAPTERS, self.planned_expense)

    @property
    def income_chapters(self) -> list[Line]:
        return _chapters(self.income, INCOME_CHAPTERS, self.planned_income)

    @property
    def planned(self) -> float:
        return sum(x.planned for x in self.expense_chapters)

    @property
    def executed(self) -> float:
        return sum(x.executed for x in self.expense)

    @property
    def income_planned(self) -> float:
        return sum(x.planned for x in self.income_chapters)

    @property
    def income_executed(self) -> float:
        return sum(x.executed for x in self.income)


def _chapters(lines: list[Line], names: dict[str, tuple[str, str]], planned: dict[str, float]) -> list[Line]:
    out: dict[str, list[float]] = {}
    for x in lines:
        acc = out.setdefault(x.code[0], [0.0, 0.0])
        acc[0] += x.planned
        acc[1] += x.executed
    if planned:
        for c in out:
            out[c][0] = 0.0
        for c, eur in planned.items():
            out.setdefault(c, [0.0, 0.0])[0] = float(eur)
    return [Line(c, names.get(c, (f"Capítulo {c}", ""))[0], round(p, 2), round(e, 2)) for c, (p, e) in sorted(out.items())]


def chapter_hint(code: str, income: bool = False) -> str:
    return (INCOME_CHAPTERS if income else EXPENSE_CHAPTERS).get(code, ("", ""))[1]


def table_url(base: str, year: int, view: str) -> str:
    return (f"{base}politicas/getDataTable.jsp?yyyy={year}&level=2&trimloc={view}&sFilter=&origin=politicas"
            f"&lang=ES&iDisplayLength=300&iDisplayStart=0")


def _name(cell: str) -> str:
    text = html.unescape(re.sub(r"<[^>]+>", "", cell)).strip()
    return re.sub(r"^\d+\.\s*", "", text)


def parse_table(payload: dict) -> tuple[list[dict], int | None]:
    data = payload.get("data") or []
    rows = [{"codigo": r[0].lstrip("GI"), "nombre": _name(r[2]), "previsto_eur": round(float(r[6]), 2),
             "ejecutado_eur": round(float(r[7]), 2)} for r in data]
    return sorted(rows, key=lambda x: x["codigo"]), int(data[0][9]) if data else None


def _until(payload: dict, year: int) -> date:
    return date(year, int(payload["monthData"]), int(payload["dayData"]))


def fetch(fetcher, base: str, years: list[int]) -> dict:
    out = {}
    for y in years:
        tables = {key: fetcher.get_json(table_url(base, y, view)) for key, view in VIEWS.items()}
        if not tables["gastos"].get("data"):
            continue
        entry = {"datos_hasta": _until(tables["gastos"], y).isoformat()}
        for key, payload in tables.items():
            rows, population = parse_table(payload)
            entry[key] = rows
            if population:
                entry["habitantes"] = population
        out[str(y)] = entry
    return out


def mismatches(years: dict) -> list[str]:
    """Years whose totals by spending policy and by chapter differ: the portal gives two versions of the same budget."""
    out = []
    for y, d in sorted(years.items()):
        for key, what in (("previsto_eur", "presupuestado"), ("ejecutado_eur", "gastado")):
            by_policy = sum(r[key] for r in d.get("programas", []))
            by_chapter = sum(r[key] for r in d.get("gastos", []))
            if key == "ejecutado_eur" and not by_policy:
                continue  # spending by policy not published yet
            if abs(by_policy - by_chapter) > 1:
                out.append(f"{y}: lo {what} suma {by_policy:,.2f} € por políticas y {by_chapter:,.2f} € por capítulos")
    return out


def revision_status(root: Path, years: dict) -> list[str]:
    out = []
    for y, r in sorted(_read(root / REVISION).items()):
        if y.startswith("_"):
            continue
        out.extend(check_revision(y, r))
        portal = sum(x["previsto_eur"] for x in years.get(y, {}).get("gastos", []))
        if r.get("total_eur") and abs(portal - r["total_eur"]) <= 0.005:
            out.append(f"{y}: el portal ya tiene el presupuesto de {r['total_eur']:,.2f} €; la revisión de {y} sobra")
    return out


def save(path: Path, base: str, years: dict, today: date) -> None:
    data = {"_nota": f"Presupuesto inicial y ejecución de cada año, de {base} (los datos que el Ayuntamiento "
                     "enlaza en su página de presupuestos). previsto_eur: créditos iniciales; ejecutado_eur: "
                     "obligaciones reconocidas netas (gastos) o derechos reconocidos netos (ingresos) hasta "
                     "datos_hasta. Se regenera con «uv run actas presupuesto».",
            "fuente": base, "descargado": today.isoformat(), "años": years}
    text = json.dumps(data, ensure_ascii=False, indent=1)
    # One budget line per row keeps the file short and its diffs readable.
    text = re.sub(r"\{\n\s+(\"codigo\".*?)\n\s+\}", lambda m: "{" + re.sub(r"\n\s+", " ", m.group(1)) + "}", text,
                  flags=re.S)
    path.write_text(text + "\n", encoding="utf-8")


def _lines(rows: list[dict]) -> list[Line]:
    return [Line(r["codigo"], r["nombre"], float(r["previsto_eur"]), float(r["ejecutado_eur"])) for r in rows]


def _read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def check_revision(year: str, r: dict) -> list[str]:
    """The figures copied by hand from an official document must add up to its total."""
    total = r.get("total_eur")
    problems = []
    for key in ("gastos_capitulos", "ingresos_capitulos", "programas"):
        values = r.get(key) or {}
        if values and abs(sum(values.values()) - (total or 0)) > 0.005:
            problems.append(f"{year} {key}: suma {sum(values.values()):,.2f} € y el total es {total or 0:,.2f} €")
    return problems


def _revise(b: YearBudget, r: dict) -> YearBudget:
    if problems := check_revision(str(b.year), r):
        raise ValueError(f"{REVISION}: " + "; ".join(problems))
    programs = b.programs
    if r.get("programas"):
        known = {x.code for x in programs}
        if unknown := sorted(set(r["programas"]) - known):
            raise ValueError(f"{REVISION}: {b.year} tiene políticas de gasto que el portal no tiene: {', '.join(unknown)}")
        programs = [replace(x, planned=float(r["programas"].get(x.code, 0))) for x in programs]
    return replace(b, programs=programs, planned_expense=dict(r.get("gastos_capitulos") or {}),
                   planned_income=dict(r.get("ingresos_capitulos") or {}), source=r.get("fuente") or "")


def load(root: Path) -> dict[int, YearBudget]:
    data = _read(root / FILENAME)
    if not data:
        return {}
    notes, revision = _read(root / NOTES), _read(root / REVISION)
    out = {}
    revision = {y: r for y, r in revision.items() if not y.startswith("_")}
    for y, d in sorted(data["años"].items()):
        b = YearBudget(year=int(y), until=date.fromisoformat(d["datos_hasta"]),
                       population=int(d.get("habitantes") or 0), programs=_lines(d.get("programas", [])),
                       expense=_lines(d.get("gastos", [])), income=_lines(d.get("ingresos", [])),
                       note=notes.get(y, ""))
        out[int(y)] = _revise(b, revision[y]) if y in revision else b
    return out
