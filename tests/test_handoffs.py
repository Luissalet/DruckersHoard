from datetime import date, timedelta

import pytest

from drucker import attention, engagements, handoffs, links, review, tools
from drucker.errors import DruckerError

DECISION = {"source": {"uri": "hoard://coase/case/case_demo", "locator": "decision:d1", "revision": "2026-12-16T10:00:00"}, "excerpt": "Avanzar · Elegir el proveedor B"}
PROOF = {"source": {"uri": "hoard://hypatia/document/src_demo", "locator": "ord:3/chunk:9/page:2", "revision": "a" * 64}, "excerpt": "El coste baja un 12 %."}


def envelope(request_id="coase-1", **payload):
    return {"v": 1, "request_id": request_id, "flow_id": "d1", "origin": DECISION["source"], "scope": {"sphere": "work", "project": "p1"},
            "project": {"uri": "hoard://atlas/project/p1", "revision": "1"},
            "payload": {"decision": DECISION, "deliverable": "Informe de compra", "due": "2027-01-15", "criteria": ["Compara tres ofertas", "Cita el coste"],
                        "evidence": [PROOF], **payload}}


def revision(engagement, request_id="coase-2", **payload):
    body = envelope(request_id)
    body["payload"] = {"engagement": engagement, "document": {"uri": "hoard://atlas/file/f1", "revision": "b" * 64},
                       "criteria": ["Cita el coste", "Incluye un resumen"], **payload}
    return body


def received():
    reply = tools.call("engagement_from_decision", envelope())
    return reply, engagements.get(reply["result"]["uri"].rsplit("/", 1)[-1])


def test_a_decision_becomes_dated_work_with_its_proofs_once():
    reply, e = received()
    assert reply["status"] == "done" and reply["result"]["uri"].startswith("hoard://drucker/engagement/")
    assert tools.call("engagement_from_decision", envelope()) == reply == tools.call("family_delivery_get", {"request_id": "coase-1"})
    assert tools.call("engagement_from_decision", envelope(deliverable="Otro"))["code"] == "request_mismatch"
    assert len(engagements.list_engagements()) == 1
    work = e["deliverables"][0]
    assert (work["name"], work["due"], [c["text"] for c in work["criteria"]]) == ("Informe de compra", "2027-01-15", ["Compara tres ofertas", "Cita el coste"])
    assert [i["role"] for i in e["basis"]["items"]] == ["decision", "evidence"]
    assert e["basis"]["items"][1]["address"] == "hoard://hypatia/document/src_demo#ord:3/chunk:9/page:2"


def test_two_document_revisions_keep_the_decision_and_their_reviews(monkeypatch):
    reply, e = received()
    first = tools.call("attach_delivery_revision", revision(reply["result"]))
    second = tools.call("attach_delivery_revision", revision(reply["result"], "coase-3", document={"uri": "hoard://atlas/file/f1", "revision": "c" * 64}))
    assert [first["result"]["locator"], second["result"]["locator"]] == ["version:1", "version:2"]
    desk = review.desk(e["deliverables"][0]["id"])
    assert [c["text"] for c in desk["criteria"]] == ["Compara tres ofertas", "Cita el coste", "Incluye un resumen"]
    assert desk["basis"]["items"][0]["address"].endswith("#decision:d1") and desk["state"] == "review"
    with pytest.raises(DruckerError):
        handoffs.return_version(desk["versions"][1]["id"])

    sent = []

    def coase(owner, tool, args=None, timeout=10):
        sent.append((owner, tool, args))
        return {"ok": True, "kind": "", "data": {"status": "done", "request_id": args["request_id"], "result": {"uri": "hoard://coase/case/case_demo", "locator": "delivery:x", "revision": "1"}}}

    monkeypatch.setattr(links, "call", coase)
    met = [c["id"] for c in desk["criteria"][:2]]
    desk = tools.call("drucker_version_review", {"version_id": desk["versions"][1]["id"], "outcome": "accepted", "checked": met, "note": "Falta el resumen"})
    assert desk["state"] == "accepted" and desk["to_deliver"] == 2 and any("Incluye un resumen" in w for w in desk["warnings"])
    assert [i["kind"] for i in attention.attention()["items"]] == ["return"]
    desk = tools.call("drucker_version_return", {"version_id": desk["versions"][1]["id"]})
    assert desk["versions"][1]["returned"]["status"] == "done" and not attention.attention()["items"]
    owner, tool, args = sent[0]
    assert (owner, tool) == ("coase", "decision_receive_delivery")
    assert args["payload"]["checked"] == [0, 1] and args["payload"]["document"] == {"uri": "hoard://atlas/file/f1", "revision": "c" * 64}
    assert args["payload"]["engagement"] == reply["result"]
    tools.call("drucker_version_return", {"version_id": desk["versions"][1]["id"]})
    assert len(sent) == 1


