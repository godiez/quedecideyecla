import hashlib
import re
from collections import Counter
import shutil
from pathlib import Path

from actas import money, names, sources
from actas.web import model, privacy
from actas.web.template import STATIC, static_file
from actas.contract_stats import resolve_keys
from actas import contract_public
from actas.contracts import rows as contract_rows
from actas.web.contract_links import link
from actas.web.pages import budget, data, decisions, entities, fallback, info, legal, search, votes
from actas.web.pages import contracts as contracts_pages
from actas.web.pages import public_contracts as public_pages
from actas.web.pages import money as money_pages

CASE_FILE_SHAPE = re.compile(r"\d{6,7}[A-Z]")
MARKER = ".generado-por-actas"


def _clear(out: Path) -> None:
    if out.exists():
        if not (out / MARKER).exists():
            raise ValueError(f"{out} existe y no la generó esta herramienta: no la borro")
        shutil.rmtree(out)


def company_nif_bodies(rows: list[dict]) -> set[str]:
    """7 digits + control of the published NIFs of companies (letter + 7 digits + control): they print as 7-digit DNI-like tokens."""
    return {contract_public.normalize_nif(r.get("nif"))[1:] for r in rows
            if not r.get("particular") and contract_public.is_company_nif(r.get("nif"))}


def build_site(root: Path, db_path: Path | None, out: Path, years: list[int] | None = None,
               contracts: list[dict] | None = None, contracts_since: int | None = None,
               public_contracts: list[dict] | None = None) -> list[Path]:
    if out.exists() and not (out / MARKER).exists():
        raise ValueError(f"{out} existe y no la generó esta herramienta: no la borro")
    archive = model.build_archive(root, db_path, years)
    # Keys first: older contracts still give the full NIF of a person whose recent NIFs are masked.
    since = contracts_since or 0
    original = [r for r in resolve_keys(contract_rows(public_contracts or [])) if r["anio"] >= since]
    reviewed_path = root / Path(names.REVIEWED_PATH).name
    if not reviewed_path.exists():
        raise ValueError(f"falta {reviewed_path}: sin las frases de nombres revisados no se puede comprobar la privacidad")
    reviewed = names.load_reviewed(reviewed_path.read_bytes())
    public = contract_public.public_rows(original, reviewed)
    leftover = (contract_public.leftover_names(original, public) + contract_public.leftover_persons(public, reviewed)
                + contract_public.leftover_full_names(public, reviewed))
    if leftover:
        raise ValueError("el nombre de una persona sigue en el título de un contrato: " + "; ".join(leftover))
    # A net with its own signal (the particulars' names in the data), apart from the substitution's lists.
    pairs = contract_public.leftover_name_pairs(original, public, reviewed)
    if pairs:
        raise ValueError("un título de contrato parece llevar el nombre de una persona: " + "; ".join(pairs))
    public_links = link(public, archive)
    pages = []
    for y, site in archive.sites.items():
        pages.extend(money_pages.generate(site, root=site is archive.latest))
        pages.extend(budget.generate(site, archive.budgets))
        pages.extend(decisions.generate(site, public_links))
        pages.extend(entities.generate(site))
    pages.extend(entities.generate_entities(archive, public_links))
    pages.extend(votes.generate(archive))
    pages.extend(info.generate(archive, {r["anio"] for r in public}))
    pages.extend(legal.generate(archive))
    extra = [x for site in archive.sites.values() for x in data.files(site)] + search.files(archive, public_links)
    stamps = {p: hashlib.sha256(t.encode()).hexdigest()[:10] for p, t in extra}
    pages.extend(search.generate(archive, stamps))
    pages.extend(fallback.redirects(archive))
    pages.extend(public_pages.generate(archive, public, public_links))
    extra.extend(public_pages.files(archive, public))
    if contracts is not None:
        rows = [r for r in resolve_keys(contract_rows(contracts)) if r["anio"] >= since]
        pages.extend(contracts_pages.generate(rows))
    repeated = sorted(p for p, n in Counter(p for p, _ in pages).items() if n > 1)
    if repeated:
        raise ValueError(f"rutas repetidas: {repeated}")
    _clear(out)
    written = []
    for path, html in pages:
        f = out / path / "index.html"
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(html, encoding="utf-8")
        written.append(f)
    extra.append(fallback.not_found(archive))
    for path, text in extra:
        f = out / path
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text, encoding="utf-8")
    (out / "static").mkdir()
    for f in sorted(STATIC.iterdir()):
        if f.is_file():
            (out / "static" / f.name).write_bytes(static_file(f.name))
    (out / ".nojekyll").write_text("", encoding="utf-8")
    (out / MARKER).write_text("Carpeta generada por «uv run actas web». Se borra al regenerar.\n",
                              encoding="utf-8")
    allowed = {x for y in archive.years for d in sources.load_docs(root / str(y)) for p in d["puntos"]
               for x in money.case_files(p)}
    # Only case files shaped like the council's (6-7 digits and a letter): never a NIE or a DNI.
    normalized = (re.sub(r"[\s./-]", "", r.get("expediente") or "").upper() for r in public)
    allowed |= {x for x in normalized if CASE_FILE_SHAPE.fullmatch(x)}
    allowed |= company_nif_bodies(public)
    # The internal contracts section shows names and NIFs on purpose: publish() refuses a site that has it.
    findings = privacy.check(out, allowed, skip=("interno",))
    if findings:
        shutil.rmtree(out)
        raise ValueError("control de privacidad: " + "; ".join(findings))
    return written
