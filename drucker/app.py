"""HTTP surface: REST for the UI, the bearer-protected agent route used by the MCP bridge, the family copilot."""
from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from fastapi import Body, FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles

from . import __version__, attention, calibration, db, decisions, engagement_proposals, engagements, examples, family_materials, family_memory, handoffs, links, package, proposal, review, scope, templates, texts, tools
from .errors import DruckerError, err
from .hoard_link import agent_journal, fam_agenda, fam_gestures, fam_proposals, family
from .hoard_link.agentkit import AppError
from .hoard_link.copilot import install_copilot
from .hoard_link.tokens import check_bearer, read_or_create_token

STATIC = Path(__file__).parent / "static"
@asynccontextmanager
async def lifespan(_app):
    token()  # create the MCP token file in the data folder at start-up
    family.configure("drucker", str(db.data_dir()))  # lets this app ask the other Hoards through the hub
    yield


app = FastAPI(title="Drucker's Hoard", version=__version__, lifespan=lifespan)
app.mount("/static", StaticFiles(directory=STATIC), name="static")
install_copilot(app, "drucker", str(db.data_dir()), app_name="Drucker's Hoard")
family_memory.install(app)
family_materials.install(app)
proposals = engagement_proposals.create(tools.call)
fam_proposals.install_fastapi(app, proposals)
fam_gestures.install_fastapi(app, root=STATIC.parent)
READS = {row["name"] for row in tools.catalogue() if row["annotations"]["readOnlyHint"]}
fam_agenda.install_fastapi(app, attention.agenda)  # deadlines of the office in the family calendar


@app.middleware("http")
async def same_origin(request: Request, call_next):
    """A page on another origin must not be able to write through the browser. Also reads the language of the page."""
    lang = texts.norm(request.headers.get("x-lang") or request.query_params.get("lang"))
    with texts.using(lang):
        origin = request.headers.get("origin")
        if request.method not in ("GET", "HEAD", "OPTIONS") and origin and urlsplit(origin).netloc != request.headers.get("host"):
            return JSONResponse({"ok": False, "error": texts.tr("e.cross_origin")}, status_code=403)
        return await call_next(request)


@app.exception_handler(DruckerError)
async def _drucker_error(request: Request, error: DruckerError):
    return JSONResponse({"ok": False, "error": str(error), **error.extra}, status_code=error.status)


def token() -> str:
    return read_or_create_token(db.data_dir() / "mcp-token")


@app.get("/", include_in_schema=False)
def home():
    return FileResponse(STATIC / "index.html")


@app.get("/api/health")
def health():
    return {"service": "drucker-hoard", "version": __version__}


# ---- agent route: the MCP bridge sends every tool call here with the token from the data folder
@app.get("/api/agent/tools")
def agent_tools():
    return [*tools.catalogue(), *proposals.catalog()]


@app.post("/api/agent/call")
def agent_call(request: Request, body: dict[str, Any] = Body(...)):
    if not check_bearer(request.headers.get("authorization"), token()):
        return JSONResponse({"ok": False, "error": texts.tr("e.bad_token")}, status_code=401)
    name = body.get("name") or body.get("tool")
    given = dict(body.get("arguments") or {}) if isinstance(body.get("arguments") or {}, dict) else body["arguments"]
    who = agent_journal.clean_identity(request.headers.get("x-agent-id") or body.get("agent") or body.get("caller"))
    session = agent_journal.clean_identity(request.headers.get("x-agent-session") or body.get("session"), 120)
    try:
        if proposals.has_tool(name):
            return {"ok": True, "tool": name, "result": proposals.call_tool(name, given, agent=who, session=session)}
        if isinstance(given, dict) and name in tools.HANDLERS:
            # A call that belongs to a proposal is rehearsed and kept apart: the engagement does not change yet.
            lang = given.get("lang")
            apart = proposals.plan(name, given, write=name not in READS, agent=who, session=session, mode=str(body.get("mode") or request.headers.get("x-hoard-mode") or ""),
                                   proposal=agent_journal.clean_identity(body.get("proposal") or request.headers.get("x-hoard-proposal")), reason=str(body.get("reason") or "")[:300])
            if apart is not None:
                with texts.using(texts.norm(lang) if lang else None):
                    return {"ok": True, "tool": name, "result": apart()}
        return {"ok": True, "tool": name, "result": tools.call(name, given)}
    except AppError as error:
        return JSONResponse({"ok": False, "tool": name, "error": str(error), "code": getattr(error, "code", "error")}, status_code=getattr(error, "status", 400))
    except DruckerError as error:
        return JSONResponse({"ok": False, "tool": name, "error": str(error), **error.extra}, status_code=error.status)


