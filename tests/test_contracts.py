import json
import os
import zipfile
from datetime import date, datetime

import httpx
import pytest

from actas import contracts

BASE = "https://contrataciondelestado.es/sindicacion/datosAbiertosMenores/"


def entry(id_, body, updated, title="Contrato", awards=(("2025-01-10", "B1", "ACME SL", 100, 121),), tipo=2):
    results = "".join(
        f"""<cac:TenderResult><cbc:AwardDate>{d}</cbc:AwardDate>
        <cbc:ReceivedTenderQuantity>1</cbc:ReceivedTenderQuantity>
        <cbc:SMEAwardedIndicator>true</cbc:SMEAwardedIndicator>
        <cac:WinningParty><cac:PartyIdentification><cbc:ID schemeName="NIF">{nif}</cbc:ID></cac:PartyIdentification>
        <cac:PartyName><cbc:Name>{name}</cbc:Name></cac:PartyName></cac:WinningParty>
        <cac:AwardedTenderedProject><cac:LegalMonetaryTotal>
        <cbc:TaxExclusiveAmount currencyID="EUR">{sin}</cbc:TaxExclusiveAmount>
        <cbc:PayableAmount currencyID="EUR">{con}</cbc:PayableAmount>
        </cac:LegalMonetaryTotal></cac:AwardedTenderedProject></cac:TenderResult>"""
        for d, nif, name, sin, con in awards
    )
    return f"""<entry><id>{BASE}{id_}</id><link href="https://example.org/{id_}"></link>
    <title>{title}</title><updated>{updated}</updated>
    <cac-place-ext:ContractFolderStatus>
    <cbc:ContractFolderID>EXP-{id_}</cbc:ContractFolderID>
    <cac-place-ext:LocatedContractingParty><cac:Party><cac:PartyName><cbc:Name>{body}</cbc:Name></cac:PartyName>
    </cac:Party></cac-place-ext:LocatedContractingParty>
    <cac:ProcurementProject><cbc:Name>{title}</cbc:Name><cbc:TypeCode>{tipo}</cbc:TypeCode>
    <cac:BudgetAmount><cbc:TaxExclusiveAmount currencyID="EUR">90</cbc:TaxExclusiveAmount></cac:BudgetAmount>
    <cac:RequiredCommodityClassification><cbc:ItemClassificationCode>111</cbc:ItemClassificationCode></cac:RequiredCommodityClassification>
    <cac:RequiredCommodityClassification><cbc:ItemClassificationCode>222</cbc:ItemClassificationCode></cac:RequiredCommodityClassification>
    </cac:ProcurementProject>{results}</cac-place-ext:ContractFolderStatus></entry>"""


