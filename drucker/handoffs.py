"""Family deliveries: a decision arrives as an engagement, its documents as versions, and the reviewed result goes back.

The engagement keeps the decision and every quoted proof with the revision that was cited. Each proof can be opened in the
app that owns it and compared with what that app holds now, so a corrected source shows which work rests on an older text."""
from __future__ import annotations

from datetime import date as _date
from hashlib import sha256
from typing import Literal
from urllib.parse import quote

from pydantic import BaseModel, Field, ValidationError

from . import db, engagements, links, review, texts
from .errors import DruckerError, err, not_found
from .hoard_link import fam_open

RETURN_TOOL = "decision_receive_delivery"
STATUS_TOOL = "family_reference_status"
CURRENT = ("current", "kept")


class Ref(BaseModel):
    uri: str
    revision: str
    locator: str | None = None


class Quote(BaseModel):
    source: Ref
    excerpt: str


class Scope(BaseModel):
    sphere: str
    project: str | None = None
    world: str | None = None


class DecisionWork(BaseModel):
    decision: Quote
    deliverable: str = Field(min_length=1)
    due: _date
    criteria: list[str] = []
    evidence: list[Quote] = []


class DeliveryRevision(BaseModel):
    engagement: Ref
    document: Ref
    criteria: list[str] = []


class Envelope(BaseModel):
    v: Literal[1]
    request_id: str = Field(min_length=1)
    flow_id: str
    origin: Ref
    scope: Scope
    project: Ref


class DecisionEnvelope(Envelope):
    payload: DecisionWork


class RevisionEnvelope(Envelope):
    payload: DeliveryRevision


def digest(value) -> str:
    return sha256(db.dumps(value).encode("utf-8")).hexdigest()


def failed(request_id, code, retryable=False):
    return {"status": "failed", "request_id": request_id, "code": code, "retryable": retryable}


def address(kind, object_id):
    return f"hoard://drucker/{kind}/{quote(object_id, safe='')}"


def engagement_ref(conn, engagement_id):
    row = conn.execute("SELECT updated FROM engagements WHERE id=?", (engagement_id,)).fetchone()
    return {"uri": address("engagement", engagement_id), "revision": row["updated"]}


def version_ref(version):
    return {"uri": address("version", version["id"]), "revision": version["sha256"] or version["id"]}


# ---- receiving
class Refused(Exception):
    pass


def _receive(model, operation, arguments, write):
    """One delivery per request id: the same content gets the same answer, other content under the same id is refused."""
    try:
        message = model.model_validate(arguments).model_dump(mode="json", exclude_none=True)
    except ValidationError as error:
        first = error.errors()[0]
        raise DruckerError(".".join(str(p) for p in first["loc"]) + ": " + (texts.pyd(first["type"]) if texts.cur() == "es" else first["msg"])) from None
    request_id = message["request_id"]
    fingerprint = digest([operation, message])
    try:
        with db.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            saved = conn.execute("SELECT fingerprint, response FROM deliveries WHERE request_id=?", (request_id,)).fetchone()
            if saved:
                return db.loads(saved["response"]) if saved["fingerprint"] == fingerprint else failed(request_id, "request_mismatch")
            result, outputs, details = write(conn, message)
            response = {"status": "done", "request_id": request_id, "result": result, "outputs": outputs, "details": details}
            conn.execute("INSERT INTO deliveries(request_id,fingerprint,response,created) VALUES(?,?,?,?)",
                         (request_id, fingerprint, db.dumps(response), db.now()))
            return response
    except Refused as error:
        return failed(request_id, str(error))


def delivery_get(request_id):
    with db.connect() as conn:
        saved = conn.execute("SELECT response FROM deliveries WHERE request_id=?", (request_id,)).fetchone()
    return db.loads(saved["response"]) if saved else {"status": "missing", "request_id": request_id}


def engagement_from_decision(arguments):
    def write(conn, message):
        work = message["payload"]
        name = " ".join(work["deliverable"].split())[:200]
        statement = work["decision"]["excerpt"].strip()
        engagement_id = engagements.insert(conn, {"name": name, "origin": statement[:2000], "status": "active"})
        engagements._save_item(conn, engagement_id, "decision", {"what": statement.splitlines()[0][:1000] if statement else name,
                                                                 "date": _date.today().isoformat()})
        deliverable_id = review.insert_deliverable(conn, engagement_id, name, due=work["due"], criteria=work.get("criteria"))
        base = {key: message[key] for key in ("request_id", "flow_id", "origin", "scope", "project")}
        base.update(decision=work["decision"], evidence=work.get("evidence", []))
        conn.execute("INSERT INTO bases(engagement_id,body) VALUES(?,?)", (engagement_id, db.dumps(base)))
        db.log(conn, engagement_id, "create", "engagement", engagement_id, "h.received", {"n": len(base["evidence"])})
        output = {"uri": address("deliverable", deliverable_id), "revision": deliverable_id}
        return engagement_ref(conn, engagement_id), [output], {"path": f"/#/encargos/{engagement_id}", "deliverable": output}

    return _receive(DecisionEnvelope, "engagement_from_decision", arguments, write)


