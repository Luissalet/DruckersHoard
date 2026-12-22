"""Changes an agent proposes to an engagement: a date, a scope point, a deliverable, a note."""
from __future__ import annotations

from . import db, engagements, review, texts
from .errors import DruckerError
from .hoard_link import fam_proposals
from .hoard_link.agentkit import AppError
from .models import ITEM_KINDS

FIELDS = ("name", "client_name", "client_ref", "origin", "status", "currency", "budget_min", "budget_max", "notes", "kind")
WORK = ("name", "kind", "due", "hours")
LABELS = {
    "es": {"name": "nombre", "client_name": "cliente", "origin": "origen", "status": "estado", "currency": "moneda", "budget_min": "presupuesto mínimo", "budget_max": "presupuesto máximo",
           "notes": "notas", "kind": "tipo", "due": "fecha de entrega", "hours": "horas", "criteria": "criterios de acabado", "title": "título", "detail": "detalle", "text": "texto", "answer": "respuesta",
           "amount": "importe", "date": "fecha", "@after": "orden", "deliverables": "Entregable", "scope": "Alcance", "milestone": "Hito", "material": "Material", "decision": "Decisión",
           "payment": "Cobro", "assumption": "Supuesto", "question": "Pregunta", "effort": "Horas reales"},
    "en": {"budget_min": "minimum budget", "budget_max": "maximum budget", "client_name": "client", "due": "due date", "criteria": "acceptance criteria", "@after": "order", "deliverables": "Deliverable"},
}


def load(_ctx, key):
    try:
        found = engagements.get(key)
    except DruckerError:
        return None
    own = {kind: [{name: value for name, value in item.items() if name not in ("created", "updated") and (name != "kind" or kind in ("material", "payment"))}
                  for item in found["items"][kind]] for kind in ITEM_KINDS}
    work = [{"id": item["id"], **{name: item[name] for name in WORK}, "criteria": [criterion["text"] for criterion in item["criteria"]]} for item in found["deliverables"]]
    return {**{name: found[name] for name in FIELDS}, "deliverables": work, **own}


def apply(_ctx, ref, value):
    parts, missing = ref.parts, value is fam_proposals.MISSING
    try:
        if len(parts) == 1:
            engagements.save({"id": ref.id, parts[0]: value})
        elif parts[-1] == "@after":
            raise AppError("unsupported", "The order of these items cannot be changed.")
        elif parts[0] == "deliverables":
            if len(parts) == 2 and missing:
                review.delete_deliverable(parts[1])
            elif len(parts) == 2 and review.bring_back(ref.id, parts[1]):
                return f"deliverables/{parts[1]}"
            elif len(parts) == 2:
                with db.connect() as conn:
                    return f"deliverables/{review.insert_deliverable(conn, ref.id, value.get('name'), value.get('kind') or '', value.get('due'), value.get('criteria'), value.get('hours'))}"
            else:
                review.save_deliverable(ref.id, deliverable_id=parts[1], **{parts[2]: value})
        elif len(parts) == 2 and missing:
            engagements.delete_item(ref.id, parts[1])
        elif len(parts) == 2:
            return f"{parts[0]}/{engagements.save_item(ref.id, parts[0], {name: field for name, field in value.items() if name != 'id'})['id']}"
        else:
            engagements.save_item(ref.id, parts[0], {"id": parts[1], parts[2]: value})
    except DruckerError as error:
        raise AppError("invalid", str(error)) from None


def label(doc, path):
    parts = fam_proposals.split_path(path)
    words = {**LABELS["en"], **LABELS["es"]} if (texts.explicit() or "es") == "es" else LABELS["en"]
    word = lambda name: words.get(name, name)
    if len(parts) == 1:
        return word(parts[0])[:1].upper() + word(parts[0])[1:]
    item = next((entry for entry in (doc or {}).get(parts[0], []) if entry["id"] == parts[1]), {})
    title = str(item.get("name") or item.get("title") or item.get("what") or item.get("text") or "")[:60]
    return ", ".join(part for part in (f"{word(parts[0])[:1].upper()}{word(parts[0])[1:]}" + (f" «{title}»" if title else ""), word(parts[2]) if len(parts) > 2 else "") if part)


def create(call):
    store = fam_proposals.Proposals(db.data_dir(), app="drucker", ctx=lambda: None, sandbox=lambda _ctx: db.sandbox())
    store.kind("engagement", load=load, apply=apply, label=label, title=lambda _ctx, key: engagements.get(key)["name"], url=lambda key, _path: f"/#/encargos/{key}")
    store.tools(call=lambda _ctx, name, arguments: call(name, arguments), things=_things, propose=_propose, covers={"engagements", "items", "deliverables", "history"},
                rehearse={"drucker_engagement_save", "drucker_item_save", "drucker_item_delete", "drucker_deliverable_save", "drucker_deliverable_delete", "drucker_breakdown", "drucker_engagement_get"})
    return store


def _propose(_ctx, name, arguments):
    """Taking a deliverable out also takes its versions and comments, which the engagement does not show: it is one change, that can be undone."""
    if name != "drucker_deliverable_delete":
        return None
    about = _things(name, arguments, None)
    return {"uri": about[0], "changes": [{"path": f"deliverables/{arguments['deliverable_id']}", "op": "delete"}]} if about else None


def _things(name, arguments, _result):
    key = arguments.get("engagement_id") or (arguments.get("id") if name == "drucker_engagement_save" else None)
    if not key and arguments.get("deliverable_id"):
        with db.connect() as conn:
            row = conn.execute("SELECT engagement_id FROM deliverables WHERE id=?", (arguments["deliverable_id"],)).fetchone()
        key = row and row[0]
    return [f"hoard://drucker/engagement/{key}"] if key else []
