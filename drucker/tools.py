"""One tool catalogue for MCP and HTTP (``/api/agent/call``). Names carry the ``drucker_`` prefix."""
from __future__ import annotations

from . import __version__, asks, attention, calibration, decisions, engagements, examples, family_memory, handoffs, links, package, proposal, review, scope, templates, texts
from .errors import err
from .models import ITEM_KINDS as _K, ITEM_MODELS


def f(kind="string", **extra):
    return {"type": kind, **extra}


OBJ = f("object")
LANG = {"type": "string", "enum": ["es", "en"], "description": "Language of every text in the answer (es: Spanish of Spain, en: English). Defaults to the UI language, else English. Codes and numbers do not change."}
EID = {"engagement_id": f(description="Engagement id")}
DID = {"deliverable_id": f(description="Deliverable id")}
ITEM_KINDS = list(_K)
BRIEF = {"name": f(), "kind": f(), "due": f(description="YYYY-MM-DD; empty clears it"),
         "criteria": f("array", items=f(), description="Acceptance criteria, one text each"),
         "hours": f("number", minimum=0, description="Hours of work left")}
ENVELOPE = ["v", "request_id", "flow_id", "origin", "scope", "project", "payload"]
PKG = {**DID, "version": f(description="Version number (1, 2...) or version id"),
       "spec": f("object", description="{editable_files, exports, data_sources:[{name,authorised}], instructions, examples, limitations}")}


def _inline(schema, definitions):
    """A model's schema without ``$ref``, so it can sit inside a tool that has no definitions of its own."""
    if isinstance(schema, list):
        return [_inline(value, definitions) for value in schema]
    if not isinstance(schema, dict):
        return schema
    if "$ref" in schema:
        return _inline(definitions[schema["$ref"].rsplit("/", 1)[-1]], definitions)
    return {key: _inline(value, definitions) for key, value in schema.items() if key != "title" or isinstance(value, dict)}


def _envelope(model):
    schema = model.model_json_schema()
    return _inline(schema["properties"], schema.get("$defs", {}))


def _engagement_items():
    properties, definitions = {}, {}
    for kind, model in ITEM_MODELS.items():
        schema = model.model_json_schema()
        definitions.update(schema.pop("$defs", {}))
        schema["properties"]["id"] = f(description="Existing item ID for a partial update.")
        if required := schema.pop("required", []):
            schema["anyOf"] = [{"required": required}, {"required": ["id"]}]
        # Read-back items may include metadata the update handler ignores.
        schema.pop("additionalProperties", None)
        properties[kind] = f("array", items=schema)
    return f("object", properties=properties, additionalProperties=False,
             description="Group items by kind. New scope items need title; new assumptions need text."), definitions


ENGAGEMENT_ITEMS, ITEM_DEFINITIONS = _engagement_items()


def _scope_compare(a):
    a = dict(a)
    eid = a.pop("engagement_id", None)
    if eid:
        e = engagements.get(eid)
        sc = e["items"]["scope"]
        a.setdefault("initial", [i["title"] for i in sc if i["origin"] == "initial"] or None)
        a.setdefault("agreement", [i["title"] for i in sc if i["status"] in ("agreed", "done")] or None)
        ctx = {"deliverables": [d["name"] for d in e["deliverables"]],
               "milestones": [{"title": m["title"], "status": m["status"]} for m in e["items"]["milestone"]]}
        a["context"] = {**ctx, **(a.get("context") or {})}
    settings = engagements.get_settings()
    bands = scope.merge_bands(settings["bands_custom"], a.get("bands"))  # saved owner bands, then this call's
    own = engagements.get_synonyms(eid)["groups"] if eid else []
    given = scope.validate_synonyms(a.get("synonyms"))   # this call's groups, then the engagement's, then the shared ones
    synonyms = given + [g for g in own + settings["synonyms"] if g not in given]
    return scope.compare(a.get("initial"), a.get("agreement"), a.get("request"), a.get("request_mode", "delta"),
                         a.get("context"), bands, a.get("hourly_rate"), synonyms)


