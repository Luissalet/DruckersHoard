"""The commercial answer to a scope request, written into the decision log, and the report of accepted change orders.

When a comparison shows a request outside the agreement the owner picks one of the options (include it, change order with its
range, defer it, specify it first). ``decide`` turns that pick into a decision of the engagement (what, why, who, date, the hours
and money range that were on the table) and, for include and change order, into an agreed scope item marked as a change. The
report lists the change orders in force: when a request was decided more than once, only the latest decision counts."""
from __future__ import annotations

from datetime import date as _date

from . import db, engagements, review, scope, texts
from .errors import err
from .models import OPTIONS


def _range(h):
    return f"{h['min']:g}-{h['max']:g} h" if h["min"] != h["max"] else f"{h['min']:g} h"


def _hours(value):
    if value in (None, ""):
        return None
    return scope._given_hours(value)


def _money(value):
    if value in (None, "", {}):
        return None
    if isinstance(value, dict) and all(isinstance(value.get(k), (int, float)) and not isinstance(value.get(k), bool) for k in ("min", "max")) \
            and 0 <= value["min"] <= value["max"]:
        return {"min": value["min"], "max": value["max"], "currency": str(value.get("currency") or "EUR").upper()}
    raise err("e.money")


@texts.localized
def decide(engagement_id, request, option, hours=None, money=None, why="", who="", date=None, add_to_scope=True,
           affected_versions=None):
    """Record the option chosen for ``request``. Returns the decision, the scope item it created (if any) and a summary line."""
    request = (request or "").strip()
    if not request:
        raise err("e.request_text")
    if option not in OPTIONS:
        raise err("e.option", options=", ".join(OPTIONS))
    hours, money = _hours(hours), _money(money)
    if option == "change_order" and hours is None:
        raise err("e.co_hours")
    rng = f" ({_range(hours)})" if hours else ""
    body = {"what": texts.tr("d.what." + option, request=request.rstrip(".;"), rng=rng), "why": (why or "").strip(), "who": (who or "").strip(),
            "date": date or _date.today().isoformat(), "option": option, "request": request}
    if hours:
        body["hours"] = hours
    if money:
        body["money"] = money
    versions = [] if affected_versions is None else affected_versions
    if not isinstance(versions, list) or not all(isinstance(v, str) and v for v in versions):
        raise err("e.affected_versions")
    if versions and option not in ("include", "change_order"):
        raise err("e.affected_versions")
    with db.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        engagements._require(conn, engagement_id)
        selected = []
        for vid in dict.fromkeys(versions):
            version = conn.execute("""SELECT v.* FROM versions v JOIN deliverables d ON d.id=v.deliverable_id
                                      WHERE v.id=? AND d.engagement_id=?""", (vid, engagement_id)).fetchone()
            if not version:
                raise err("e.affected_versions")
            latest = conn.execute("SELECT MAX(n) FROM versions WHERE deliverable_id=?", (version["deliverable_id"],)).fetchone()[0]
            if version["n"] != latest:
                raise err("e.version_changed")
            selected.append(version)

        def save(kind, data):
            key = engagements._save_item(conn, engagement_id, kind, data)
            saved = conn.execute("SELECT body FROM items WHERE id=?", (key,)).fetchone()
            return {"id": key, "kind": kind, **db.loads(saved["body"])}

        decision = save("decision", body)
        item = None
        if add_to_scope and option in ("include", "change_order"):
            have = {scope.fold(i["title"]) for i in engagements._items(conn, engagement_id, "scope")}
            if scope.fold(request) not in have:
                item = save("scope", {"title": request, "status": "agreed", "origin": "change",
                                      "detail": texts.tr("d.scope_detail." + option, rng=_range(hours) if hours else "")})
        comments = []
        for version in selected:
            cid = review._insert_comment(conn, version, body["what"], body["who"])
            conn.execute("INSERT INTO decision_reviews(decision_id,comment_id) VALUES(?,?)", (decision["id"], cid))
            comments.append({"version_id": version["id"], "comment_id": cid})
    return {"decision": decision, "scope_item": item, "summary": texts.tr("d.done." + option, request=request, rng=rng),
            "reviews": comments}


def _affected(e):
    def reference(v):
        return {key: v[key] for key in ("id", "n", "sha256", "hash_source")}

    versions = {v["id"]: (d, v) for d in e["deliverables"] for v in d["versions"]}
    result = {}
    with db.connect() as conn:
        for row in conn.execute("""SELECT r.decision_id, c.* FROM decision_reviews r
                                  JOIN comments c ON c.id=r.comment_id JOIN items i ON i.id=r.decision_id
                                  WHERE i.engagement_id=? ORDER BY r.rowid""", (e["id"],)):
            if row["version_id"] not in versions:
                continue
            delivery, initial = versions[row["version_id"]]
            latest = delivery["versions"][-1]
            status = row["status"]
            if status == "open":
                status = "pending_update" if latest["id"] == initial["id"] else "pending_review"
            fixed = versions.get(row["fixed_in_version_id"])
            result.setdefault(row["decision_id"], []).append({
                "deliverable_id": delivery["id"], "name": delivery["name"], "comment_id": row["id"],
                "status": status, "initial": reference(initial), "latest": reference(latest),
                "fixed_in": reference(fixed[1]) if fixed else None})
    return result


