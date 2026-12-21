"""Engagements and deliverables as things the rest of the family can see, take and convert."""
from __future__ import annotations

from pathlib import Path

from . import db, engagements, review
from .errors import DruckerError
from .hoard_link import fam_materials as fm

STATUS = {"lead": "posible", "active": "activo", "paused": "en pausa", "closed": "cerrado"}
STATES = {"pending": "por hacer", "review": "por revisar", "changes": "con cambios pedidos", "accepted": "aceptado"}


def _day(value) -> str:
    return f"{value[8:10]}/{value[5:7]}" if value else ""


def latest_file(deliverable) -> Path | None:
    for version in reversed(deliverable["versions"]):
        path = review.local_path(version["file_ref"])
        if path and path.is_file():
            return path
    return None


def things(q):
    found = []
    if q.wants("engagement"):
        rows = engagements.list_engagements(None, None)
        for row in rows if not q.id else [row for row in rows if row["id"] == q.id]:
            work = row["deliverables"]
            facts = [row["client_name"], STATUS[row["status"]], f"{work['accepted']} de {work['total']} entregables aceptados" if work["total"] else "", f"entrega el {_day(work['next_due'])}" if work["next_due"] else ""]
            found.append(fm.thing("engagement", row["id"], row["name"], created=row["created"], updated=row["updated"], summary=", ".join(fact for fact in facts if fact)))
    if q.wants("deliverable"):
        with db.connect() as conn:
            sql = "SELECT d.*, e.name AS engagement, e.updated AS touched FROM deliverables d JOIN engagements e ON e.id = d.engagement_id"
            rows = conn.execute(sql + (" WHERE d.id = ?" if q.id else " ORDER BY e.updated DESC, d.rowid DESC LIMIT 1000"), (q.id,) if q.id else ()).fetchall()
            for row in rows:
                item = review.public_deliverable(conn, row)
                last = item["versions"][-1] if item["versions"] else None
                path = latest_file(item)
                kind = fm.type_of_file(path) if path else ""
                facts = [STATES[item["state"]], f"versión {item['latest']}" if last else "", f"para el {_day(item['due'])}" if item["due"] else ""]
                found.append(fm.thing("deliverable", item["id"], item["name"], created=row["created"], updated=last["created"] if last else row["created"],
                                      revision=f"{item['latest'] or 0}-{item['state']}-{(last or {}).get('sha256') or ''}"[:40], summary=", ".join(fact for fact in facts if fact),
                                      project={"uri": f"hoard://drucker/engagement/{item['engagement_id']}", "title": row["engagement"]},
                                      formats=([kind] if kind else []) + ["text/markdown", "task/json"]))
    return found


def _get(ref):
    try:
        return engagements.get(ref.id) if ref.kind == "engagement" else review.desk(ref.id)
    except DruckerError:
        return None


def tasks(engagement) -> list[dict]:
    """What is left to do, with its date and the hours it takes: what a planner needs."""
    rows = [{"title": item["name"], "due": item["due"], "hours": item["hours"], "state": "accepted" if item["state"] == "accepted" else "open",
             "uri": f"hoard://drucker/deliverable/{item['id']}"} for item in engagement["deliverables"]]
    rows += [{"title": item["title"], "due": item["due"], "state": "done" if item["status"] == "done" else "open", "uri": f"hoard://drucker/item/{item['id']}"}
             for item in engagement["items"]["milestone"] if item["due"]]
    return [{key: value for key, value in row.items() if value is not None} for row in rows if row["state"] == "open"]


def _facts(*rows):
    return fm.facts([{"label": {"es": es, "en": en}, "value": str(value)} for es, en, value in rows if value not in (None, "")])


def _budget(found) -> str:
    values = [f"{value:,.0f}".replace(",", ".") for value in (found["budget_min"], found["budget_max"]) if value is not None]
    return f"{' a '.join(values)} {found['currency']}" if values else ""