def test_a_corrected_source_marks_the_work_until_it_is_accepted(monkeypatch):
    _, e = received()

    def owners(owner, tool, args=None, timeout=10):
        if owner == "coase":
            return {"ok": False, "kind": "app_down", "error": "stopped", "data": None}
        return {"ok": True, "data": {"items": [{"state": "changed", "current_revision": "d" * 64, "current_excerpt": "El coste baja un 4 %."}]}}

    monkeypatch.setattr(links, "call", owners)
    held = tools.call("drucker_basis_check", {"engagement_id": e["id"]})
    assert held["outdated"] == [1] and held["unavailable_apps"] == ["coase"] and held["items"][0]["state"] == "unavailable"
    assert any("prueba" in w.lower() for w in review.desk(e["deliverables"][0]["id"], lang="es")["warnings"])
    assert "basis" in [i["kind"] for i in attention.attention()["items"]]
    monkeypatch.setattr(links, "call", lambda *a, **k: {"ok": False, "kind": "hub_down", "error": "", "data": None})
    assert tools.call("drucker_basis_check", {"engagement_id": e["id"]})["outdated"] == [1]
    held = tools.call("drucker_basis_accept", {"engagement_id": e["id"], "position": 1, "note": "Revisado"})
    assert not held["outdated"] and held["items"][1]["excerpt"] == "El coste baja un 4 %." and held["items"][1]["accepted"]["previous"]["revision"] == "a" * 64


def test_breakdown_dates_and_the_attention_tray():
    e = engagements.save({"name": "Rediseño", "client_name": "Ejemplo SL", "status": "active"})
    late, soon = (date.today() - timedelta(days=2)).isoformat(), (date.today() + timedelta(days=3)).isoformat()
    out = tools.call("drucker_breakdown", {"engagement_id": e["id"], "deliverables": [{"name": "Guion", "due": late, "criteria": ["Una página"]}, {"name": "Montaje", "due": soon}]})
    with pytest.raises(DruckerError):
        tools.call("drucker_breakdown", {"engagement_id": e["id"], "deliverables": [{"name": "Bien"}, {"name": "Mal", "due": "mañana"}]})
    assert len(engagements.get(e["id"])["deliverables"]) == 2
    engagements.save_item(e["id"], "question", {"text": "¿Qué formato?"})
    engagements.save_item(e["id"], "payment", {"title": "Anticipo", "amount": 100, "status": "issued"})
    tray = tools.call("drucker_attention")
    assert [(i["kind"], i["when"]) for i in tray["items"]] == [("deliverable", "overdue"), ("deliverable", "soon"), ("payment", "open"), ("question", "open")]
    assert tray["payments"] == {"EUR": 100}
    agenda = attention.agenda(date.today() - timedelta(days=7), date.today() + timedelta(days=7), "")
    assert [(i["title"], i["kind"]) for i in agenda] == [("Guion", "delivery"), ("Montaje", "delivery")]
    guion = out["deliverables"][0]
    kept = review.save_deliverable(None, None, "", guion["id"], criteria=["Una página", "Sin jerga"])
    assert kept["criteria"][0]["id"] == guion["criteria"][0]["id"] and kept["due"] == late
    engagements.save({"id": e["id"], "status": "closed"})
    assert not tools.call("drucker_attention")["items"]
    review.delete_deliverable(guion["id"])
    assert len(engagements.get(e["id"])["deliverables"]) == 1
