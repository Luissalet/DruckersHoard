"""Deliverable review desk: versions (file ref + hash), anchored comments, correction status and one version to deliver."""
from __future__ import annotations

import hashlib
from datetime import date as _date
from pathlib import Path

from . import db, texts
from .errors import err, not_found
from .hoard_link import fam_open

ANCHOR_KINDS = ("page", "region", "time", "object")
STATUSES = ("open", "fixed", "wontfix")


def sha256_file(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def normalize_ref(ref) -> dict:
    """A file reference: a path/URL string or {kind: path|url|atlas, ref, atlas?}. Atlas keeps the files; this is a pointer."""
    if isinstance(ref, str):
        low = ref.strip().lower()
        target = fam_open.parse(ref.strip()) if low.startswith("hoard://") else None
        if target and (target["app"], target["kind"]) == ("atlas", "file"):
            ref = {"kind": "atlas", "ref": target["uri"], "atlas": {"app": "atlas", "id": target["id"], "label": ""}}
        else:
            ref = {"kind": "url" if low.startswith(("http://", "https://")) else "hoard" if target else "path", "ref": ref}
    if not isinstance(ref, dict):
        raise err("e.file_ref_type")
    kind = ref.get("kind") or ("atlas" if ref.get("atlas") else "path")
    if kind not in ("path", "url", "atlas", "hoard"):
        raise err("e.file_ref_kind")
    value = str(ref.get("ref") or "").strip()
    out = {"kind": kind, "ref": value, **({"revision": ref["revision"]} if ref.get("revision") else {})}
    if ref.get("atlas"):
        out["atlas"] = ref["atlas"]
    if not value and not out.get("atlas"):
        raise err("e.file_ref_ref")
    return out


def local_path(ref) -> Path | None:
    ref = normalize_ref(ref)
    return Path(ref["ref"]).expanduser() if ref["kind"] in ("path", "atlas") and ref["ref"] and not ref["ref"].lower().startswith(("http", "hoard://")) else None


def _anchor(anchor):
    if anchor in (None, "", {}):
        return None
    if not isinstance(anchor, dict) or anchor.get("kind") not in ANCHOR_KINDS or anchor.get("value") in (None, "", {}, []):
        raise err("e.anchor")
    value = anchor["value"]
    if anchor["kind"] == "time" and isinstance(value, dict):
        s, e = value.get("start"), value.get("end", value.get("start"))
        if not all(isinstance(x, (int, float)) for x in (s, e)) or s > e or s < 0:
            raise err("e.anchor_time")
    return {"kind": anchor["kind"], "value": value}


def _eng_of_deliverable(conn, deliverable_id):
    row = conn.execute("SELECT * FROM deliverables WHERE id=?", (deliverable_id,)).fetchone()
    if not row:
        raise not_found("e.not_found_del", id=deliverable_id)
    return row


def _version(conn, version_id):
    row = conn.execute("SELECT * FROM versions WHERE id=?", (version_id,)).fetchone()
    if not row:
        raise not_found("e.not_found_ver", id=version_id)
    return row


def _resolve_version(conn, deliverable_id, version):
    """``version`` is a version id or its number within the deliverable."""
    row = conn.execute("SELECT * FROM versions WHERE deliverable_id=? AND (id=? OR n=?)",
                       (deliverable_id, str(version), int(version) if isinstance(version, int) or str(version).isdigit() else -1)).fetchone()
    if not row:
        raise not_found("e.not_found_ver_in", id=version)
    return row


def _vdict(r):
    return {"id": r["id"], "n": r["n"], "file_ref": db.loads(r["file_ref"]), "sha256": r["sha256"],
            "hash_source": r["hash_source"], "note": r["note"], "created": r["created"]}


def _versions(conn, deliverable_id):
    """Every version with the result of its review and, when it was sent back to the app that asked for it, the receipt."""
    out = []
    for row in conn.execute("SELECT v.*, r.outcome, r.checked, r.note AS review_note, r.reviewed, b.body AS returned FROM versions v "
                            "LEFT JOIN version_reviews r ON r.version_id=v.id LEFT JOIN returns b ON b.version_id=v.id "
                            "WHERE v.deliverable_id=? ORDER BY v.n", (deliverable_id,)):
        done = {"outcome": row["outcome"], "checked": db.loads(row["checked"], []), "note": row["review_note"],
                "reviewed": row["reviewed"]} if row["outcome"] else None
        out.append({**_vdict(row), "review": done, "returned": db.loads(row["returned"])})
    return out


def _state(versions):
    """Where a deliverable is: nothing delivered yet, a version waiting for its review, changes asked for, or accepted."""
    if not versions:
        return "pending"
    latest = versions[-1]["review"]
    return latest["outcome"] if latest else "review"


def public_deliverable(conn, d):
    versions = _versions(conn, d["id"])
    to = next((v["n"] for v in versions if v["id"] == d["to_deliver_version_id"]), None)
    return {"id": d["id"], "engagement_id": d["engagement_id"], "name": d["name"], "kind": d["kind"], "due": d["due"], "hours": d["hours"],
            "criteria": db.loads(d["criteria"], []), "state": _state(versions), "versions": versions, "to_deliver": to,
            "latest": versions[-1]["n"] if versions else None}


def deliverables_of(conn, engagement_id):
    return [public_deliverable(conn, d) for d in
            conn.execute("SELECT * FROM deliverables WHERE engagement_id=? ORDER BY rowid", (engagement_id,))]


def _due(value):
    if value in (None, ""):
        return None
    try:
        return _date.fromisoformat(str(value)).isoformat()
    except ValueError:
        raise err("e.due") from None


def _hours(value):
    if value in (None, ""):
        return None
    try:
        hours = float(value)
    except (TypeError, ValueError):
        raise err("e.hours_left") from None
    if not 0 <= hours <= 10000:
        raise err("e.hours_left")
    return hours


def _criteria(values, kept=()):
    """Acceptance criteria keep their id while their text stays, so earlier reviews still say what was checked."""
    if isinstance(values, str):
        values = values.splitlines()
    if not isinstance(values, list):
        raise err("e.criteria")
    by_text = {c["text"].casefold(): c["id"] for c in kept}
    out = []
    for value in values:
        text = " ".join(str(value.get("text", "") if isinstance(value, dict) else value).split())
        if not text or any(c["text"].casefold() == text.casefold() for c in out):
            continue
        ident = (value.get("id") if isinstance(value, dict) else None) or by_text.get(text.casefold()) or db.new_id()
        out.append({"id": ident, "text": text[:500]})
    return out


def insert_deliverable(conn, engagement_id, name, kind="", due=None, criteria=None, hours=None):
    """Create a deliverable in the caller's transaction and return its id."""
    name = (name or "").strip()
    if not name:
        raise err("e.name_required")
    deliverable_id = db.new_id()
    conn.execute("INSERT INTO deliverables(id,engagement_id,name,kind,due,criteria,hours,created) VALUES(?,?,?,?,?,?,?,?)",
                 (deliverable_id, engagement_id, name, kind or "", _due(due), db.dumps(_criteria(criteria or [])), _hours(hours), db.now()))
    conn.execute("UPDATE engagements SET updated=? WHERE id=?", (db.now(), engagement_id))
    db.log(conn, engagement_id, "create", "deliverable", deliverable_id, "h.del_added", {"name": name})
    return deliverable_id


def set_brief(conn, deliverable_id, **fields):
    """Change the due date and/or the acceptance criteria of a deliverable in the caller's transaction."""
    d = _eng_of_deliverable(conn, deliverable_id)
    old = {"due": d["due"], "criteria": db.loads(d["criteria"], []), "hours": d["hours"]}
    new = {**old, **({"due": _due(fields["due"])} if "due" in fields else {}),
           **({"criteria": _criteria(fields["criteria"] or [], old["criteria"])} if "criteria" in fields else {}),
           **({"hours": _hours(fields["hours"])} if "hours" in fields else {})}
    changes = {key: [old[key], new[key]] for key in new if new[key] != old[key]}
    if changes:
        conn.execute("UPDATE deliverables SET due=?, criteria=?, hours=? WHERE id=?", (new["due"], db.dumps(new["criteria"]), new["hours"], deliverable_id))
        db.log(conn, d["engagement_id"], "update", "deliverable", deliverable_id, "h.del_brief", {"name": d["name"]}, changes)


def breakdown(engagement_id, deliverables):
    """Split the work into deliverables, each with its date and acceptance criteria. All of them are saved, or none."""
    if not isinstance(deliverables, list) or not deliverables or not all(isinstance(d, dict) for d in deliverables):
        raise err("e.breakdown")
    with db.connect() as conn:
        if not conn.in_transaction:
            conn.execute("BEGIN IMMEDIATE")
        if not conn.execute("SELECT 1 FROM engagements WHERE id=?", (engagement_id,)).fetchone():
            raise not_found("e.not_found_eng", id=engagement_id)
        for d in deliverables:
            insert_deliverable(conn, engagement_id, d.get("name"), d.get("kind", ""), d.get("due"), d.get("criteria"), d.get("hours"))
        return {"engagement_id": engagement_id, "deliverables": deliverables_of(conn, engagement_id)}


_OWN = "version_id IN (SELECT id FROM versions WHERE deliverable_id=?)"
#: what goes away with a deliverable, each table after the ones it hangs from
_WITH_IT = (("deliverables", "id=?"), ("versions", "deliverable_id=?"), ("comments", _OWN), ("version_reviews", _OWN), ("returns", _OWN),
            ("decision_reviews", f"comment_id IN (SELECT id FROM comments WHERE {_OWN})"))


def bring_back(engagement_id, deliverable_id):
    """A removed deliverable again, with its versions, comments and reviews. False when it was not removed here."""
    with db.connect() as conn:
        row = conn.execute("SELECT body FROM removed WHERE id=?", (deliverable_id,)).fetchone()
        kept = db.loads(row["body"], {}) if row else {}
        if not kept or kept["deliverables"][0]["engagement_id"] != engagement_id or conn.execute("SELECT 1 FROM deliverables WHERE id=?", (deliverable_id,)).fetchone():
            return False
        for table, _where in _WITH_IT:
            for one in kept[table]:
                if table == "decision_reviews" and not conn.execute("SELECT 1 FROM items WHERE id=?", (one["decision_id"],)).fetchone():
                    continue
                conn.execute(f"INSERT INTO {table}({', '.join(one)}) VALUES({', '.join('?' * len(one))})", tuple(one.values()))
        conn.execute("DELETE FROM removed WHERE id=?", (deliverable_id,))
    return True


def delete_deliverable(deliverable_id):
    """Remove a deliverable with its versions and comments; the removal stays in the history of the engagement."""
    with db.connect() as conn:
        d = _eng_of_deliverable(conn, deliverable_id)
        kept = {table: [dict(one) for one in conn.execute(f"SELECT * FROM {table} WHERE {where}", (deliverable_id,))] for table, where in _WITH_IT}
        conn.execute("INSERT OR REPLACE INTO removed(id, body) VALUES(?,?)", (deliverable_id, db.dumps(kept)))
        conn.execute("DELETE FROM deliverables WHERE id=?", (deliverable_id,))
        db.log(conn, d["engagement_id"], "delete", "deliverable", deliverable_id, "h.del_removed", {"name": d["name"]})
    return {"deleted": deliverable_id, "engagement_id": d["engagement_id"]}


def review_version(version_id, outcome, checked=None, note=""):
    """Accept a version or ask for changes, saying which acceptance criteria it meets."""
    if outcome not in ("accepted", "changes"):
        raise err("e.outcome")
    with db.connect() as conn:
        v = _version(conn, version_id)
        d = _eng_of_deliverable(conn, v["deliverable_id"])
        known = [c["id"] for c in db.loads(d["criteria"], [])]
        met = [c for c in known if c in set(checked or [])]
        conn.execute("INSERT INTO version_reviews(version_id,outcome,checked,note,reviewed) VALUES(?,?,?,?,?) ON CONFLICT(version_id) "
                     "DO UPDATE SET outcome=excluded.outcome, checked=excluded.checked, note=excluded.note, reviewed=excluded.reviewed",
                     (version_id, outcome, db.dumps(met), (note or "").strip(), db.now()))
        if outcome == "accepted":
            conn.execute("UPDATE deliverables SET to_deliver_version_id=? WHERE id=?", (version_id, d["id"]))
        db.log(conn, d["engagement_id"], "update", "version", version_id, "h.reviewed." + outcome,
               {"name": d["name"], "n": v["n"], "met": len(met), "total": len(known)}, {"checked": met, "note": note})
    return desk(d["id"])


def save_deliverable(engagement_id, name=None, kind="", deliverable_id=None, **brief):
    name = (name or "").strip()
    if not name and not deliverable_id:
        raise err("e.name_required")
    with db.connect() as conn:
        if not deliverable_id and not conn.execute("SELECT 1 FROM engagements WHERE id=?", (engagement_id,)).fetchone():
            raise not_found("e.not_found_eng", id=engagement_id)
        if deliverable_id:
            d = _eng_of_deliverable(conn, deliverable_id)
            if (name and name != d["name"]) or (kind and kind != d["kind"]):
                conn.execute("UPDATE deliverables SET name=?,kind=? WHERE id=?", (name or d["name"], kind or d["kind"], deliverable_id))
                db.log(conn, d["engagement_id"], "update", "deliverable", deliverable_id, "h.del_renamed", {"name": name or d["name"]})
            set_brief(conn, deliverable_id, **brief)
        else:
            deliverable_id = insert_deliverable(conn, engagement_id, name, kind, brief.get("due"), brief.get("criteria"), brief.get("hours"))
    return desk(deliverable_id)


def add_version(deliverable_id, file_ref, sha256=None, note=""):
    ref = normalize_ref(file_ref)
    if sha256 is not None and not (isinstance(sha256, str) and len(sha256) == 64 and all(c in "0123456789abcdef" for c in sha256.lower())):
        raise err("e.sha_hex")
    digest, source = (sha256.lower(), "declared") if sha256 else (None, "none")
    path = local_path(ref)
    if path is not None and path.is_file():
        computed = sha256_file(path)
        if digest and digest != computed:
            raise err("e.sha_mismatch", extra={"declared": digest, "computed": computed})
        digest, source = computed, "computed"
    vid = db.new_id()
    with db.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")  # Reserve the write transaction before reading the next version number.
        insert_version(conn, deliverable_id, ref, digest, source, note, vid)
    return desk(deliverable_id)


def insert_version(conn, deliverable_id, ref, digest, source, note="", vid=None):
    """Add the next version in the caller's transaction (which must already hold the write lock)."""
    d, vid = _eng_of_deliverable(conn, deliverable_id), vid or db.new_id()
    n = conn.execute("SELECT COALESCE(MAX(n),0)+1 FROM versions WHERE deliverable_id=?", (deliverable_id,)).fetchone()[0]
    conn.execute("INSERT INTO versions(id,deliverable_id,n,file_ref,sha256,hash_source,note,created) VALUES(?,?,?,?,?,?,?,?)",
                 (vid, deliverable_id, n, db.dumps(ref), digest, source, note or "", db.now()))
    db.log(conn, d["engagement_id"], "create", "version", vid, "h.version_added", {"name": d["name"], "n": n},
           {"file_ref": ref, "sha256": digest, "hash_source": source})
    return {"id": vid, "n": n, "sha256": digest}


def add_comment(version_id, text, author="", anchor=None):
    text = (text or "").strip()
    if not text:
        raise err("e.text_required")
    anchor = _anchor(anchor)
    with db.connect() as conn:
        v = _version(conn, version_id)
        _insert_comment(conn, v, text, author, anchor)
    return desk(v["deliverable_id"])


def _insert_comment(conn, version, text, author="", anchor=None):
    """Insert an ordinary review comment in the caller's transaction."""
    d = _eng_of_deliverable(conn, version["deliverable_id"])
    cid, ts = db.new_id(), db.now()
    conn.execute("INSERT INTO comments(id,version_id,text,author,anchor,created,updated) VALUES(?,?,?,?,?,?,?)",
                 (cid, version["id"], text, author or "", db.dumps(anchor) if anchor else None, ts, ts))
    db.log(conn, d["engagement_id"], "create", "comment", cid, "h.comment_added",
           {"name": d["name"], "n": version["n"]}, {"text": text, "anchor": anchor})
    return cid


def set_comment_status(comment_id, status, fixed_in=None):
    if status not in STATUSES:
        raise err("e.status_values")
    with db.connect() as conn:
        c = conn.execute("SELECT * FROM comments WHERE id=?", (comment_id,)).fetchone()
        if not c:
            raise not_found("e.not_found_com", id=comment_id)
        v = _version(conn, c["version_id"])
        d = _eng_of_deliverable(conn, v["deliverable_id"])
        fixed_id = None
        if status == "fixed":
            if fixed_in is None:
                raise err("e.fixed_in_required")
            target = _resolve_version(conn, v["deliverable_id"], fixed_in)
            if target["n"] <= v["n"]:
                raise err("e.fixed_later")
            fixed_id = target["id"]
        conn.execute("UPDATE comments SET status=?,fixed_in_version_id=?,updated=? WHERE id=?", (status, fixed_id, db.now(), comment_id))
        db.log(conn, d["engagement_id"], "update", "comment", comment_id, "h.comment_status", {"name": d["name"], "n": v["n"], "status": status},
               {"status": [c["status"], status], "fixed_in": fixed_id})
    return desk(v["deliverable_id"])


def set_to_deliver(deliverable_id, version):
    with db.connect() as conn:
        d = _eng_of_deliverable(conn, deliverable_id)
        v = _resolve_version(conn, deliverable_id, version)
        conn.execute("UPDATE deliverables SET to_deliver_version_id=? WHERE id=?", (v["id"], deliverable_id))
        db.log(conn, d["engagement_id"], "update", "deliverable", deliverable_id, "h.marked", {"name": d["name"], "n": v["n"]})
    return desk(deliverable_id)


@texts.localized
def desk(deliverable_id):
    """The review desk of one deliverable: versions, comments classified as current/stale/addressed, and the version to deliver."""
    from . import handoffs
    with db.connect() as conn:
        d = _eng_of_deliverable(conn, deliverable_id)
        versions = _versions(conn, deliverable_id)
        by_id = {v["id"]: v for v in versions}
        held = handoffs.basis(conn, d["engagement_id"])
        rows = conn.execute("SELECT c.* FROM comments c JOIN versions v ON v.id=c.version_id WHERE v.deliverable_id=? "
                            "ORDER BY v.n, c.rowid", (deliverable_id,)).fetchall()
    latest = versions[-1]["n"] if versions else None
    comments = []
    for c in rows:
        v = by_id[c["version_id"]]
        later = [w for w in versions if w["n"] > v["n"] and (not v["sha256"] or not w["sha256"] or w["sha256"] != v["sha256"])]
        fixed = by_id.get(c["fixed_in_version_id"])
        item = {"id": c["id"], "version": v["n"], "version_id": v["id"], "text": c["text"], "author": c["author"],
                "anchor": db.loads(c["anchor"]), "status": c["status"], "fixed_in": fixed["n"] if fixed else None,
                "created": c["created"], "stale": False, "addressed_by": fixed["n"] if fixed else None,
                "later_versions": [w["n"] for w in later], "note": ""}
        if c["status"] == "open" and later:
            item["stale"] = True
            span = texts.tr("r.span1", a=later[0]["n"]) if len(later) == 1 else texts.tr("r.spann", a=later[0]["n"], b=later[-1]["n"])
            item["note"] = texts.tr("r.stale", v=v["n"], span=span, verb=texts.tr("r.verb1" if len(later) == 1 else "r.verbn"))
        elif c["status"] == "open" and latest is not None and v["n"] < latest:
            item["note"] = texts.tr("r.identical", latest=latest, v=v["n"])
        elif c["status"] == "fixed":
            item["note"] = texts.tr("r.fixed", n=fixed["n"])
        elif c["status"] == "wontfix":
            item["note"] = texts.tr("r.wontfix")
        comments.append(item)
    to = by_id.get(d["to_deliver_version_id"])
    warnings = []
    open_on_target = [c for c in comments if to and c["version"] == to["n"] and c["status"] == "open"]
    if not versions:
        warnings.append(texts.tr("r.w_none"))
    elif not to:
        warnings.append(texts.tr("r.w_unselected"))
    else:
        if to["n"] != latest:
            warnings.append(texts.tr("r.w_notlatest", n=to["n"], latest=latest))
        if open_on_target:
            warnings.append(texts.tr("r.w_open", c=len(open_on_target), n=to["n"]))
        if any(c["stale"] for c in comments if c["status"] == "open" and c["version"] < to["n"]):
            warnings.append(texts.tr("r.w_old"))
    criteria = db.loads(d["criteria"], [])
    judged = to and to["review"]
    unmet = [c["text"] for c in criteria if judged and c["id"] not in judged["checked"]]
    if unmet:
        warnings.append(texts.tr("r.w_unmet", n=to["n"], list="; ".join(unmet)))
    if held and held["outdated"]:
        warnings.append(texts.tr("r.w_basis", c=len(held["outdated"])))
    return {"id": d["id"], "engagement_id": d["engagement_id"], "name": d["name"], "kind": d["kind"], "due": d["due"], "hours": d["hours"],
            "criteria": criteria, "state": _state(versions), "basis": held, "versions": versions,
            "latest": latest, "to_deliver": to["n"] if to else None, "to_deliver_version_id": to["id"] if to else None,
            "comments": comments,
            "counts": {s: sum(1 for c in comments if c["status"] == s) for s in STATUSES} | {"stale": sum(1 for c in comments if c["stale"])},
            "ready_to_deliver": bool(to and not open_on_target and to["n"] == latest), "warnings": warnings}