def preview(ref):
    found = _get(ref)
    if not found:
        return None
    if ref.kind == "deliverable":
        path = latest_file(found)
        kind = fm.type_of_file(path) if path else ""
        blocks = []
        if kind == "document/pdf":
            blocks.append(fm.document(path))
        elif kind.startswith("image/"):
            blocks.append(fm.image(path, alt=found["name"]))
        elif kind == "mesh/stl" or kind == "mesh/glb":
            blocks.append(fm.mesh(path))
        elif kind == "table/csv":
            blocks.append(fm.table_file(path))
        elif kind and fm.is_textual(kind):
            blocks.append(fm.text(path.read_text(encoding="utf-8", errors="replace"), format="markdown" if kind == "text/markdown" else "plain"))
        last = found["versions"][-1] if found["versions"] else None
        met = set((last or {}).get("review") and last["review"]["checked"] or [])
        blocks.append(_facts(("Estado", "State", STATES[found["state"]]), ("Entrega", "Due", _day(found["due"])), ("Versión", "Version", last and last["n"])))
        if found["criteria"]:
            blocks.append(fm.table(["Criterio", ""], [[item["text"], "cumple" if item["id"] in met else ""] for item in found["criteria"]]))
        return blocks
    rows = [[item["name"], STATES[item["state"]], _day(item["due"]), f"{item['hours']:g} h" if item["hours"] else ""] for item in found["deliverables"]]
    return [_facts(("Cliente", "Client", found["client_name"]), ("Estado", "Status", STATUS[found["status"]]), ("Presupuesto", "Budget", _budget(found))),
            *([fm.table(["Entregable", "Estado", "Entrega", "Horas"], rows)] if rows else []), *([fm.text(found["origin"])] if found["origin"] else [])]


def report(ref, found) -> str:
    if ref.kind == "deliverable":
        lines = [f"# {found['name']}", "", f"{STATES[found['state']].capitalize()}." + (f" Entrega el {_day(found['due'])}." if found["due"] else ""), ""]
        lines += [f"- {item['text']}" for item in found["criteria"]]
        lines += ["", *(f"- v{item['version']}, {item['author'] or 'sin autor'}: {item['text']}" for item in found["comments"])] if found["comments"] else []
        return "\n".join(lines) + "\n"
    lines = [f"# {found['name']}", "", *(f"{name}: {value}  " for name, value in (("Cliente", found["client_name"]), ("Estado", STATUS[found["status"]]), ("Presupuesto", _budget(found))) if value), ""]
    if found["origin"]:
        lines += [found["origin"], ""]
    if found["deliverables"]:
        lines += ["## Entregables", "", *(f"- {item['name']}: {STATES[item['state']]}" + (f", para el {_day(item['due'])}" if item["due"] else "") + (f", {item['hours']:g} h" if item["hours"] else "") for item in found["deliverables"]), ""]
    for kind, title, field in (("scope", "Alcance", "title"), ("milestone", "Hitos", "title"), ("assumption", "Supuestos", "text"), ("question", "Preguntas", "text"), ("decision", "Decisiones", "what")):
        rows = [item for item in found["items"][kind] if item.get("status") != "dropped"]
        if rows:
            lines += [f"## {title}", "", *(f"- {item[field]}" + (f", {_day(item['due'])}" if item.get("due") else "") + (f": {item['answer']}" if item.get("answer") else "") for item in rows), ""]
    return "\n".join(lines).rstrip() + "\n"


def material(ref, type):
    found = _get(ref)
    if not found:
        return None
    if type == "task/json":
        rows = tasks(found) if ref.kind == "engagement" else [{"title": found["name"], "due": found["due"], "hours": found["hours"], "uri": f"hoard://drucker/deliverable/{found['id']}"}]
        return fm.data({"title": found["name"], "tasks": rows}, type)
    if type == "text/markdown":
        path = latest_file(found) if ref.kind == "deliverable" else None
        return fm.file(path) if path and fm.type_of_file(path) == type else fm.content(report(ref, found), type)
    if type == "data/json":
        return fm.data(found)
    path = latest_file(found) if ref.kind == "deliverable" else None
    return fm.file(path) if path and fm.type_of_file(path) == type else None


def install(app):
    fm.install_fastapi(app, "drucker", things=things, preview=preview, material=material)
