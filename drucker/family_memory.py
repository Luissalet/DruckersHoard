"""Read the family memory using only an eligible deliverable's saved title."""
from __future__ import annotations

from urllib.parse import quote

from fastapi import FastAPI, Response
from fastapi.responses import JSONResponse

from . import db, texts
from .errors import NotFound
from .hoard_link import fam_open, fam_related
from .hoard_link.related_element import RELATED_JS

APP = "drucker"
RELATED_TIMEOUT_S = 5.0
LOCATIONS = {
    "engagement": ("SELECT id AS engagement_id FROM engagements WHERE id = ?", "encargos"),
    "deliverable": ("SELECT engagement_id, id AS deliverable_id FROM deliverables WHERE id = ?", "revision"),
    "item": ("SELECT engagement_id, kind FROM items WHERE id = ?", "item"),
    "version": ("SELECT d.engagement_id, v.deliverable_id, v.n FROM versions v "
                "JOIN deliverables d ON d.id = v.deliverable_id WHERE v.id = ?", "version"),
}


def address_target(kind: str, object_id: str) -> dict:
    location = LOCATIONS.get(kind)
    if location is None:
        raise NotFound("Este elemento ya no está" if texts.explicit() != "en" else "This item is no longer available")
    sql, page = location
    with db.connect() as conn:
        row = conn.execute(sql, (object_id,)).fetchone()
    if row is None:
        raise NotFound("Este elemento ya no está" if texts.explicit() != "en" else "This item is no longer available")
    segment = quote(object_id, safe="")
    return {"uri": f"hoard://{APP}/{kind}/{segment}", "path": f"/#/{page}/{segment}", **dict(row)}


def related(uri: str) -> dict:
    target = fam_open.parse(uri)
    if not target or target["app"] != APP or target["kind"] != "deliverable" or target["locator"]:
        return fam_related.declined()
    with db.connect() as conn:
        row = conn.execute(
            "SELECT d.name, e.status FROM deliverables d JOIN engagements e ON e.id = d.engagement_id "
            "WHERE d.id = ?", (target["id"],),
        ).fetchone()
    if row is None or row["status"] not in ("active", "paused"):
        return fam_related.declined()
    title = row["name"]
    if len(fam_related.distinctive_terms(title)) < 2:
        return {"ok": True, "items": [], "apps": [], "reason": "no_query"}
    result = fam_related.related(
        uri=target["uri"], title=title, scope="personal", exclude_app=APP, limit=6, timeout_s=RELATED_TIMEOUT_S,
    )
    return {**result, "apps": [{**app, "url": ""} for app in result.get("apps", [])]}


def install(app: FastAPI) -> None:
    fam_open.install_fastapi(app)

    @app.get(fam_related.SCRIPT_PATH, include_in_schema=False)
    def related_script():
        return Response(RELATED_JS, media_type="application/javascript", headers={"Cache-Control": "no-cache"})

    @app.get(fam_related.RELATED_PATH)
    def related_route(uri: str = ""):
        return JSONResponse(related(uri), headers={"Cache-Control": "no-store"})

    @app.get("/api/family/address/{kind}/{object_id}")
    def address_route(kind: str, object_id: str):
        return address_target(kind, object_id)