def _sum_hours(rows):
    return {"min": round(sum(r["hours"]["min"] for r in rows if r.get("hours")), 1), "max": round(sum(r["hours"]["max"] for r in rows if r.get("hours")), 1)}


def _row(d):
    return {"decision_id": d["id"], "request": d.get("request") or d["what"], "option": d["option"], "hours": d.get("hours"), "money": d.get("money"),
            "date": d.get("date"), "who": d.get("who", ""), "why": d.get("why", ""), "what": d["what"]}


@texts.localized
def change_orders(engagement_id, fmt="json"):
    """Change orders accepted for the engagement, with the range and the decision taken, plus what was included, deferred or
    sent to be specified. ``fmt`` md adds the same report as Markdown in ``content``."""
    if fmt not in ("json", "md"):
        raise err("e.format_json_md")
    e = engagements.get(engagement_id)
    affected = _affected(e)
    latest, older = {}, []
    for d in e["items"]["decision"]:
        if not d.get("option"):
            continue
        key = scope.fold(d.get("request") or d["what"])
        if key in latest:
            older.append({**_row(latest[key]), "superseded_by": d["id"]})
        latest[key] = d
    rows = [_row(d) for d in latest.values()]
    for row in rows + older:
        row["affected"] = affected.get(row["decision_id"], [])
    accepted = [r for r in rows if r["option"] == "change_order"]
    other = {o: [r for r in rows if r["option"] == o] for o in ("include", "defer", "specify")}
    money = {}
    for r in accepted:
        if r["money"]:
            m = money.setdefault(r["money"]["currency"], {"min": 0.0, "max": 0.0})
            m["min"] += r["money"]["min"]
            m["max"] += r["money"]["max"]
    targets = [{"name": d["name"], "deliverable_id": d["id"], "version_id": d["versions"][-1]["id"],
                "n": d["versions"][-1]["n"], "sha256": d["versions"][-1]["sha256"]}
               for d in e["deliverables"] if d["versions"]]
    out = {"engagement_id": e["id"], "engagement": e["name"], "currency": e["currency"], "change_orders": accepted,
           "review_targets": targets,
           "totals": {"count": len(accepted), "hours": _sum_hours(accepted),
                      "money": {c: {"min": round(v["min"], 2), "max": round(v["max"], 2)} for c, v in money.items()},
                      "money_complete": all(r["money"] for r in accepted)},
           "included": other["include"], "deferred": other["defer"], "to_specify": other["specify"], "superseded": older,
           "budget": {"min": e["budget_min"], "max": e["budget_max"], "currency": e["currency"]}}
    if fmt == "md":
        out["content"] = _markdown(out)
    return out


def _line(r, suffix=""):
    bits = [f"**{r['request'].rstrip('.;')}**"]
    if r["hours"]:
        bits.append(_range(r["hours"]))
    if r["money"]:
        bits.append(f"{r['money']['min']:g}-{r['money']['max']:g} {r['money']['currency']}")
    meta = [x for x in (r["date"], r["who"]) if x]
    line = "- " + " · ".join(bits) + (f" ({', '.join(meta)})" if meta else "")
    line += (f" — {r['why']}" if r["why"] else "") + suffix
    for part in r["affected"]:
        state = texts.tr("d.rep." + part["status"])
        if part["fixed_in"]:
            state += f" v{part['fixed_in']['n']}"
        versions = f"v{part['initial']['n']}"
        if part["latest"]["id"] != part["initial"]["id"]:
            versions += f" → v{part['latest']['n']}"
        line += f"\n  - {part['name']} · {versions} · {state}"
    return line


def _markdown(o):
    lines = [f"# {texts.tr('d.rep.title', name=o['engagement'])}", "", f"_{texts.tr('d.rep.note')}_", "", f"## {texts.tr('d.rep.accepted')}", ""]
    lines += [_line(r) for r in o["change_orders"]] or [texts.tr("d.rep.none")]
    t = o["totals"]
    if o["change_orders"]:
        total = f"{texts.tr('d.rep.total')}: {t['count']} · {_range(t['hours'])}"
        for cur, m in t["money"].items():
            total += f" · {m['min']:g}-{m['max']:g} {cur}"
        if t["money"] and not t["money_complete"]:
            total += f" ({texts.tr('d.rep.partial')})"
        lines += ["", f"**{total}**"]
    for key, title in (("included", "d.rep.included"), ("deferred", "d.rep.deferred"), ("to_specify", "d.rep.specify")):
        if o[key]:
            lines += ["", f"## {texts.tr(title)}", ""] + [_line(r) for r in o[key]]
    if o["superseded"]:
        lines += ["", f"## {texts.tr('d.rep.superseded')}", ""] + [_line(r, f" [{texts.tr('d.opt.' + r['option'])}]") for r in o["superseded"]]
    return "\n".join(lines) + "\n"
