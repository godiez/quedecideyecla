from collections import Counter, defaultdict
from dataclasses import dataclass, field

from actas.money import CASE_FILE, key
from actas.web.fmt import BODY, slug


@dataclass
class Links:
    entity: dict[str, str] = field(default_factory=dict)
    new_entities: dict[str, dict] = field(default_factory=dict)
    decisions: dict[str, list[str]] = field(default_factory=dict)
    contracts_by_decision: dict[str, list[dict]] = field(default_factory=dict)
    by_entity: dict[str, list[dict]] = field(default_factory=dict)
    decision_labels: dict[str, str] = field(default_factory=dict)

    def nif(self, slug: str) -> str:
        return next((r["nif"] for r in self.by_entity.get(slug, ()) if r.get("nif")), "")


def _link_entities(companies: dict[str, list[dict]], archive) -> Links:
    by_name = defaultdict(set)
    for slug_, history in archive.entities.items():
        by_name[key(history.name)].add(slug_)
    taken = set(archive.entities)
    links = Links()
    for clave in sorted(companies):
        names = Counter(r["adjudicatario"].strip() for r in companies[clave] if (r.get("adjudicatario") or "").strip())
        matches = set().union(*(by_name.get(key(n), set()) for n in names))
        if len(matches) == 1 and all(len(by_name.get(key(n), ())) <= 1 for n in names):
            links.entity[clave] = next(iter(matches))
            continue
        name = min(names, key=lambda n: (-names[n], n)) if names else clave
        base = slug(name)
        new, n = base, 1
        while new in taken:
            n += 1
            new = f"{base}-{n}"
        taken.add(new)
        nif = next((r["nif"] for r in companies[clave] if r.get("nif")), "")
        links.entity[clave] = new
        links.new_entities[new] = {"nombre": name, "nif": nif, "clave": clave}
    return links


def link(rows: list[dict], archive) -> Links:
    companies = defaultdict(list)
    # Privacy: a particular gets no entity page, so its rows are never linked to an entity or a decision.
    for r in rows:
        if not r.get("particular"):
            companies[r["clave"]].append(r)
    links = _link_entities(companies, archive)
    by_case = defaultdict(list)
    for d in archive.decisions.values():
        for token in dict.fromkeys(CASE_FILE.findall(d.case_file or "")):
            by_case[token].append(d.slug)
        s = archive.sessions[d.session_doc]
        links.decision_labels[d.slug] = f"{BODY.get(s.body, s.body)}, {s.date.strftime('%d/%m/%Y')}"
    for r in rows:
        if r.get("particular"):
            continue
        links.by_entity.setdefault(links.entity[r["clave"]], []).append(r)
        token = "".join((r.get("expediente") or "").split()).upper()
        for slug_ in by_case.get(token, ()):
            links.decisions.setdefault(r["id"], []).append(slug_)
            links.contracts_by_decision.setdefault(slug_, []).append(r)
    return links
