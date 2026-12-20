import html
import json
import xml.etree.ElementTree as ET
import zipfile
from datetime import date, datetime
from pathlib import Path

import httpx

from actas import municipality

BODIES = {name: slug for name, (slug, _) in municipality.load().contract_bodies.items()}
CONTRACT_TYPES = {"1": "Suministros", "2": "Servicios", "3": "Obras", "8": "Privado"}
BASE_URL = "https://contrataciondelsectorpublico.gob.es/sindicacion/sindicacion_1143/contratosMenoresPerfilesContratantes_"
# The server's WAF rejects non-browser user agents.
HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64; rv:140.0) Gecko/20100101 Firefox/140.0",
    "Accept": "*/*",
    "Accept-Language": "es-ES,es;q=0.9",
}
# Most files have no contract of the council: a byte search skips them without parsing the XML.
PREFILTER = tuple(name.encode() for name in BODIES)

NS = {
    "a": "http://www.w3.org/2005/Atom",
    "at": "http://purl.org/atompub/tombstones/1.0",
    "cbc": "urn:dgpe:names:draft:codice:schema:xsd:CommonBasicComponents-2",
    "cac": "urn:dgpe:names:draft:codice:schema:xsd:CommonAggregateComponents-2",
    "ext": "urn:dgpe:names:draft:codice-place-ext:schema:xsd:CommonAggregateComponents-2",
}


def _text(node, path: str) -> str | None:
    found = node.find(path, NS) if node is not None else None
    if found is None or found.text is None:
        return None
    return html.unescape(found.text).strip()


def _number(node, path: str) -> float | None:
    value = _text(node, path)
    return float(value) if value else None


def _award(result) -> dict:
    offers = _text(result, "cbc:ReceivedTenderQuantity")
    sme = _text(result, "cbc:SMEAwardedIndicator")
    total = "cac:AwardedTenderedProject/cac:LegalMonetaryTotal/"
    return {
        "fecha": _text(result, "cbc:AwardDate"),
        "nif": _text(result, "cac:WinningParty/cac:PartyIdentification/cbc:ID"),
        "adjudicatario": _text(result, "cac:WinningParty/cac:PartyName/cbc:Name"),
        "importe_sin_iva": _number(result, total + "cbc:TaxExclusiveAmount"),
        "importe_con_iva": _number(result, total + "cbc:PayableAmount"),
        "pyme": None if sme is None else sme == "true",
        "ofertas": int(offers) if offers else None,
    }


def _entries(root) -> list[dict]:
    found = []
    for entry in root.findall("a:entry", NS):
        status = entry.find("ext:ContractFolderStatus", NS)
        body = _text(status, "ext:LocatedContractingParty/cac:Party/cac:PartyName/cbc:Name")
        if body not in BODIES:
            continue
        project = status.find("cac:ProcurementProject", NS)
        link = entry.find("a:link", NS)
        found.append({
            "id": _text(entry, "a:id"),
            "actualizado": _text(entry, "a:updated"),
            "expediente": _text(status, "cbc:ContractFolderID"),
            "organo": BODIES[body],
            "titulo": _text(project, "cbc:Name") or _text(entry, "a:title"),
            "tipo": CONTRACT_TYPES.get(_text(project, "cbc:TypeCode"), "Otros"),
            "cpv": _text(project, "cac:RequiredCommodityClassification/cbc:ItemClassificationCode"),
            "presupuesto_sin_iva": _number(project, "cac:BudgetAmount/cbc:TaxExclusiveAmount"),
            "url": link.get("href") if link is not None else None,
            "adjudicaciones": [_award(r) for r in status.findall("cac:TenderResult", NS)],
        })
    return found


def _tombstones(root) -> dict[str, str]:
    return {d.get("ref"): d.get("when") for d in root.findall("at:deleted-entry", NS)}


def parse_feed(xml: bytes) -> list[dict]:
    return _entries(ET.fromstring(xml))


def parse_tombstones(xml: bytes) -> dict[str, str]:
    return _tombstones(ET.fromstring(xml))


def _later(a: str, b: str) -> bool:
    return datetime.fromisoformat(a) > datetime.fromisoformat(b)


def read_zips(paths: list[Path]) -> list[dict]:
    latest: dict[str, dict] = {}
    deleted: dict[str, str] = {}
    for path in paths:
        with zipfile.ZipFile(path) as z:
            for name in z.namelist():
                if not name.endswith(".atom"):
                    continue
                data = z.read(name)
                has_entries = any(name in data for name in PREFILTER)
                if not has_entries and b"deleted-entry" not in data:
                    continue
                root = ET.fromstring(data)
                for ref, when in _tombstones(root).items():
                    if ref not in deleted or _later(when, deleted[ref]):
                        deleted[ref] = when
                if not has_entries:
                    continue
                for contract in _entries(root):
                    known = latest.get(contract["id"])
                    if known is None or _later(contract["actualizado"], known["actualizado"]):
                        latest[contract["id"]] = contract
    return [
        c for c in latest.values()
        if c["id"] not in deleted or not _later(deleted[c["id"]], c["actualizado"])
    ]


def rows(contracts: list[dict]) -> list[dict]:
    out = []
    for contract in contracts:
        base = {k: v for k, v in contract.items() if k != "adjudicaciones"}
        for award in contract["adjudicaciones"]:
            if award["fecha"]:
                out.append({**base, **award, "anio": int(award["fecha"][:4])})
    return out


def _month_end(period: str) -> datetime:
    year, month = int(period[:4]), int(period[4:])
    return datetime(year + month // 12, month % 12 + 1, 1)


def _stale(path: Path, period: str) -> bool:
    if not path.exists():
        return True
    # A month's ZIP downloaded before the month ended lacks the rest of that month.
    return len(period) == 6 and datetime.fromtimestamp(path.stat().st_mtime) < _month_end(period)


def download(dest: Path, first_year: int, today: date, fetcher=None) -> list[Path]:
    dest.mkdir(parents=True, exist_ok=True)
    if fetcher is None:
        fetcher = _BrowserFetcher()
    periods = [str(y) for y in range(first_year, today.year)]
    periods += [f"{today.year}{m:02d}" for m in range(1, today.month + 1)]
    paths = []
    for period in periods:
        path = dest / f"contratosMenoresPerfilesContratantes_{period}.zip"
        if _stale(path, period):
            try:
                content = fetcher.get_bytes(f"{BASE_URL}{period}.zip")
            except httpx.HTTPStatusError as err:
                # The annual ZIP of the year just ended is published some days into January.
                if len(period) == 4 and err.response.status_code == 404:
                    print(f"Aviso: el ZIP de {period} aún no está publicado; no se descarga")
                    continue
                raise
            tmp = path.with_name(path.name + ".part")
            tmp.write_bytes(content)
            tmp.replace(path)
        paths.append(path)
    return paths


class _BrowserFetcher:
    def __init__(self) -> None:
        self.http = httpx.Client(timeout=900, follow_redirects=True, headers=HEADERS)

    def get_bytes(self, url: str) -> bytes:
        resp = self.http.get(url)
        resp.raise_for_status()
        return resp.content


def save(contracts: list[dict], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(contracts, ensure_ascii=False, indent=1), encoding="utf-8")


def load(path: Path) -> list[dict]:
    return json.loads(path.read_text(encoding="utf-8"))
