from fastapi.testclient import TestClient

from drucker import family_memory
from drucker.app import app, token


def fixture_deliverable(client, status, title):
    engagement = client.post("/api/engagements", json={
        "name": "Invented contract",
        "client_name": "Client fixture",
        "notes": "Private fixture notes",
        "status": status,
    }).json()
    response = client.post(f"/api/engagements/{engagement['id']}/deliverables", json={"name": title})
    assert response.status_code == 200
    deliverable = response.json()
    return engagement["id"], f"hoard://drucker/deliverable/{deliverable['id']}"


def agent_call(client, tool, args):
    return client.post("/api/agent/call", headers={"Authorization": f"Bearer {token()}"},
                       json={"name": tool, "arguments": args}).json()


def test_browser_and_agent_search_use_only_saved_deliverable_title(monkeypatch):
    calls = []

    def memory(**request):
        calls.append(request)
        return {"ok": True, "items": [{"uri": "hoard://fixture/document/a", "title": "Synthetic result"}],
                "apps": [{"app": "fixture", "url": "https://external.test"}]}

    monkeypatch.setattr(family_memory.fam_related, "related", memory)
    with TestClient(app) as client:
        _, uri = fixture_deliverable(client, "active", "Copper workshop plans")
        response = client.get("/api/family/related", params={
            "uri": uri, "title": "Ignored title", "scope": "Ignored scope", "text": "Ignored text", "limit": 1,
        })
        assert response.headers["cache-control"] == "no-store"
        assert response.json()["apps"] == [{"app": "fixture", "url": ""}]
        assert agent_call(client, "drucker_related", {"uri": uri})["result"] == response.json()

    assert calls == 2 * [{"uri": uri, "title": "Copper workshop plans", "scope": "personal",
                          "exclude_app": "drucker", "limit": 6, "timeout_s": family_memory.RELATED_TIMEOUT_S}]


def test_private_missing_or_generic_items_do_not_reach_memory(monkeypatch):
    def unexpected(**request):
        raise AssertionError(request)

    monkeypatch.setattr(family_memory.fam_related, "related", unexpected)
    with TestClient(app) as client:
        for status in ("lead", "closed"):
            eid, uri = fixture_deliverable(client, status, "Copper workshop plans")
            for address in (uri, f"hoard://drucker/engagement/{eid}", uri + "#page:2"):
                assert client.get("/api/family/related", params={"uri": address}).json()["reason"] == "declined"
        _, generic = fixture_deliverable(client, "paused", "Report")
        assert client.get("/api/family/related", params={"uri": generic}).json()["reason"] == "no_query"
        assert client.get("/api/family/related", params={"uri": "hoard://drucker/deliverable/missing"}).json()["reason"] == "declined"
        assert client.get("/api/family/related", params={"uri": "https://outside.test"}).json()["reason"] == "declined"


def test_related_preserves_failed_memory_states_and_serves_shared_scripts(monkeypatch):
    with TestClient(app) as client:
        _, uri = fixture_deliverable(client, "paused", "Copper workshop plans")
        for reason in ("timeout", "memory_unavailable", "memory_error"):
            monkeypatch.setattr(family_memory.fam_related, "related",
                                lambda **request: {"ok": False, "reason": reason, "items": []})
            answer = client.get("/api/family/related", params={"uri": uri}).json()
            assert answer["ok"] is False and answer["reason"] == reason
        for js in ("uri-links.js", "related.js"):
            response = client.get(f"/api/family/{js}")
            assert response.status_code == 200
            assert "javascript" in response.headers["content-type"]
        assert client.get("/api/family/open", params={"uri": "https://outside.test"}).status_code == 400
        object_id = uri.rsplit("/", 1)[-1]
        answer = agent_call(client, "drucker_address_resolve", {"kind": "deliverable", "id": object_id})
        assert answer["result"]["uri"] == uri
