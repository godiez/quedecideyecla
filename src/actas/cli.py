import argparse
from collections import defaultdict
from datetime import date
from pathlib import Path

from actas import catalog, municipality, sync
from actas.config import DATA, DB_PATH, PDF_DIR, PUBLIC_REPO, ROOT
from actas.http import Fetcher

CONTRACTS_DIR = DATA / "contratos_menores"
CONTRACTS_SINCE = 2020


def _status(conn) -> None:
    rows = conn.execute(
        "SELECT kind, COUNT(*) n, SUM(local_path IS NOT NULL) d, MIN(session_date) a, MAX(session_date) b,"
        " SUM(session_date IS NULL) nd, COALESCE(SUM(size_bytes), 0) sz FROM minutes GROUP BY kind"
    ).fetchall()
    for r in rows:
        print(f"{r['kind']:16} {r['n']:4} actas, {r['d']:4} en disco, {r['a']} → {r['b']},"
              f" {r['nd']} sin fecha, {r['sz'] / 1e6:.0f} MB")
    print("\nPor año:")
    for r in conn.execute(
        "SELECT substr(session_date, 1, 4) y, SUM(kind = 'jgl_minutes') j, SUM(kind = 'plenary_minutes') p"
        " FROM minutes GROUP BY y ORDER BY y"
    ):
        print(f"  {r['y'] or 'sin fecha'}: JGL {r['j']:3}  Pleno {r['p']:3}")


def _review(args) -> None:
    import webbrowser

    from actas.revision.server import create_server

    analysis = ROOT / "analisis" / args.year
    srv = create_server(analysis, PDF_DIR, args.db, args.port)
    url = f"http://127.0.0.1:{srv.server_address[1]}/"
    print(f"Revisión en {url} (Ctrl+C para salir). Decisiones en {analysis / 'revision.json'}")
    if not args.no_open:
        webbrowser.open(url)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


def _check(args) -> None:
    from actas import checks

    errors = 0
    for year in args.years:
        analysis = ROOT / "analisis" / str(year)
        if not (analysis / "json").is_dir():
            raise SystemExit(f"No hay análisis en {analysis / 'json'}")
        errors += checks.run(analysis)
    if errors:
        raise SystemExit(f"{errors} errores en las votaciones o nombres de personas: mira los ERROR de arriba")


def _contracts(args) -> None:
    from actas import contracts
    from actas.web.fmt import eur, thousands
    from actas.web.pages.contracts import BODIES as labels

    if not contracts.BODIES:
        raise SystemExit("Falta «contratos_menores.organos» en analisis/municipio.json: los órganos del "
                         "Ayuntamiento con el nombre exacto que les da la Plataforma de Contratación")
    if args.action == "descargar":
        for p in contracts.download(CONTRACTS_DIR / "zip", args.desde, date.today()):
            print(p)
        return
    found = contracts.read_zips(sorted((CONTRACTS_DIR / "zip").glob("*.zip")))
    contracts.save(found, CONTRACTS_DIR / "contratos.json")
    totals = defaultdict(lambda: [0, 0.0])
    for r in contracts.rows(found):
        totals[(r["anio"], r["organo"])][0] += 1
        totals[(r["anio"], r["organo"])][1] += r["importe_sin_iva"] or 0
    print(f"{len(found)} contratos en {CONTRACTS_DIR / 'contratos.json'}")
    for (year, body), (n, amount) in sorted(totals.items()):
        print(f"  {year} {labels[body]:18} {thousands(n):>6} {"contrato " if n == 1 else "contratos"}  {eur(amount):>18} sin IVA")
    older = sum(n for (year, _), (n, _) in totals.items() if year < CONTRACTS_SINCE)
    undated = sum(1 for c in found for a in c["adjudicaciones"] if not a["fecha"])
    if older:
        print(f"{_awards(older)} anteriores a {CONTRACTS_SINCE} no {'sale' if older == 1 else 'salen'} en la web")
    if undated:
        print(f"{_awards(undated)} sin fecha no {'sale' if undated == 1 else 'salen'} en la web")


def _awards(n: int) -> str:
    from actas.web.fmt import thousands

    return "1 adjudicación" if n == 1 else f"{thousands(n)} adjudicaciones"


def _load_contracts() -> list[dict]:
    from actas import contracts

    path = CONTRACTS_DIR / "contratos.json"
    if not path.exists():
        raise SystemExit(f"No está {path}: ejecuta antes «uv run actas contratos»")
    return contracts.load(path)


def _public_contracts() -> list[dict] | None:
    from actas import contracts

    path = CONTRACTS_DIR / "contratos.json"
    if not path.exists():
        print(f"Aviso: no está {path}: la web sale sin contratos menores (ejecuta antes «uv run actas contratos»)")
        return None
    return contracts.load(path)


def _budget(args) -> None:
    from datetime import date

    from actas import budget

    base = municipality.load().budget_data_url
    if not base:
        raise SystemExit("municipio.json no tiene «presupuesto.datos»")
    last = args.last_year or date.today().year
    years = budget.fetch(Fetcher(delay_s=args.delay), base, list(range(args.first_year, last + 1)))
    path = ROOT / "analisis" / budget.FILENAME
    budget.save(path, base, years, date.today())
    print(f"{len(years)} años en {path}: {', '.join(years)}")
    for problem in budget.mismatches(years):
        print(f"AVISO {problem}. Si no está explicado, añade un aviso en analisis/{budget.NOTES}")
    for problem in budget.revision_status(path.parent, years):
        print(f"REVISIÓN {problem}")


