"""Accepted scope decisions request review of exactly the versions a person selected."""
import pytest
from fastapi.testclient import TestClient

from drucker import decisions, engagements, review
from drucker.app import app
from drucker.errors import DruckerError


def version(did, n):
    return review.add_version(did, f"https://example.invalid/{n}", sha256="d" * 64)["versions"][-1]["id"]


@pytest.fixture
def docs():
    eid = engagements.save({"name": "Informe"})["id"]
    a = review.save_deliverable(eid, "Resultados")["id"]
    b = review.save_deliverable(eid, "Apéndice")["id"]
    review.save_deliverable(eid, "Sin versiones")
    return eid, a, b, version(a, 1), version(b, 1)


def test_link_one_comment_per_selected_version_and_follow_explicit_review(docs):
    eid, a, b, va, vb = docs
    targets = decisions.change_orders(eid)["review_targets"]
    assert [v["version_id"] for v in targets] == [va, vb]
    saved = decisions.decide(eid, "Exportar PDF", "change_order", [2, 4], why="Archivo", who="Equipo",
                             affected_versions=[va, vb, va])
    assert [r["version_id"] for r in saved["reviews"]] == [va, vb]
    ca, cb = (r["comment_id"] for r in saved["reviews"])
    assert review.desk(a)["comments"][0]["author"] == "Equipo"
    assert len(review.desk(a)["comments"]) == 1
    assert review.desk(b)["comments"][0]["text"] == saved["decision"]["what"]
    one = decisions.change_orders(eid)["change_orders"][0]
    assert one["decision_id"] == saved["decision"]["id"]
    assert [p["status"] for p in one["affected"]] == ["pending_update", "pending_update"]
    va2 = version(a, 2)
    two = decisions.change_orders(eid, "md", lang="es")
    assert "Resultados · v1 → v2 · Nueva versión sin revisar" in two["content"]
    assert two["change_orders"][0]["affected"][0]["status"] == "pending_review"
    with pytest.raises(DruckerError):
        review.set_comment_status(ca, "fixed", va)
    review.set_comment_status(ca, "fixed", va2)
    review.set_comment_status(cb, "wontfix")
    va3 = version(a, 3)
    report = decisions.change_orders(eid, "md")
    assert "Resultados · v1 → v3 · Fixed in v2" in report["content"]
    x, y = report["change_orders"][0]["affected"]
    assert x["status"] == "fixed" and y["status"] == "wontfix"
    assert [x[k]["id"] for k in ("initial", "fixed_in", "latest")] == [va, va2, va3]
    assert x["initial"]["sha256"] == "d" * 64 and "file_ref" not in x["initial"]
    review.set_comment_status(ca, "open")
    assert decisions.change_orders(eid)["change_orders"][0]["affected"][0]["status"] == "pending_review"


def test_stale_selection_preserves_all_existing_records_and_permits_explicit_retry(docs):
    eid, a, b, va, vb = docs
    vb2 = version(b, 2)
    old_history = engagements.history(eid)
    client = TestClient(app)
    payload = {"request": "Otro formato", "option": "include", "affected_versions": [va, vb], "lang": "es"}
    url = f"/api/engagements/{eid}"
    denied = client.post(url + "/decide", json=payload)
    assert denied.status_code == 422 and "versión más reciente" in denied.json()["error"]
    assert engagements.history(eid) == old_history
    assert not review.desk(a)["comments"] and not review.desk(b)["comments"]
    assert not engagements.get(eid)["items"]["scope"]
    refreshed = client.get(url + "/change-orders").json()
    assert not refreshed["included"] and refreshed["review_targets"][1]["version_id"] == vb2
    result = client.post(url + "/decide", json={**payload, "affected_versions": [va, vb2]}).json()
    assert [r["version_id"] for r in result["reviews"]] == [va, vb2]
    decisions.decide(eid, payload["request"], "defer")
    current = decisions.change_orders(eid)
    assert not current["included"] and not current["deferred"][0]["affected"]
    assert len(current["superseded"][0]["affected"]) == 2


def test_comment_storage_failure_rolls_back_whole_decision(docs, monkeypatch):
    eid, a, _, va, vb = docs
    initial = engagements.history(eid)
    insert = review._insert_comment

    def fail_on_second(conn, row, *args):
        if row["id"] == vb:
            raise RuntimeError("Storage error")
        return insert(conn, row, *args)

    monkeypatch.setattr(review, "_insert_comment", fail_on_second)
    with pytest.raises(RuntimeError, match="Storage error"):
        decisions.decide(eid, "Otra petición", "include", affected_versions=[va, vb])
    assert engagements.history(eid) == initial and not review.desk(a)["comments"]
    items = engagements.get(eid)["items"]
    assert not items["decision"] and not items["scope"]


def test_invalid_cross_engagement_or_unapproved_selection_is_rejected(docs):
    eid, a, _, va, _ = docs
    other = engagements.save({"name": "Segundo encargo"})["id"]
    foreign = version(review.save_deliverable(other, "Resultados")["id"], 1)
    for opt, versions in [("specify", [va]), ("defer", [va]), ("include", [va, foreign]),
                          ("include", [va, "missing"]), ("include", va), ("include", [1]), ("include", [{}])]:
        with pytest.raises(DruckerError):
            decisions.decide(eid, "Otra petición", opt, affected_versions=versions)
    assert not engagements.get(eid)["items"]["decision"] and not review.desk(a)["comments"]
    assert decisions.decide(eid, "Otra petición", "include")["reviews"] == []
