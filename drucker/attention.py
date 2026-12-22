"""What needs attention now, across every open engagement: one list for the page, the tool and the family calendar."""
from __future__ import annotations

from datetime import date

from . import db, engagements, handoffs

SOON_DAYS = 7
ORDER = ("overdue", "soon", "open", "later")


def _when(due, today, days):
    if not due:
        return None
    left = (date.fromisoformat(due) - today).days
    return "overdue" if left < 0 else "soon" if left <= days else "later"


def _entry(e, kind, object_id, title, page, when="open", due=None, **extra):
    uri_kind = {"revision": "deliverable", "version": "version", "item": "item", "encargos": "engagement"}[page]
    return {"kind": kind, "id": object_id, "title": title, "when": when, "due": due, "engagement_id": e["id"], "engagement": e["name"],
            "client": e["client_name"], "path": f"/#/{page}/{object_id}", "uri": handoffs.address(uri_kind, object_id), **extra}


def _of(e, today, days):
    items = []
    held = e.get("basis")
    for d in e["deliverables"]:
        when = _when(d["due"], today, days)
        latest = d["versions"][-1] if d["versions"] else None
        if d["state"] == "review":
            items.append(_entry(e, "review", latest["id"], f"{d['name']} · v{latest['n']}", "version", when if when == "overdue" else "open", d["due"]))
        elif d["state"] == "changes":
            items.append(_entry(e, "changes", d["id"], d["name"], "revision", when if when == "overdue" else "open", d["due"],
                                note=latest["review"]["note"]))
        elif d["state"] == "pending" and when:
            items.append(_entry(e, "deliverable", d["id"], d["name"], "revision", when, d["due"]))
        elif d["state"] == "accepted" and held and (latest["returned"] or {}).get("status") != "done":
            items.append(_entry(e, "return", latest["id"], f"{d['name']} · v{latest['n']}", "version"))
    if held and held["outdated"]:
        items.append(_entry(e, "basis", e["id"], e["name"], "encargos", count=len(held["outdated"])))
    for m in e["items"]["milestone"]:
        when = _when(m["due"], today, days)
        if m["status"] != "done" and (when or m["status"] in ("late", "blocked")):
            items.append(_entry(e, "milestone", m["id"], m["title"], "item", "overdue" if m["status"] == "late" else when or "open", m["due"], status=m["status"]))
    for q in e["items"]["question"]:
        if q["status"] == "open":
            items.append(_entry(e, "question", q["id"], q["text"], "item"))
    for p in e["items"]["payment"]:
        if p["status"] == "paid":
            continue
        when = "overdue" if p["status"] == "overdue" else _when(p["date"], today, days)
        if when or p["status"] == "issued":
            items.append(_entry(e, "payment", p["id"], p["title"], "item", when or "open", p["date"], status=p["status"],
                                amount=p["amount"], currency=p["currency"]))
    return items


def attention(days=SOON_DAYS, include_later=False):
    """Overdue and near dates, versions to review, changes asked for, results to send back, changed proofs, questions and
    payments of every engagement that is not closed. Nothing is written; overdue is worked out from the stored date."""
    today = date.today()
    items = []
    listed = [e["id"] for e in engagements.list_engagements() if e["status"] != "closed"]
    with db.connect() as conn:
        for engagement_id in listed:
            items += _of(engagements.read(conn, engagement_id), today, days)
    if not include_later:
        items = [i for i in items if i["when"] != "later"]
    items.sort(key=lambda i: (ORDER.index(i["when"]), i["due"] or "9999", i["title"]))
    owed = {}
    for i in items:
        if i["kind"] == "payment" and i["amount"]:
            owed[i["currency"]] = round(owed.get(i["currency"], 0) + i["amount"], 2)
    counts = {w: sum(i["when"] == w for i in items) for w in ORDER if any(i["when"] == w for i in items)}
    return {"today": today.isoformat(), "days": days, "items": items, "counts": counts, "payments": owed}


AGENDA = {"deliverable": "delivery", "review": "review", "changes": "delivery", "milestone": "deadline", "payment": "deadline"}


def agenda(date_from, date_to, sphere):
    """Dated work for the family calendar; the engagement office belongs to the work sphere."""
    if sphere and sphere != "work":
        return []
    out = []
    for i in attention((date_to - date.today()).days if date_to > date.today() else 0, include_later=True)["items"]:
        if i["kind"] not in AGENDA or not i["due"] or not date_from <= date.fromisoformat(i["due"]) <= date_to:
            continue
        amount = f"{i['amount']:g} {i['currency']}" if i.get("amount") else ""
        out.append({"id": f"drucker:{i['kind']}:{i['id']}", "title": i["title"], "start": i["due"], "all_day": True, "kind": AGENDA[i["kind"]],
                    "priority": "high" if i["when"] == "overdue" else "normal", "url": i["uri"], "sphere": "work",
                    "detail": " · ".join(x for x in (i["engagement"], amount) if x and x != i["title"])})
    return out