def _web(args) -> None:
    from actas.web import build

    # «publish» has no such option, so what is published never has the internal contracts section.
    contracts = _load_contracts() if getattr(args, "contratos_menores", False) else None
    since = getattr(args, "contratos_desde", CONTRACTS_SINCE)
    written = build.build_site(ROOT / "analisis", args.db, args.out, contracts=contracts, contracts_since=since,
                               public_contracts=_public_contracts())
    print(f"{len(written)} páginas en {args.out}")
    print(f"Para verla: python3 -m http.server -d {args.out} 8010  →  http://127.0.0.1:8010/")


def _publish(args) -> None:
    from actas import public
    from actas.web import publish

    if not (CONTRACTS_DIR / "contratos.json").exists():
        raise SystemExit(f"No está {CONTRACTS_DIR / 'contratos.json'}: no se publica sin contratos menores "
                         "(ejecuta antes «uv run actas contratos»)")
    # Always regenerated: that way what is published matches the current analysis and passed the privacy check.
    _web(args)
    try:
        source = public.export(ROOT, args.to, contracts=_load_contracts())
    except ValueError as err:
        raise SystemExit(str(err))
    print(f"Código y datos: {'commit ' + source[:7] if source else 'sin cambios'} en {args.to} (rama main)")
    h = publish.publish(args.out, args.to, args.branch, env=public.AUTHOR)
    print(f"Web: rama {args.branch} en el commit {h[:7]}. No se ha subido nada.")
    print("Para subirlo (cada rama tiene un solo commit, sin historial, por eso --force):")
    print(f"  git -C {args.to} push --force origin main {args.branch}")
    remote = f"{municipality.load().code_url}.git" if municipality.load().code_url else "<url>"
    print(f"La primera vez: crea el repositorio público en GitHub, «git -C {args.to} remote add origin {remote}» y, en "
          f"GitHub, Settings → Pages → Deploy from a branch → {args.branch}, carpeta / (root).")


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="actas")
    ap.add_argument("--db", type=Path, default=DB_PATH)
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("discover", help=f"Registra las actas publicadas en {municipality.load().council_domain}")
    d.add_argument("--first-year", type=int)
    d.add_argument("--last-year", type=int)
    f = sub.add_parser("fetch", help="Descarga las actas registradas que no están en disco")
    f.add_argument("--local-dir", type=Path, action="append", default=[],
                   help="Carpeta con PDF ya descargados (se reutilizan por nombre de fichero)")
    f.add_argument("--limit", type=int)
    f.add_argument("--delay", type=float, default=1.0, help="Segundos entre peticiones")
    sub.add_parser("status", help="Resumen del catálogo")
    e = sub.add_parser("extras", help="PDF de otras carpetas que no están en el catálogo")
    e.add_argument("dirs", type=Path, nargs="+")
    c = sub.add_parser("check", help="Comprueba el análisis de un año: votaciones, importes, dinero y resumen")
    c.add_argument("years", type=int, nargs="+")
    r = sub.add_parser("review", help="Abre la herramienta de revisión del análisis en el navegador")
    r.add_argument("--year", default="2026")
    r.add_argument("--port", type=int, default=8766)
    r.add_argument("--no-open", action="store_true", help="No abrir el navegador")
    b = sub.add_parser("presupuesto", help="Descarga el presupuesto y su ejecución de cada año a analisis/presupuesto.json")
    b.add_argument("--first-year", type=int, default=2015)
    b.add_argument("--last-year", type=int)
    b.add_argument("--delay", type=float, default=0.5, help="Segundos entre peticiones")
    w = sub.add_parser("web", help="Genera la web estática a partir del análisis")
    w.add_argument("--out", type=Path, default=ROOT / "web")
    w.add_argument("--contratos-menores", action="store_true",
                   help="Añade la sección interna /interno/contratos-menores/ (con nombres y NIF; no se puede "
                        "publicar)")
    w.add_argument("--contratos-desde", type=int, default=CONTRACTS_SINCE,
                   help="Primer año de contratos menores que sale en la web")
    k = sub.add_parser("contratos", help="Lee los contratos menores de la Plataforma de Contratación (ZIP en "
                                         "data/contratos_menores/zip) o, con «descargar», descarga los ZIP")
    k.add_argument("action", nargs="?", choices=["descargar"])
    k.add_argument("--desde", type=int, default=2020, help="Primer año que se descarga")
    pub = sub.add_parser("publish", help="Regenera la web y prepara el repositorio público: código y datos "
                                          "publicables en main y la web en gh-pages (sin hacer push)")
    pub.add_argument("--out", type=Path, default=ROOT / "web")
    pub.add_argument("--to", type=Path, default=PUBLIC_REPO, help="Repositorio público (se crea si no existe)")
    pub.add_argument("--branch", default="gh-pages")
    args = ap.parse_args(argv)

    if args.cmd == "publish":
        return _publish(args)
    if args.cmd == "web":
        return _web(args)
    if args.cmd == "contratos":
        return _contracts(args)

    if args.cmd == "presupuesto":
        return _budget(args)
    if args.cmd == "check":
        return _check(args)
    if args.cmd == "review":
        return _review(args)
    conn = catalog.connect(args.db)
    if args.cmd == "discover":
        print(sync.discover(conn, Fetcher(), args.last_year, args.first_year))
    elif args.cmd == "fetch":
        print(sync.fetch(conn, Fetcher(delay_s=args.delay), args.local_dir, args.limit))
    elif args.cmd == "status":
        _status(conn)
    elif args.cmd == "extras":
        for p in sync.extras(conn, args.dirs):
            print(p)


if __name__ == "__main__":
    main()
