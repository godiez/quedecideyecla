"""Reader for any page that links the minutes as PDFs: the date and the number come from the link text or the
file name («Acta nº 12, sesión del 3 de marzo de 2024», «acta_12_03-03-2024.pdf», «2024-03-03_pleno.pdf»).
Calls, agendas and other papers are skipped. It is a starting point: a council with its own way of naming
files will need its own reader (see yecla.py)."""
import html
import re
from urllib.parse import unquote, urljoin

from actas.listing import MONTHS, MinutesLink, iso

_LINK = re.compile(r'<a\b[^>]*href="([^"]+?\.pdf(?:\?[^"]*)?)"[^>]*>(.*?)</a>', re.S | re.I)
_SKIP = re.compile(r"convocatoria|orden[_ .-]+del[_ .-]+d[ií]a|arqueo|liquidaci|anuncio|edicto|extracto", re.I)
_TEXT_DATE = re.compile(r"(\d{1,2})\s+de\s+([a-záéíóú]+)\s+de\s+(\d{4})", re.I)
_DATES = [  # most to least certain: a four-digit year first
    (re.compile(r"(?<!\d)(\d{4})[-/._](\d{1,2})[-/._](\d{1,2})(?!\d)"), "ymd"),
    (re.compile(r"(?<!\d)(\d{1,2})[-/._](\d{1,2})[-/._](\d{4})(?!\d)"), "dmy"),
    (re.compile(r"(?<!\d)(\d{1,2})[-/._](\d{1,2})[-/._](\d{2})(?!\d)"), "dmy"),
]
_NUMBER = re.compile(r"(?:\bn[ºo°]?\s*\.?|\bn[uú]m(?:ero)?\.?|\bsesi[oó]n|\bacta)[\s_.-]*(\d{1,3})(?!\d)(?!\s+de\s)",
                     re.I)


def _date(text: str) -> tuple[str | None, tuple[int, int]]:
    for m in _TEXT_DATE.finditer(text):
        if (month := MONTHS.get(m.group(2).lower())) and (when := iso(m.group(3), month, m.group(1))):
            return when, m.span()
    for rx, order in _DATES:
        for m in rx.finditer(text):
            parts = dict(zip(order, m.groups()))
            if when := iso(parts["y"], parts["m"], parts["d"]):
                return when, m.span()
    return None, (0, 0)


def _session(text: str) -> tuple[str | None, int | None]:
    when, (start, end) = _date(text)
    # The day of the date is not the number: «acta 03-03-2024».
    number = next((int(m.group(1)) for m in _NUMBER.finditer(text) if not start <= m.start(1) < end), None)
    return when, number


def session_from_filename(filename: str) -> tuple[str | None, int | None]:
    return _session(filename or "")


def looks_like_call(filename: str) -> bool:
    return bool(_SKIP.search(filename or ""))


def parse_listing(page_html: str, base_url: str, kind: str) -> list[MinutesLink]:
    out, seen = [], set()
    for link in _LINK.finditer(page_html):
        href, inner = link.groups()
        url = urljoin(base_url, html.unescape(href))
        name = unquote(url.split("?", 1)[0].rsplit("/", 1)[-1])
        text = " ".join(re.sub(r"<[^>]+>", " ", html.unescape(inner)).split())
        if url in seen or _SKIP.search(text) or _SKIP.search(name):
            continue
        from_text, from_name = _session(text), _session(name)
        when, number = from_text[0] or from_name[0], from_text[1] or from_name[1]
        if when is None and number is None:
            continue
        seen.add(url)
        out.append(MinutesLink(kind, url, when, number, text or name))
    return out
