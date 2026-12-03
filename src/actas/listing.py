"""What every reader of a council's minutes pages shares, and how the one in municipio.json is loaded.

A reader is a module with `parse_listing(page_html, base_url, kind) -> list[MinutesLink]`. It may also have
`session_from_filename(filename) -> (date, number)`, for the name the server gives the PDF on download, and
`looks_like_call(filename) -> bool`, to warn when a page links the call to a meeting instead of its minutes.
"""
import importlib
from dataclasses import dataclass
from datetime import date
from types import ModuleType

MONTHS = {m: i for i, m in enumerate(
    ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre",
     "octubre", "noviembre", "diciembre"], 1)}
MONTHS["setiembre"] = 9


@dataclass(frozen=True)
class MinutesLink:
    kind: str
    url: str
    date: str | None
    number: int | None
    title: str


def iso(y: str, m: int | str, d: str) -> str | None:
    year = int(y)
    if year < 100:
        year += 2000
    try:
        return date(year, int(m), int(d)).isoformat()
    except ValueError:
        return None


def listing_urls(cfg: dict, last_year: int) -> list[tuple[str, str]]:
    urls = []
    for year in range(int(cfg["first_year"]), last_year + 1):
        for kind, key in (("jgl_minutes", "jgl_year_url"), ("plenary_minutes", "plenary_year_url")):
            if cfg.get(key):
                urls.append((kind, cfg[key].format(year=year)))
    # A page without {año} has every year: it is read once.
    return list(dict.fromkeys(urls))


def reader(name: str) -> ModuleType:
    if not name:
        raise SystemExit("Falta «actas_por_año.lector» en analisis/municipio.json: «generico» sirve para empezar "
                         "(lee los PDF enlazados y saca la fecha y el número de su texto o su nombre).")
    module = importlib.import_module(name if "." in name else f"actas.readers.{name}")
    if not callable(getattr(module, "parse_listing", None)):
        raise SystemExit(f"El lector «{name}» no tiene parse_listing(page_html, base_url, kind)")
    return module


def session_from_filename(module: ModuleType, filename: str) -> tuple[str | None, int | None]:
    read = getattr(module, "session_from_filename", None)
    return read(filename) if read else (None, None)


def looks_like_call(module: ModuleType, filename: str) -> bool:
    check = getattr(module, "looks_like_call", None)
    return bool(check and check(filename))