def feed(*parts):
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns="http://www.w3.org/2005/Atom"
 xmlns:cbc="urn:dgpe:names:draft:codice:schema:xsd:CommonBasicComponents-2"
 xmlns:cac="urn:dgpe:names:draft:codice:schema:xsd:CommonAggregateComponents-2"
 xmlns:cac-place-ext="urn:dgpe:names:draft:codice-place-ext:schema:xsd:CommonAggregateComponents-2"
 xmlns:at="http://purl.org/atompub/tombstones/1.0">{"".join(parts)}</feed>""".encode()


JUNTA = "Junta de Gobierno del Ayuntamiento de Yecla"
ALCALDIA = "Alcaldía del Ayuntamiento de Yecla"


def test_filters_yecla_bodies():
    xml = feed(
        entry(1, JUNTA, "2025-01-25T18:00:00.000+01:00"),
        entry(2, ALCALDIA, "2025-01-25T18:00:00.000+01:00"),
        entry(3, "Ayuntamiento de Jumilla", "2025-01-25T18:00:00.000+01:00"),
    )
    found = contracts.parse_feed(xml)
    assert [(c["organo"], c["expediente"]) for c in found] == [
        ("junta-de-gobierno", "EXP-1"),
        ("alcaldia", "EXP-2"),
    ]
    first = found[0]
    assert first["tipo"] == "Servicios"
    assert first["cpv"] == "111"
    assert first["presupuesto_sin_iva"] == 90
    assert first["url"] == "https://example.org/1"
    assert first["adjudicaciones"] == [
        {"fecha": "2025-01-10", "nif": "B1", "adjudicatario": "ACME SL",
         "importe_sin_iva": 100, "importe_con_iva": 121, "pyme": True, "ofertas": 1}
    ]


def test_contract_type_translation():
    xml = feed(entry(1, JUNTA, "2025-01-25T18:00:00+01:00", tipo=3), entry(2, JUNTA, "2025-01-25T18:00:00+01:00", tipo=99))
    assert [c["tipo"] for c in contracts.parse_feed(xml)] == ["Obras", "Otros"]


def write_zip(path, *atoms):
    with zipfile.ZipFile(path, "w") as z:
        for i, xml in enumerate(atoms):
            z.writestr(f"f{i}.atom", xml)


def test_keeps_latest_version(tmp_path):
    old = feed(entry(1, JUNTA, "2025-01-25T18:00:00.000+01:00", title="Viejo"))
    new = feed(entry(1, JUNTA, "2025-02-01T09:00:00.000+01:00", title="Nuevo"))
    write_zip(tmp_path / "a.zip", new, old)
    got = contracts.read_zips([tmp_path / "a.zip"])
    assert [c["titulo"] for c in got] == ["Nuevo"]


def test_lots_and_no_award():
    xml = feed(
        entry(1, JUNTA, "2025-01-25T18:00:00+01:00",
              awards=(("2025-01-10", "B1", "A", 10, 12), ("2026-02-01", "B2", "B", 20, 24))),
        entry(2, JUNTA, "2025-01-25T18:00:00+01:00", awards=()),
    )
    found = contracts.parse_feed(xml)
    assert len(found[0]["adjudicaciones"]) == 2
    assert found[1]["adjudicaciones"] == []
    out = contracts.rows(found)
    assert [(r["anio"], r["nif"], r["importe_sin_iva"]) for r in out] == [(2025, "B1", 10), (2026, "B2", 20)]
    assert "adjudicaciones" not in out[0] and out[0]["expediente"] == "EXP-1"


def test_unescapes_titles():
    xml = feed(entry(1, JUNTA, "2025-01-25T18:00:00+01:00", title="Instalaci&amp;#243;n"))
    assert contracts.parse_feed(xml)[0]["titulo"] == "Instalación"


def test_tombstone_removes_contract(tmp_path):
    live = feed(entry(1, JUNTA, "2025-01-25T18:00:00.000+01:00"), entry(2, JUNTA, "2025-01-25T18:00:00.000+01:00"))
    stone = feed(f'<at:deleted-entry ref="{BASE}1" when="2025-02-01T10:00:00.000+01:00"/>')
    stale = feed(f'<at:deleted-entry ref="{BASE}2" when="2025-01-01T10:00:00.000+01:00"/>')
    write_zip(tmp_path / "a.zip", live, stone, stale)
    assert [c["expediente"] for c in contracts.read_zips([tmp_path / "a.zip"])] == ["EXP-2"]


def test_save_and_load(tmp_path):
    data = contracts.parse_feed(feed(entry(1, JUNTA, "2025-01-25T18:00:00+01:00")))
    contracts.save(data, tmp_path / "c.json")
    assert contracts.load(tmp_path / "c.json") == data
    assert json.loads((tmp_path / "c.json").read_text())


class FakeFetcher:
    def __init__(self):
        self.requested = []

    def get_bytes(self, url):
        self.requested.append(url)
        return b"zip"


def test_download_names_and_skips_existing(tmp_path):
    (tmp_path / "contratosMenoresPerfilesContratantes_2024.zip").write_bytes(b"old")
    (tmp_path / "contratosMenoresPerfilesContratantes_202601.zip").write_bytes(b"old")
    fetcher = FakeFetcher()
    paths = contracts.download(tmp_path, 2024, date(2026, 3, 5), fetcher=fetcher)
    names = [u.rsplit("_", 1)[1] for u in fetcher.requested]
    assert names == ["2025.zip", "202602.zip", "202603.zip"]
    assert [p.name.rsplit("_", 1)[1] for p in paths] == ["2024.zip", "2025.zip", "202601.zip", "202602.zip", "202603.zip"]
    assert (tmp_path / "contratosMenoresPerfilesContratantes_2024.zip").read_bytes() == b"old"
    assert not list(tmp_path.glob("*.part"))


def test_download_refetches_current_month(tmp_path):
    (tmp_path / "contratosMenoresPerfilesContratantes_202603.zip").write_bytes(b"old")
    _stamp(tmp_path / "contratosMenoresPerfilesContratantes_202603.zip", (2026, 3, 4))
    fetcher = FakeFetcher()
    contracts.download(tmp_path, 2026, date(2026, 3, 5), fetcher=fetcher)
    assert [u.rsplit("_", 1)[1] for u in fetcher.requested] == ["202601.zip", "202602.zip", "202603.zip"]
    assert (tmp_path / "contratosMenoresPerfilesContratantes_202603.zip").read_bytes() == b"zip"


def _stamp(path, when):
    ts = datetime(*when).timestamp()
    os.utime(path, (ts, ts))


def test_download_refetches_months_fetched_while_open(tmp_path):
    early = tmp_path / "contratosMenoresPerfilesContratantes_202601.zip"
    done = tmp_path / "contratosMenoresPerfilesContratantes_202602.zip"
    for p in (early, done):
        p.write_bytes(b"old")
    _stamp(early, (2026, 1, 20))
    _stamp(done, (2026, 3, 1, 0, 0, 1))
    fetcher = FakeFetcher()
    contracts.download(tmp_path, 2026, date(2026, 3, 5), fetcher=fetcher)
    assert [u.rsplit("_", 1)[1] for u in fetcher.requested] == ["202601.zip", "202603.zip"]
    assert early.read_bytes() == b"zip" and done.read_bytes() == b"old"


class MissingYear(FakeFetcher):
    def get_bytes(self, url):
        if url.endswith("_2025.zip"):
            request = httpx.Request("GET", url)
            raise httpx.HTTPStatusError("404", request=request, response=httpx.Response(404, request=request))
        return super().get_bytes(url)


def test_download_skips_unpublished_annual_zip(tmp_path, capsys):
    paths = contracts.download(tmp_path, 2025, date(2026, 1, 2), fetcher=MissingYear())
    assert [p.name.rsplit("_", 1)[1] for p in paths] == ["202601.zip"]
    assert not (tmp_path / "contratosMenoresPerfilesContratantes_2025.zip").exists()
    assert "2025" in capsys.readouterr().out


def test_download_other_http_errors_raise(tmp_path):
    class Broken(FakeFetcher):
        def get_bytes(self, url):
            request = httpx.Request("GET", url)
            raise httpx.HTTPStatusError("500", request=request, response=httpx.Response(500, request=request))

    with pytest.raises(httpx.HTTPStatusError):
        contracts.download(tmp_path, 2025, date(2026, 1, 2), fetcher=Broken())


def test_the_contracting_bodies_come_from_the_town_file():
    from actas import municipality
    from actas.web.pages.contract_parts import BODIES as labels
    bodies = municipality.load().contract_bodies
    assert contracts.BODIES == {name: slug for name, (slug, _) in bodies.items()}
    assert contracts.PREFILTER == tuple(name.encode() for name in bodies)
    assert labels == {"todos": "Todos", "alcaldia": "Alcaldía", "junta-de-gobierno": "Junta de Gobierno"}