# ---- UI REST
@app.get("/api/example")
def example():
    return tools.call("drucker_example")


@app.post("/api/example/load")
def load_example():
    return examples.load_example()


@app.get("/api/settings")
def get_settings():
    return engagements.get_settings()


@app.put("/api/settings")
def put_settings(body: dict = Body(...)):
    return engagements.set_settings(body)


@app.get("/api/engagements")
def list_engagements(status: str | None = None, query: str | None = None):
    return engagements.list_engagements(status, query)


@app.post("/api/engagements")
def create_engagement(body: dict = Body(...)):
    body.pop("id", None)
    return engagements.save(body)


@app.get("/api/engagements/{eid}")
def get_engagement(eid: str):
    return engagements.get(eid)


@app.put("/api/engagements/{eid}")
def update_engagement(eid: str, body: dict = Body(...)):
    return engagements.save({**body, "id": eid})


@app.delete("/api/engagements/{eid}")
def delete_engagement(eid: str):
    return engagements.delete(eid)


@app.get("/api/engagements/{eid}/history")
def engagement_history(eid: str, limit: int = 200):
    return engagements.history(eid, limit)


@app.post("/api/engagements/{eid}/items/{kind}")
def add_item(eid: str, kind: str, body: dict = Body(...)):
    return engagements.save_item(eid, kind, body)


@app.put("/api/engagements/{eid}/items/{kind}/{item_id}")
def update_item(eid: str, kind: str, item_id: str, body: dict = Body(...)):
    return engagements.save_item(eid, kind, {**body, "id": item_id})


@app.delete("/api/engagements/{eid}/items/{item_id}")
def remove_item(eid: str, item_id: str):
    return engagements.delete_item(eid, item_id)


@app.post("/api/scope/compare")
def scope_compare(body: dict = Body(...)):
    with texts.using(body.get("lang")):
        return tools._scope_compare(body)


@app.post("/api/engagements/{eid}/proposal")
def make_proposal(eid: str, body: dict = Body(default={})):
    return proposal.proposal(eid, body.get("format", "json"), body.get("lang"), body.get("denylist"), body.get("template"))


@app.get("/api/templates")
def proposal_templates(lang: str | None = None):
    return tools.call("drucker_proposal_templates", {"lang": lang} if lang else {})