def _file_ref(document):
    """The version keeps a pointer to the family document: Atlas files as Atlas pointers, anything else by its address."""
    target = fam_open.parse(document["uri"])
    if not target:
        raise Refused("document_reference_expected")
    if (target["app"], target["kind"]) == ("atlas", "file"):
        return {"kind": "atlas", "ref": target["uri"], "atlas": {"app": "atlas", "id": target["id"], "label": ""},
                "revision": document["revision"]}
    locator = document.get("locator") or target["locator"]
    return {"kind": "hoard", "ref": target["uri"] + ("#" + quote(locator, safe=":/-") if locator else ""), "revision": document["revision"]}


def _target_deliverable(conn, engagement, criteria):
    """The deliverable a new document belongs to: the one addressed, the one with the same criteria, or the next still open."""
    target = fam_open.parse(engagement["uri"])
    if not target or target["app"] != "drucker" or target["kind"] not in ("engagement", "deliverable"):
        raise Refused("engagement_reference_expected")
    column = "engagement_id" if target["kind"] == "engagement" else "id"
    found = [review.public_deliverable(conn, row) for row in
             conn.execute(f"SELECT * FROM deliverables WHERE {column}=? ORDER BY rowid", (target["id"],))]
    if not found:
        raise Refused("engagement_missing")
    locator = engagement.get("locator") or target["locator"] or ""
    chosen = [d for d in found if locator == "deliverable:" + d["id"]]
    wanted = {" ".join(text.split()).casefold() for text in criteria}
    chosen = chosen or [d for d in found if wanted and wanted <= {c["text"].casefold() for c in d["criteria"]}]
    pending = [d for d in found if d["state"] != "accepted"]
    return (chosen or sorted(pending, key=lambda d: d["due"] or "9999") or found)[0]


def attach_delivery_revision(arguments):
    def write(conn, message):
        work = message["payload"]
        criteria = [text for text in work.get("criteria", []) if text.strip()]
        deliverable = _target_deliverable(conn, work["engagement"], criteria)
        document = work["document"]
        known = {c["text"].casefold() for c in deliverable["criteria"]}
        added = [text for text in criteria if " ".join(text.split()).casefold() not in known]
        if added:
            review.set_brief(conn, deliverable["id"], criteria=[*deliverable["criteria"], *added])
        revision = document["revision"].lower()
        is_hash = len(revision) == 64 and all(c in "0123456789abcdef" for c in revision)
        version = review.insert_version(conn, deliverable["id"], _file_ref(document), revision if is_hash else None,
                                        "declared" if is_hash else "none", "")
        result = {"uri": address("deliverable", deliverable["id"]), "locator": f"version:{version['n']}", "revision": version["id"]}
        return result, [version_ref(version)], {"path": f"/#/version/{version['id']}", "version": version["n"]}

    return _receive(RevisionEnvelope, "attach_delivery_revision", arguments, write)


# ---- what the engagement rests on
def _base(conn, engagement_id):
    row = conn.execute("SELECT body FROM bases WHERE engagement_id=?", (engagement_id,)).fetchone()
    return db.loads(row["body"]) if row else None


def _proofs(base):
    """The decision first, then its evidence: the position is the address of each proof."""
    return [base["decision"], *base["evidence"]]


def open_address(source):
    locator = source.get("locator")
    return source["uri"] + ("#" + quote(locator, safe=":/-") if locator else "")


def basis(conn, engagement_id):
    """The received decision and its proofs with the result of the last check, ready to show."""
    base = _base(conn, engagement_id)
    if not base:
        return None
    states = (base.get("check") or {}).get("states") or []
    items = []
    for position, proof in enumerate(_proofs(base)):
        state = states[position] if position < len(states) else {}
        items.append({"position": position, "role": "evidence" if position else "decision", "excerpt": proof["excerpt"],
                      "source": proof["source"], "address": open_address(proof["source"]),
                      "state": state.get("state", "unchecked"), "current_revision": state.get("current_revision"),
                      **({"current_excerpt": state["current_excerpt"]} if state.get("current_excerpt") else {}),
                      **({"accepted": proof["accepted"]} if proof.get("accepted") else {})})
    return {"items": items, "checked": (base.get("check") or {}).get("at"), "origin": base["origin"], "project": base["project"],
            "outdated": [i["position"] for i in items if i["state"] in ("changed", "missing")]}


