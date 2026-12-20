import re
import statistics
from collections import Counter, defaultdict
from datetime import date

from actas.web.fmt import plain, slug

WORKS_LIMIT = 40000
OTHER_LIMIT = 15000
MONTHS = "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre".split()
_PREFIXES = re.compile(
    r"^\s*(?:(?:c\.?\s?m\.?(?:s\.?[ue]\.?|o\.?|s\.?)?|csu\.?\s?m\.?|cse\.?\s?m\.?|co\.?\s?menor|contrato\s+menor)\b"
    r"(?:\s+de\b)?[\s.:,-]*)+"
)
_MONTHS = re.compile(r"\b(?:%s)\b" % "|".join(MONTHS))


def _clean_nif(nif: str | None) -> str:
    return re.sub(r"[\s-]", "", nif or "").upper()


def winner_key(nif: str | None, name: str | None) -> str:
    cleaned = _clean_nif(nif)
    if "*" in cleaned:
        return f"{cleaned}-{slug(name or '')}"
    return cleaned or "nombre-" + slug(name or "")


def _words(name: str | None) -> frozenset[str]:
    return frozenset(re.findall(r"[a-z0-9]+", plain(name or "")))


def _fits(mask: str, nif: str) -> bool:
    return len(mask) == len(nif) and all(m == "*" or m == c for m, c in zip(mask, nif))


def resolve_keys(rows) -> list[dict]:
    """Rows with «clave». The feed masks natural persons' NIFs in recent years (``***7041**``): a masked row
    takes the full NIF of the only row with the same name whose digits fit the mask."""
    full = defaultdict(set)
    for r in rows:
        nif = _clean_nif(r.get("nif"))
        if nif and "*" not in nif:
            full[_words(r.get("adjudicatario"))].add(nif)
    out = []
    for r in rows:
        key = row_key(r)
        mask = _clean_nif(r.get("nif"))
        if "*" in mask and "clave" not in r:
            fits = {n for n in full.get(_words(r.get("adjudicatario")), ()) if _fits(mask, n)}
            if len(fits) == 1:
                key = fits.pop()
        out.append({**r, "clave": key})
    return out


def row_key(r) -> str | None:
    if "clave" in r:
        return r["clave"]
    if not (r.get("nif") or r.get("adjudicatario")):
        return None
    return winner_key(r.get("nif"), r.get("adjudicatario"))


def key_nif(key: str) -> str | None:
    if key.startswith("nombre-"):
        return None
    return key.split("-", 1)[0] if "*" in key else key


def normalize_title(title: str) -> str:
    text = _PREFIXES.sub("", plain(title))
    text = _MONTHS.sub(" ", text)
    text = re.sub(r"[0-9]+", " ", text)
    return re.sub(r"\s+", " ", text).strip(" .,:;-")


def _groups(rows) -> dict[str, list[dict]]:
    groups = defaultdict(list)
    for r in rows:
        if key := row_key(r):
            groups[key].append(r)
    return groups


def _common(values, default=None):
    values = [v for v in values if v]
    return Counter(values).most_common(1)[0][0] if values else default


def total_amount(rows, field: str = "importe_sin_iva") -> float:
    return sum(r[field] or 0 for r in rows)


def winners(rows, field: str = "importe_sin_iva") -> list[dict]:
    out = []
    for key, group in _groups(rows).items():
        dates = sorted(date.fromisoformat(r["fecha"]) for r in group)
        gaps = [(b - a).days for a, b in zip(dates, dates[1:])]
        months = Counter(d.strftime("%Y-%m") for d in dates)
        top = max(months.values())
        month = min(m for m, n in months.items() if n == top)
        out.append({
            "clave": key,
            "nif": key_nif(key),
            "nombre": _common((r.get("adjudicatario") for r in group), ""),
            "contratos": len(group),
            "total": total_amount(group, field),
            "anios": sorted({r["anio"] for r in group}),
            "primera": dates[0].isoformat(),
            "ultima": dates[-1].isoformat(),
            "dias_mediana": round(statistics.median(gaps)) if gaps else None,
            "max_mes": top,
            "mes_max": month,
            "organos": dict(Counter(r["organo"] for r in group)),
        })
    return sorted(out, key=lambda w: (-w["contratos"], -w["total"]))


def repeated(rows, min_count: int = 3, field: str = "importe_sin_iva") -> list[dict]:
    out = []
    for key, group in _groups(rows).items():
        name = _common((r.get("adjudicatario") for r in group), "")
        by_title, by_cpv = defaultdict(list), defaultdict(list)
        for r in group:
            title = normalize_title(r.get("titulo") or "")
            if title:
                by_title[title].append(r)
            if r.get("cpv"):
                by_cpv[r["cpv"]].append(r)
        title_sets = [{id(r) for r in members} for members in by_title.values() if len(members) >= min_count]
        for criterion, buckets in (("titulo", by_title), ("cpv", by_cpv)):
            for bucket, members in buckets.items():
                if len(members) < min_count:
                    continue
                if criterion == "cpv" and {id(r) for r in members} in title_sets:
                    continue
                out.append({
                    "clave": key,
                    "nif": key_nif(key),
                    "nombre": name,
                    "criterio": criterion,
                    "objeto": _common(r["titulo"] for r in members) if criterion == "titulo" else bucket,
                    "ejemplo": _common(r["titulo"] for r in members),
                    "contratos": len(members),
                    "total": total_amount(members, field),
                    "fechas": sorted(r["fecha"] for r in members),
                })
    return sorted(out, key=lambda g: (-g["contratos"], -g["total"]))


def over_threshold(rows) -> list[dict]:
    sums = defaultdict(list)
    for key, group in _groups(rows).items():
        for r in group:
            sums[(key, r["anio"], r["tipo"])].append(r)
    out = []
    for (key, year, kind), members in sums.items():
        limit = WORKS_LIMIT if kind == "Obras" else OTHER_LIMIT
        total = total_amount(members)
        if total > limit:
            out.append({
                "clave": key,
                "nif": key_nif(key),
                "nombre": _common((r.get("adjudicatario") for r in members), ""),
                "anio": year,
                "tipo": kind,
                "contratos": len(members),
                "total": total,
                "limite": limit,
            })
    return sorted(out, key=lambda o: -o["total"])