@app.get("/api/engagements/{eid}/proposal.{ext}")
def download_proposal(eid: str, ext: str, lang: str | None = None, template: str | None = None):
    if ext not in ("md", "html", "docx"):
        raise err("e.use_md_html_docx", status=404)
    out = proposal.proposal(eid, ext, lang, None, template)
    name = "propuesta" if (texts.norm(lang) or texts.explicit() or "es") == "es" else "proposal"
    if ext == "docx":
        return Response(Path(out["path"]).read_bytes(), media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                        headers={"Content-Disposition": f'attachment; filename="{name}.docx"'})
    return Response(out["content"], media_type="text/markdown; charset=utf-8" if ext == "md" else "text/html; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{name}.{ext}"'})


@app.get("/api/bands/suggest")
def bands_suggest(status: str = "closed", min_samples: int = calibration.MIN_SAMPLES):
    return calibration.suggest(status, min_samples)


@app.get("/api/engagements/{eid}/refs")
def engagement_refs(eid: str, owner: str | None = None):
    return tools.call("drucker_refs_resolve", {"engagement_id": eid, **({"app": owner} if owner else {})})


@app.get("/api/engagements/{eid}/synonyms")
def get_synonyms(eid: str):
    return engagements.get_synonyms(eid)


@app.put("/api/engagements/{eid}/synonyms")
def put_synonyms(eid: str, body: dict = Body(...)):
    return engagements.set_synonyms(eid, body.get("groups", []))


@app.post("/api/engagements/{eid}/decide")
def decide(eid: str, body: dict = Body(...)):
    return decisions.decide(eid, body.get("request"), body.get("option"), body.get("hours"), body.get("money"), body.get("why", ""),
                            body.get("who", ""), body.get("date"), body.get("add_to_scope", True),
                            affected_versions=body.get("affected_versions"), lang=body.get("lang"))


@app.get("/api/engagements/{eid}/change-orders")
def change_orders(eid: str, format: str = "json"):
    return decisions.change_orders(eid, format)


@app.get("/api/engagements/{eid}/change-orders.md")
def change_orders_md(eid: str):
    out = decisions.change_orders(eid, "md")
    return Response(out["content"], media_type="text/markdown; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="ordenes-de-cambio.md"' if (texts.explicit() or "es") == "es" else 'attachment; filename="change-orders.md"'})


@app.get("/api/attention")
def get_attention(days: int = attention.SOON_DAYS, later: bool = False):
    return attention.attention(days, later)


@app.post("/api/engagements/{eid}/deliverables")
def add_deliverable(eid: str, body: dict = Body(...)):
    if "deliverables" in body:
        return review.breakdown(eid, body["deliverables"])
    return review.save_deliverable(eid, body.get("name"), body.get("kind", ""), due=body.get("due"), criteria=body.get("criteria"))


@app.post("/api/engagements/{eid}/basis/check")
def basis_check(eid: str):
    return handoffs.check_basis(eid)


@app.post("/api/engagements/{eid}/basis/{position}/accept")
def basis_accept(eid: str, position: int, body: dict = Body(default={})):
    return handoffs.accept_basis(eid, position, body.get("note", ""))


@app.patch("/api/deliverables/{did}")
def change_deliverable(did: str, body: dict = Body(...)):
    return review.save_deliverable(None, body.get("name"), body.get("kind", ""), did, **{k: body[k] for k in ("due", "criteria", "hours") if k in body})


@app.delete("/api/deliverables/{did}")
def remove_deliverable(did: str):
    return review.delete_deliverable(did)


@app.post("/api/versions/{vid}/review")
def review_version(vid: str, body: dict = Body(...)):
    return review.review_version(vid, body.get("outcome"), body.get("checked"), body.get("note", ""))


@app.post("/api/versions/{vid}/return")
def return_version(vid: str):
    return handoffs.return_version(vid)


@app.get("/api/deliverables/{did}")
def get_desk(did: str):
    return review.desk(did)


@app.post("/api/deliverables/{did}/versions")
def add_version(did: str, body: dict = Body(...)):
    return review.add_version(did, body.get("file_ref"), body.get("sha256"), body.get("note", ""))


@app.post("/api/deliverables/{did}/deliver")
def select_version(did: str, body: dict = Body(...)):
    return review.set_to_deliver(did, body.get("version"))


@app.post("/api/versions/{vid}/comments")
def add_comment(vid: str, body: dict = Body(...)):
    return review.add_comment(vid, body.get("text"), body.get("author", ""), body.get("anchor"))


@app.patch("/api/comments/{cid}")
def comment_status(cid: str, body: dict = Body(...)):
    return review.set_comment_status(cid, body.get("status"), body.get("fixed_in"))


@app.post("/api/deliverables/{did}/package/verify")
def package_verify(did: str, body: dict = Body(...)):
    return package.verify_only(did, body.get("version"), body.get("spec"))


@app.post("/api/deliverables/{did}/package")
def package_build(did: str, body: dict = Body(...)):
    return package.build(did, body.get("version"), body.get("spec"))


@app.get("/api/packages/{pid}/zip")
def package_zip(pid: str):
    with db.connect() as conn:
        row = conn.execute("SELECT zip_path FROM packages WHERE id=?", (pid,)).fetchone()
    if not row or not row["zip_path"] or not Path(row["zip_path"]).is_file():
        raise err("e.no_zip", status=404)
    return FileResponse(row["zip_path"], media_type="application/zip", filename="package.zip")