def _ask(app, proofs):
    """What the owner app holds now for each quoted proof, in the same order."""
    if app == "atlas":
        out = []
        for proof in proofs:
            target = fam_open.parse(proof["source"]["uri"])
            live = links.atlas_file(target["id"])
            if live["state"] in ("missing", "not_found"):
                out.append({"state": "missing"})
            elif live["state"] != "ok":
                out.append({"state": "unavailable"})
            else:
                same = (live["sha256"] or "") == proof["source"]["revision"].lower()
                out.append({"state": "current" if same else "changed", "current_revision": live["sha256"]})
        return out
    answer = links.call(app, STATUS_TOOL, {"quotes": [{"source": p["source"], "excerpt": p["excerpt"]} for p in proofs]}, 20)
    items = (answer.get("data") or {}).get("items") if answer.get("ok") else None
    if not isinstance(items, list) or len(items) != len(proofs):
        state = "unsupported" if answer.get("kind") == "tool_missing" else "unavailable"
        return [{"state": state} for _ in proofs]
    return [{key: item[key] for key in ("state", "current_revision", "current_locator", "current_excerpt") if item.get(key)} for item in items]


def check_basis(engagement_id):
    """Compare every proof with its owner app now and keep the answer. An app that is stopped leaves the last known state."""
    with db.connect() as conn:
        base = _base(conn, engagement_id)
    if not base:
        raise not_found("e.no_basis")
    proofs = _proofs(base)
    by_app = {}
    for position, proof in enumerate(proofs):
        target = fam_open.parse(proof["source"]["uri"])
        by_app.setdefault(target["app"] if target else "", []).append(position)
    before = (base.get("check") or {}).get("states") or [{} for _ in proofs]
    states = [{} for _ in proofs]
    silent = []
    for app, positions in by_app.items():
        answers = _ask(app, [proofs[p] for p in positions]) if app else [{"state": "unsupported"} for _ in positions]
        if any(a["state"] == "unavailable" for a in answers):
            silent.append(app)
        for position, answer in zip(positions, answers):
            old = before[position] if position < len(before) else {}
            states[position] = old if answer["state"] == "unavailable" and old else answer
    with db.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        base = _base(conn, engagement_id)
        base["check"] = {"at": db.now(), "states": states}
        conn.execute("UPDATE bases SET body=? WHERE engagement_id=?", (db.dumps(base), engagement_id))
        out = basis(conn, engagement_id)
        was = [s.get("state") in ("changed", "missing") for s in before]
        if out["outdated"] and was != [s.get("state") in ("changed", "missing") for s in states]:
            db.log(conn, engagement_id, "update", "engagement", engagement_id, "h.basis_changed", {"n": len(out["outdated"])})
    return {**out, "unavailable_apps": silent}


def accept_basis(engagement_id, position, note=""):
    """Take the corrected source as the one this work rests on, after looking at it. The revision first cited is kept."""
    with db.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        base = _base(conn, engagement_id)
        proofs = _proofs(base) if base else []
        states = ((base or {}).get("check") or {}).get("states") or []
        if not 0 <= position < len(proofs) or position >= len(states):
            raise not_found("e.no_basis")
        state, proof = states[position], proofs[position]
        if state.get("state") != "changed" or not state.get("current_revision"):
            raise err("e.basis_same")
        previous = {"revision": proof["source"]["revision"], "excerpt": proof["excerpt"]}
        proof["accepted"] = {"at": db.now(), "note": (note or "").strip(), "previous": previous}
        proof["source"]["revision"] = state["current_revision"]
        if state.get("current_locator"):
            proof["source"]["locator"] = state["current_locator"]
        if state.get("current_excerpt"):
            proof["excerpt"] = state["current_excerpt"]
        states[position] = {"state": "current", "current_revision": state["current_revision"]}
        conn.execute("UPDATE bases SET body=? WHERE engagement_id=?", (db.dumps(base), engagement_id))
        db.log(conn, engagement_id, "update", "engagement", engagement_id, "h.basis_accepted", {"n": position}, {"previous": previous, "note": note})
        return basis(conn, engagement_id)