def _review(a):
    if a.get("deliverable_id"):
        return review.desk(a["deliverable_id"])
    if a.get("engagement_id"):
        e = engagements.get(a["engagement_id"])
        return {"engagement_id": e["id"], "desks": [review.desk(d["id"]) for d in e["deliverables"]]}
    raise err("e.give_ids")


def _settings(a):
    return engagements.set_settings(a) if ("denylist" in a or "bands" in a or "synonyms" in a) else engagements.get_settings()


def _synonyms(a):
    return engagements.set_synonyms(a["engagement_id"], a["groups"]) if "groups" in a else engagements.get_synonyms(a["engagement_id"])


def _refs(a):
    out = links.engagement_refs(a["engagement_id"])
    if a.get("app"):
        out["items"] = [i for i in out["items"] if i["live"]["app"] == a["app"]]
        out["counts"] = {}
        for i in out["items"]:
            out["counts"][i["live"]["state"]] = out["counts"].get(i["live"]["state"], 0) + 1
    return out


def _templates(a):
    lang = texts.explicit() or "es"
    return {"lang": lang, "templates": templates.catalogue(lang)}


# name, description, properties, required, read-only, destructive, handler
SPECS = [
    ("drucker_address_resolve", "Find the family address and its exact local destination for an engagement, item, deliverable or version.",
     {"kind": f(enum=list(family_memory.LOCATIONS)), "id": f()}, ["kind", "id"], True, False,
     lambda a: family_memory.address_target(a["kind"], a["id"])),
    ("drucker_related", "Find family memory items related to an eligible deliverable. Only its saved title is queried. Returns a distinct reason when the item is private or the memory is unavailable.",
     {"uri": f()}, ["uri"], True, False, lambda a: family_memory.related(a["uri"])),
    ("drucker_link_health", "Check the HTTP tool connection. Comprobar la conexión HTTP de herramientas.",
     {}, [], True, False, lambda _: {"ok": True, "app": "drucker", "version": __version__}),
    ("drucker_engagements", "List engagements (encargos) with client, status and budget range. Optional status and name/client text filter.",
     {"status": f(enum=["lead", "active", "paused", "closed"]), "query": f()}, [], True, False,
     lambda a: engagements.list_engagements(a.get("status"), a.get("query"))),
    ("drucker_engagement_get", "Read one engagement file: client, origin, budget, scope, milestones, materials, decisions, payments, assumptions, questions, deliverables with versions. References to People/Ledger/Atlas stay references.",
     EID, ["engagement_id"], True, False, lambda a: engagements.get(a["engagement_id"])),
    ("drucker_engagement_save", "Create (no id) or update (with id) an engagement. Optional items {kind:[..]} adds items without id and updates those with id; never deletes. Kinds: scope, milestone, material, decision, payment, assumption, question, effort (real hours: family, hours, units; closed engagements feed drucker_bands_suggest). Payments without a Ledger ref are marked manual. Every change is written to the history.",
     {"id": f(), "name": f(), "client_name": f(), "client_ref": f("object", description="{app:'people', id, label}"), "origin": f(),
      "status": f(enum=["lead", "active", "paused", "closed"]), "currency": f(), "budget_min": f("number"), "budget_max": f("number"),
      "kind": f(enum=list(templates.TYPES), description="Type of engagement: picks the proposal template (general, report, data, design, training)"),
      "notes": f(), "denylist": f("array", items=f()), "items": ENGAGEMENT_ITEMS}, [], False, False, engagements.save),
    ("drucker_item_save", "Add or update one item of an engagement (scope, milestone, material, decision, payment, assumption, question). Include id inside item to update.",
     {**EID, "kind": f(enum=ITEM_KINDS), "item": OBJ}, ["engagement_id", "kind", "item"], False, False,
     lambda a: engagements.save_item(a["engagement_id"], a["kind"], a["item"])),
    ("drucker_item_delete", "Remove one item from an engagement; the removal stays in the history.",
     {**EID, "item_id": f()}, ["engagement_id", "item_id"], False, True, lambda a: engagements.delete_item(a["engagement_id"], a["item_id"])),
    ("drucker_history", "Timeline of every change in an engagement, newest first, with old and new values.",
     {**EID, "limit": f("integer", minimum=1, maximum=1000)}, ["engagement_id"], True, False,
     lambda a: engagements.history(a["engagement_id"], a.get("limit", 200))),
    ("drucker_scope_compare", "Compare initial request, agreement and a new request (text or items). Classifies each item as added, removed, ambiguous, already_included or unchanged; gives effort as an hours range with the reason (format change vs pipeline rework) and three commercial options: include, change order with range, defer. Deterministic matching; uncertain matches stay ambiguous. With engagement_id it uses the stored scope and deliverables. Money only if hourly_rate {min,max,currency} is given.",
     {"engagement_id": f(), "initial": f(description="text or list of items"), "agreement": f(description="text or list of items"),
      "request": f(description="text or list of items; required. An item may be {text, id, touches, hours}: hours (number, [min,max] or {min,max}) is used as given"), "request_mode": f(enum=["delta", "full"], description="delta: only new asks; full: whole new scope"),
      "context": OBJ, "bands": OBJ, "hourly_rate": OBJ,
      "synonyms": f("array", description="Extra groups of words that mean the same, e.g. [[\"informe\", \"reporte\"]]; added to the engagement's and the shared ones")},
     ["request"], True, False, _scope_compare),
    ("drucker_scope_check", "Is this already agreed? (¿entra en lo acordado?) Give a message, an email or a transcript: the sentences that ask for something are compared with the agreed scope of the engagement it belongs to (engagement_id, or the open one whose client, name and scope it talks about). Answers in one sentence with the hours outside, and each request with its class. Nothing is saved; drucker_scope_decide records what is decided.",
     {"text": f(), "engagement_id": f(), "title": f(description="Subject of the message"), "about": f(description="Family address of where it was written")}, ["text"], True, False,
     lambda a: asks.scope_check(a["text"], a.get("engagement_id"), a.get("title", ""), a.get("about"), _scope_compare)),
    ("drucker_proposal", "Draft a proposal from an engagement (format json, md, html or docx; the template follows the engagement type). Each sentence is tagged verified (with its source), assumption or question. md/html are refused while the text contains a deny-listed internal name; json always returns the violations.",
     {**EID, "format": f(enum=["json", "md", "html", "docx"], description="docx writes a Word file under the data folder and returns its path, size and sha256"),
      "denylist": f("array", items=f()), "template": f(enum=list(templates.TYPES), description="Proposal template; defaults to the engagement's own type")},
     ["engagement_id"], False, False,
     lambda a: proposal.proposal(a["engagement_id"], a.get("format", "json"), None, a.get("denylist"), a.get("template"))),
    ("drucker_review", "Review desk: versions with hashes, comments with anchor and status, which comments are stale (a later, different version exists) or addressed, and the single version to deliver. Give deliverable_id for one desk or engagement_id for all.",
     {**DID, **EID}, [], True, False, _review),
    ("drucker_attention", "What needs attention in every open engagement: overdue and near dates, versions waiting for review, changes asked for, accepted results not sent back yet, cited proofs that changed, open questions and pending payments (totals kept per currency). Each entry carries the address that opens it. Overdue is worked out from the stored date; nothing is written.",
     {"days": f("integer", minimum=0, maximum=365, description="How far ahead counts as near; default 7"), "include_later": f("boolean")}, [], True, False,
     lambda a: attention.attention(a.get("days", attention.SOON_DAYS), a.get("include_later", False))),
    ("drucker_breakdown", "Split an engagement into deliverables in one step, each with its due date and acceptance criteria. All are saved or none.",
     {**EID, "deliverables": f("array", items=f("object", properties=BRIEF, required=["name"], additionalProperties=False))},
     ["engagement_id", "deliverables"], False, False, lambda a: review.breakdown(a["engagement_id"], a["deliverables"])),
    ("drucker_deliverable_save", "Create a deliverable or, with deliverable_id, change its name, kind, due date or acceptance criteria. Only the fields given change; criteria replaces the list and keeps what was already reviewed for the texts that stay.",
     {**EID, **BRIEF, "deliverable_id": f()}, ["engagement_id"], False, False,
     lambda a: review.save_deliverable(a["engagement_id"], a.get("name"), a.get("kind", ""), a.get("deliverable_id"),
                                       **{k: a[k] for k in ("due", "criteria", "hours") if k in a})),
    ("drucker_deliverable_delete", "Remove a deliverable with its versions and comments; the removal stays in the history.",
     DID, ["deliverable_id"], False, True, lambda a: review.delete_deliverable(a["deliverable_id"])),
    ("drucker_version_review", "Accept a version or ask for changes, with the ids of the acceptance criteria it meets and a note. Accepting also marks it as the version to deliver.",
     {"version_id": f(), "outcome": f(enum=["accepted", "changes"]), "checked": f("array", items=f(), description="Ids of the criteria met"), "note": f()},
     ["version_id", "outcome"], False, False, lambda a: review.review_version(a["version_id"], a["outcome"], a.get("checked"), a.get("note", ""))),
    ("drucker_version_return", "Send a reviewed version back to the app whose decision started the engagement, with its document, the criteria met and the proofs that changed. Repeating it recovers the same delivery.",
     {"version_id": f()}, ["version_id"], False, False, lambda a: handoffs.return_version(a["version_id"])),
    ("drucker_basis_check", "Ask each app that owns a cited proof whether the text cited is still current. States: current, kept (the document changed, the quoted text did not), changed (with the text it has now when known), missing, unavailable or unsupported. The answer is kept in the engagement.",
     EID, ["engagement_id"], False, False, lambda a: handoffs.check_basis(a["engagement_id"])),
    ("drucker_basis_accept", "After looking at a changed proof, take the corrected source as the new basis of the work. position comes from drucker_basis_check; the revision first cited stays in the history.",
     {**EID, "position": f("integer", minimum=0), "note": f()}, ["engagement_id", "position"], False, False,
     lambda a: handoffs.accept_basis(a["engagement_id"], a["position"], a.get("note", ""))),
    ("engagement_from_decision", "Receive a decision from the family as an engagement with its first deliverable, due date, acceptance criteria and cited proofs. Repeating a request id returns the same engagement.",
     _envelope(handoffs.DecisionEnvelope), ENVELOPE, False, False, handoffs.engagement_from_decision),
    ("attach_delivery_revision", "Receive a document as the next version of the engagement's deliverable and add any acceptance criteria it brings. Repeating a request id returns the same version.",
     _envelope(handoffs.RevisionEnvelope), ENVELOPE, False, False, handoffs.attach_delivery_revision),
    ("family_delivery_get", "Look up a received family delivery by its request id.", {"request_id": f()}, ["request_id"], True, False,
     lambda a: handoffs.delivery_get(a["request_id"])),
    ("family_reference_status", "Say whether the Drucker records cited by another app are still at the revision it cited.",
     {"quotes": f("array", items=OBJ, description="[{source: {uri, revision, locator?}, excerpt?}]")}, ["quotes"], True, False,
     lambda a: handoffs.reference_status(a["quotes"])),
    ("drucker_version_add", "Add the next version of a deliverable. file_ref is a local path, URL, family address or Atlas pointer; a local file is hashed (sha256). A declared sha256 that does not match is refused.",
     {**DID, "file_ref": f(description="path | url | {kind, ref, atlas}"), "sha256": f(), "note": f()}, ["deliverable_id", "file_ref"], False, False,
     lambda a: review.add_version(a["deliverable_id"], a["file_ref"], a.get("sha256"), a.get("note", ""))),
    ("drucker_comment_add", "Add feedback anchored to one version, optionally to a page, region, time range or object/cell: anchor {kind: page|region|time|object, value}.",
     {"version_id": f(), "text": f(), "author": f(), "anchor": OBJ}, ["version_id", "text"], False, False,
     lambda a: review.add_comment(a["version_id"], a["text"], a.get("author", ""), a.get("anchor"))),
    ("drucker_comment_status", "Set a comment open, fixed (needs fixed_in: a later version) or wontfix.",
     {"comment_id": f(), "status": f(enum=["open", "fixed", "wontfix"]), "fixed_in": f(description="version number or id")}, ["comment_id", "status"], False, False,
     lambda a: review.set_comment_status(a["comment_id"], a["status"], a.get("fixed_in"))),
    ("drucker_deliver_select", "Mark exactly one version of a deliverable as the one to deliver.",
     {**DID, "version": f()}, ["deliverable_id", "version"], False, False, lambda a: review.set_to_deliver(a["deliverable_id"], a["version"])),
    ("drucker_package_verify", "Check a delivery package without writing anything: files exist, hashes match, exports open (zip/JSON/CSV/PDF/PNG/GLB/STL basic validation), data sources authorised, instructions and limitations present. Returns ready true only if every check passes.",
     PKG, ["deliverable_id", "version"], True, False, lambda a: package.verify_only(a["deliverable_id"], a["version"], a.get("spec"))),
    ("drucker_package", "Assemble the delivery package of a version: verify, then write manifest.json and package.zip in the data folder. Not ready (and no zip) if any check fails. Without spec, the version's own local file is the editable file.",
     PKG, ["deliverable_id", "version"], False, False, lambda a: package.build(a["deliverable_id"], a["version"], a.get("spec"))),
    ("drucker_settings", "Read or change the settings shared by every engagement: the client-facing deny-list (internal names that must never appear in proposals) and the effort bands every scope comparison uses (hours as [min, max] per family: format.per_deliverable, content.base/per_deliverable, pipeline.base/per_extra, quantity.per_unit, clarify.base) and the shared synonym groups. Pass denylist to replace the list; pass bands with only the parts to change (bands {} restores the defaults); pass synonyms (list of word groups) to replace the shared ones. With none of them it only reads.",
     {"denylist": f("array", items=f()),
      "bands": f("object", description="{family: {part: [min_hours, max_hours]}}; {} = back to the default bands"),
      "synonyms": f("array", items=f("array", items=f()), description="Shared groups of words that mean the same, e.g. [[\"informe\", \"reporte\"]]")}, [], False, False, _settings),
    ("drucker_bands_suggest", "Propose effort bands from the real hours recorded (items of kind effort) in closed engagements: per family and part the number of samples, min, max, mean, median, standard deviation, 10th and 90th percentile, the proposed [min, max], the current band and a reliability word (ok, scattered, insufficient). Nothing is applied: send the returned bands to drucker_settings to adopt them. status defaults to closed; min_samples to 3.",
     {"status": f(enum=["closed", "active", "paused", "lead", "any"]), "min_samples": f("integer", minimum=1, maximum=1000)}, [], True, False,
     lambda a: calibration.suggest(a.get("status", "closed"), a.get("min_samples", calibration.MIN_SAMPLES))),
    ("drucker_refs_resolve", "Read now, from the app that owns them, every reference the engagement holds to People (client name), Ledger (payment amount and date, compared with the stored amount) and Atlas (file path, whether it exists and its SHA-256). Nothing is copied or stored. Each item says state ok, missing, not_found or unavailable (the owner app or the hub is not running). app filters to people, ledger or atlas.",
     {**EID, "app": f(enum=["people", "ledger", "atlas"])}, ["engagement_id"], True, False, _refs),
    ("drucker_synonyms", "Read or replace the synonym groups used when comparing this engagement's scope (e.g. [[\"informe\", \"reporte\"], [\"cuadro de mando\", \"panel\"]]): the first word of a group is the one the others are read as. Give groups to replace (an empty list clears them); without it only reads. Shared groups live in drucker_settings.",
     {**EID, "groups": f("array", items=f("array", items=f()))}, ["engagement_id"], False, False, _synonyms),
    ("drucker_proposal_templates", "The proposal templates by type of engagement (general, report, data, design, training) with the method, terms and questions each one adds. Set the type with drucker_engagement_save kind, or pass template to drucker_proposal.",
     {}, [], True, False, _templates),
    ("drucker_scope_decide", "Record the commercial option chosen for a scope request as a decision in the engagement's decision log: include, change_order (needs hours {min,max}; money optional), defer or specify. Copy hours and money from the comparison's effort. Include and change_order also add an agreed scope item marked as a change (add_to_scope false to skip). Choosing again for the same request replaces the earlier decision in the report but keeps it in the log.",
     {**EID, "request": f(description="Text of the scope request"), "option": f(enum=list(decisions.OPTIONS)),
      "hours": f("object", description="{min, max} hours that were on the table"), "money": f("object", description="{min, max, currency}"),
      "why": f(), "who": f(), "date": f(description="YYYY-MM-DD, default today"), "add_to_scope": f("boolean"),
      "affected_versions": f("array", items=f(), description="Latest version IDs in this engagement. Opens one review comment per selected version on include or change_order.")},
     ["engagement_id", "request", "option"], False, False,
     lambda a: decisions.decide(a["engagement_id"], a["request"], a["option"], a.get("hours"), a.get("money"), a.get("why", ""), a.get("who", ""),
                                a.get("date"), a.get("add_to_scope", True), affected_versions=a.get("affected_versions"))),
    ("drucker_change_orders", "Report of the change orders accepted for the engagement: each with its range of hours, money, date, who decided and why, the totals, and what was included, deferred or sent to specify. When a request was decided more than once only the latest counts; earlier ones are listed as superseded. format md adds the report as Markdown.",
     {**EID, "format": f(enum=["json", "md"])}, ["engagement_id"], True, False,
     lambda a: decisions.change_orders(a["engagement_id"], a.get("format", "json"))),
    ("drucker_example", "Invented sample engagement, scope-comparison input and package spec shape. Read-only; nothing is stored.",
     {}, [], True, False, lambda a: {"engagement": examples.example_engagement(), "scope_compare": examples.example_scope(),
                                      "package_spec": {"editable_files": ["path/source.ext"], "exports": [{"path": "path/out.pdf"}],
                                                       "data_sources": [{"name": "sales.csv", "authorised": True}], "instructions": "How to rebuild...",
                                                       "examples": [], "limitations": ["..."]}}),
]
HANDLERS = {s[0]: s[6] for s in SPECS}


def catalogue():
    return [{"name": n, "description": d,
             "inputSchema": {"type": "object", "properties": {**p, "lang": LANG}, "required": r,
                             "additionalProperties": False,
                             **({"$defs": ITEM_DEFINITIONS} if n == "drucker_engagement_save" else {})},
             "annotations": {"readOnlyHint": ro, "destructiveHint": de, "openWorldHint": False}}
            for n, d, p, r, ro, de, _ in SPECS]


def call(name, arguments=None):
    if name not in HANDLERS:
        raise err("e.unknown_tool", status=404, name=name)
    args = arguments or {}
    if not isinstance(args, dict):
        raise err("e.args_object")
    args = dict(args)
    lang = args.pop("lang", None)
    if lang not in (None, "") and lang not in texts.LANGS:
        raise err("e.lang")
    with texts.using(lang or None):
        spec = next(s for s in SPECS if s[0] == name)
        for req in spec[3]:
            if args.get(req) in (None, ""):
                raise err("e.required", name=req)
        unknown = set(args) - set(spec[2])
        if unknown:
            raise err("e.unknown_args", names=", ".join(sorted(unknown)))
        return HANDLERS[name](args)
