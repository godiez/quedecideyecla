import json
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from functools import cache
from pathlib import Path
from urllib.parse import urlparse

PATH = Path(__file__).resolve().parents[2] / "analisis" / "municipio.json"
_COLOR = re.compile(r"#[0-9a-fA-F]{6}")
_SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
_READER = re.compile(r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*")


@dataclass(frozen=True)
class Municipality:
    name: str
    council_url: str
    jgl_year_url: str
    plenary_year_url: str
    first_year: int
    unpublished_example: str
    regional_bodies: tuple[str, ...]
    legislatures: dict[str, dict[str, int]]
    starts: dict[str, date]
    colors: dict[str, str]
    site_name: str
    email: str
    responsible: str
    site_url: str = ""
    code_url: str = ""
    budget_data_url: str = ""
    budget_page_url: str = ""
    minutes_reader: str = ""
    # Contracting body as the Public Sector Procurement Platform names it → (slug, label on the web).
    contract_bodies: dict[str, tuple[str, str]] = field(default_factory=dict)
    places: tuple[str, ...] = ()

    @property
    def council_domain(self) -> str:
        return urlparse(self.council_url).netloc

    @property
    def site_host(self) -> str:
        return urlparse(self.site_url).netloc

    @property
    def site_path(self) -> str:
        return urlparse(self.site_url).path or "/"

    @property
    def current(self) -> str:
        return max(self.starts, key=self.starts.get)

    @property
    def slug(self) -> str:
        plain = "".join(c for c in unicodedata.normalize("NFD", self.name) if unicodedata.category(c) != "Mn")
        return re.sub(r"[^a-z0-9]+", "-", plain.lower()).strip("-")


def _get(data: dict, key: str, where: str = ""):
    if key not in data:
        raise ValueError(f"municipio.json: falta «{where}{key}»")
    return data[key]


def _fields(data: dict) -> dict:
    return {k: v for k, v in data.items() if not k.startswith("_")}


def _year_url(minutes: dict, key: str) -> str:
    url = minutes.get(key) or ""
    if url and not url.startswith(("https://", "http://")):
        raise ValueError(f"municipio.json: «actas_por_año.{key}» tiene que empezar por https://")
    return url.replace("{año}", "{year}")


def _contract_bodies(data: dict) -> dict[str, tuple[str, str]]:
    bodies = _fields((data.get("contratos_menores") or {}).get("organos") or {})
    out = {}
    for slug, body in bodies.items():
        where = f"contratos_menores.organos.{slug}."
        if not _SLUG.fullmatch(slug) or slug == "todos":
            raise ValueError(f"municipio.json: «{slug}» en «contratos_menores.organos» tiene que ser como "
                             "«junta-de-gobierno» (minúsculas, números y guiones) y no puede ser «todos»")
        out[_get(body, "plataforma", where)] = (slug, _get(body, "nombre", where))
    return out


def parse(data: dict) -> Municipality:
    minutes = _get(data, "actas_por_año")
    jgl_url, plenary_url = _year_url(minutes, "junta_de_gobierno"), _year_url(minutes, "pleno")
    if not (jgl_url or plenary_url):
        raise ValueError("municipio.json: «actas_por_año» necesita «junta_de_gobierno», «pleno» o los dos")
    reader = minutes.get("lector") or ""
    if reader and not _READER.fullmatch(reader):
        raise ValueError("municipio.json: «actas_por_año.lector» tiene que ser el nombre de un lector "
                         "(«generico», «yecla») o de un módulo de Python («mi_paquete.lector»)")
    legislatures = _fields(_get(data, "legislaturas"))
    if not legislatures:
        raise ValueError("municipio.json: «legislaturas» está vacío")
    for key, leg in legislatures.items():
        _get(leg, "inicio", f"legislaturas.{key}.")
        _get(leg, "grupos", f"legislaturas.{key}.")
    colors = _fields(_get(data, "colores_grupos"))
    groups = {g for leg in legislatures.values() for g in leg["grupos"]}
    if missing := sorted(groups - set(colors)):
        raise ValueError(f"municipio.json: falta el color de {', '.join(missing)} en «colores_grupos»")
    if bad := sorted(g for g, c in colors.items() if not _COLOR.fullmatch(str(c))):
        raise ValueError(f"municipio.json: el color de {', '.join(bad)} tiene que ser #rrggbb")
    budget = data.get("presupuesto") or {}
    budget_data_url = budget.get("datos") or ""
    if budget_data_url and not (budget_data_url.startswith("https://") and budget_data_url.endswith("/")):
        raise ValueError("municipio.json: «presupuesto.datos» tiene que empezar por https:// y acabar en /")
    web = _get(data, "web")
    site_url, code_url = web.get("direccion") or "", web.get("codigo") or ""
    if site_url and not (site_url.startswith("https://") and site_url.endswith("/")):
        raise ValueError("municipio.json: «web.direccion» tiene que empezar por https:// y acabar en /")
    if code_url and not code_url.startswith("https://"):
        raise ValueError("municipio.json: «web.codigo» tiene que empezar por https://")
    return Municipality(
        name=_get(data, "municipio"), council_url=_get(data, "web_ayuntamiento"),
        jgl_year_url=jgl_url, plenary_year_url=plenary_url,
        first_year=int(_get(minutes, "primer_año", "actas_por_año.")),
        unpublished_example=data.get("ejemplo_acta_no_publicada") or "",
        regional_bodies=tuple(data.get("organismos_regionales") or ()),
        legislatures={k: dict(leg["grupos"]) for k, leg in legislatures.items()},
        starts={k: date.fromisoformat(leg["inicio"]) for k, leg in legislatures.items()},
        colors=colors, site_name=_get(web, "nombre", "web."), email=_get(web, "correo", "web."),
        responsible=_get(web, "responsable", "web."), site_url=site_url, code_url=code_url.rstrip("/"),
        budget_data_url=budget_data_url, budget_page_url=budget.get("pagina") or "", minutes_reader=reader,
        contract_bodies=_contract_bodies(data), places=tuple(data.get("lugares") or ()))


@cache
def load() -> Municipality:
    return parse(json.loads(PATH.read_text(encoding="utf-8")))


def regional_pattern() -> str:
    return "|".join(rf"\b{re.escape(b.lower())}\b" for b in load().regional_bodies)