def reference_status(quotes):
    """For the other apps: whether a Drucker record they cite is still the one they cited."""
    out = []
    with db.connect() as conn:
        for item in quotes:
            source = item.get("source") or {}
            target = fam_open.parse(source.get("uri"))
            current = None
            if target and target["app"] == "drucker":
                if target["kind"] == "engagement":
                    row = conn.execute("SELECT updated FROM engagements WHERE id=?", (target["id"],)).fetchone()
                    current = row and row["updated"]
                elif target["kind"] == "version":
                    row = conn.execute("SELECT id, sha256 FROM versions WHERE id=?", (target["id"],)).fetchone()
                    current = row and (row["sha256"] or row["id"])
                elif target["kind"] == "deliverable":
                    row = conn.execute("SELECT v.id FROM deliverables d LEFT JOIN versions v ON v.deliverable_id=d.id WHERE d.id=? "
                                       "ORDER BY v.n DESC LIMIT 1", (target["id"],)).fetchone()
                    current = row and (row["id"] or target["id"])
            state = "missing" if not current else "current" if current == source.get("revision") else "changed"
            out.append({"uri": source.get("uri"), "revision": source.get("revision"), "state": state,
                        **({"current_revision": current} if current else {})})
    return {"items": out}


# ---- giving the reviewed result back
def _document(version):
    ref = version["file_ref"]
    if ref["kind"] == "atlas":
        file_id = links.atlas_id(ref)
        revision = version["sha256"] or ref.get("revision")
        if file_id and revision:
            return {"uri": f"hoard://atlas/file/{quote(file_id, safe='')}", "revision": revision}
    if ref["kind"] == "hoard":
        target = fam_open.parse(ref["ref"])
        return {"uri": target["uri"], "revision": ref["revision"], **({"locator": target["locator"]} if target["locator"] else {})}
    return version_ref(version)


def return_version(version_id):
    """Send the reviewed version to the app that took the decision. Repeating it asks for the same delivery first."""
    with db.connect() as conn:
        row = review._version(conn, version_id)
        deliverable = review.public_deliverable(conn, review._eng_of_deliverable(conn, row["deliverable_id"]))
        version = next(v for v in deliverable["versions"] if v["id"] == version_id)
        base = _base(conn, deliverable["engagement_id"])
        if not base:
            raise err("e.no_origin")
        if not version["review"]:
            raise err("e.review_first")
        received = conn.execute("SELECT response FROM deliveries WHERE request_id=?", (base["request_id"],)).fetchone()
        engagement = db.loads(received["response"])["result"]  # the address the other app was given
        held = basis(conn, deliverable["engagement_id"])
    target = fam_open.parse(base["origin"]["uri"])
    checked = set(version["review"]["checked"])
    payload = {"decision": base["decision"]["source"], "engagement": engagement,
               "deliverable": {"uri": address("deliverable", deliverable["id"]), "locator": f"version:{version['n']}", "revision": version["id"]},
               "title": deliverable["name"], "document": _document(version), "criteria": [c["text"] for c in deliverable["criteria"]],
               "checked": [i for i, c in enumerate(deliverable["criteria"]) if c["id"] in checked],
               "outcome": version["review"]["outcome"], "note": version["review"]["note"], "version": version["n"],
               "outdated": [held["items"][i]["source"] for i in held["outdated"]]}
    envelope = {"v": 1, "flow_id": base["flow_id"], "origin": version_ref(version), "scope": base["scope"], "project": base["project"],
                "payload": payload}
    request_id = "drucker-" + digest([RETURN_TOOL, envelope])
    envelope["request_id"] = request_id
    app = target["app"]
    previous = version["returned"] if (version["returned"] or {}).get("request_id") == request_id else None
    if previous and previous["status"] == "done":
        return review.desk(deliverable["id"])
    answer = links.call(app, "family_delivery_get", {"request_id": request_id}, 15) if previous else None
    receipt = answer["data"] if answer and answer.get("ok") and isinstance(answer.get("data"), dict) else {"status": "missing"}
    if receipt.get("status") != "done":
        answer = links.call(app, RETURN_TOOL, envelope, 30)
        receipt = answer["data"] if answer.get("ok") and isinstance(answer.get("data"), dict) else failed(request_id, answer.get("kind") or "tool_error", True)
    saved = {"app": app, "request_id": request_id, "status": receipt.get("status") or "failed", "at": db.now(),
             **({"result": receipt["result"]} if receipt.get("result") else {}), **({"code": receipt["code"]} if receipt.get("code") else {})}
    with db.connect() as conn:
        conn.execute("INSERT INTO returns(version_id,body) VALUES(?,?) ON CONFLICT(version_id) DO UPDATE SET body=excluded.body",
                     (version_id, db.dumps(saved)))
        if saved["status"] == "done":
            db.log(conn, deliverable["engagement_id"], "update", "version", version_id, "h.returned", {"name": deliverable["name"], "n": version["n"]})
    return review.desk(deliverable["id"])
