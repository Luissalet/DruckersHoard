"""Engagements as things for the family, a question other apps can ask, hours, and changes an agent proposes."""
import pytest
from fastapi.testclient import TestClient

from drucker import app as main, asks, engagements, review, tools
from helpers import make_files

client = TestClient(main.app)
MESSAGE = """Hola:

Necesitamos también tres renders 3D para redes sociales.
¿Podéis añadir una animación de 20 segundos?

Un saludo"""


@pytest.fixture
def engagement():
    found = engagements.save({"name": "Lámpara Alba", "client_name": "Taller Norte", "currency": "EUR"})
    for title in ("Modelo 3D de la lámpara", "Tres renders para redes sociales"):
        engagements.save_item(found["id"], "scope", {"title": title})
    review.breakdown(found["id"], [{"name": "Modelo", "kind": "stl", "due": "2027-01-15", "hours": 12, "criteria": ["Cierra sin huecos"]}, {"name": "Renders", "hours": 5.5}])
    return engagements.get(found["id"])


def test_hours_are_saved_changed_and_refused(engagement):
    model = engagement["deliverables"][0]
    assert model["hours"] == 12
    assert client.patch(f"/api/deliverables/{model['id']}", json={"name": "Modelo", "hours": 8}).json()["hours"] == 8
    assert client.patch(f"/api/deliverables/{model['id']}", json={"name": "Modelo"}).json()["hours"] == 8
    assert client.patch(f"/api/deliverables/{model['id']}", json={"name": "Modelo", "hours": None}).json()["hours"] is None
    assert client.patch(f"/api/deliverables/{model['id']}", json={"name": "Modelo", "hours": -3}).status_code == 422


def test_a_message_is_compared_with_the_engagement_it_is_about(engagement):
    assert asks.requests_in(MESSAGE) == ["Necesitamos también tres renders 3D para redes sociales.", "¿Podéis añadir una animación de 20 segundos?"]
    assert asks.requests_in("- [ ] un logotipo\n- [x] un cartel") == ["un logotipo", "un cartel"]
    answer = tools.call("drucker_scope_check", {"text": MESSAGE, "title": "Re: Lámpara Alba"})
    assert answer["engagement"] == "Lámpara Alba" and answer["answer"]["verdict"] in ("partly", "no")
    assert any("animación" in item["text"] and item["class"] == "added" for item in answer["items"])
    assert "Lámpara Alba" in answer["answer"]["text"]["es"] and "Lámpara Alba" in answer["answer"]["text"]["en"]
    assert tools.call("drucker_scope_check", {"text": "Tres renders para redes sociales", "engagement_id": engagement["id"]})["answer"]["verdict"] == "yes"
    assert tools.call("drucker_scope_check", {"text": "Necesitamos cambiar las ruedas de la furgoneta"})["answer"]["verdict"] == "unknown"


def test_things_show_and_give_what_other_apps_can_use(engagement, tmp_path):
    things = {(thing["kind"], thing["title"]): thing for thing in client.get("/api/family/things").json()["things"]}
    whole, model = things[("engagement", "Lámpara Alba")], things[("deliverable", "Modelo")]
    shown = client.get("/api/family/things/preview", params={"uri": whole["uri"]}).json()["blocks"]
    assert {fact["label"]["es"]: fact["value"] for fact in shown[0]["items"]}["Cliente"] == "Taller Norte"
    given = client.get("/api/family/material", params={"uri": whole["uri"], "type": "task/json"}).json()
    rows = (given.get("data") or given.get("json") or given)["tasks"]
    assert [(row["title"], row.get("hours")) for row in rows] == [("Modelo", 12), ("Renders", 5.5)]
    assert "Modelo" in client.get("/api/family/material", params={"uri": whole["uri"], "type": "text/markdown"}).json()["text"]
    review.add_version(model["uri"].rsplit("/", 1)[1], make_files(tmp_path)["part.stl"])
    assert client.get("/api/family/things/preview", params={"uri": model["uri"]}).json()["blocks"][0]["as"] == "mesh"


def test_an_agent_proposes_and_the_person_keeps_some(engagement):
    store = main.proposals
    store.close()
    store.data_dir = main.db.data_dir()
    headers = {"Authorization": f"Bearer {main.token()}", "X-Hoard-Mode": "propose", "X-Agent-Session": "s1"}
    model = engagement["deliverables"][0]
    answer = client.post("/api/agent/call", headers=headers, json={"name": "drucker_deliverable_save", "reason": "Llega el molde más tarde", "arguments": {
        "engagement_id": engagement["id"], "deliverable_id": model["id"], "name": "Modelo cerrado", "due": "2027-01-22", "hours": 14}}).json()
    done = answer.get("proposal") or answer["result"]["proposal"]
    assert done["applied"] is False and engagements.get(engagement["id"])["deliverables"][0]["due"] == "2027-01-15"
    whole = client.get(f"/api/family/proposals/{done['id']}").json()
    changes = {change["path"].rsplit("/", 1)[1]: change["id"] for change in whole.get("proposal", whole)["changes"]}
    assert set(changes) == {"name", "due", "hours"}
    result = client.post(f"/api/family/proposals/{done['id']}/decide", json={"keep": [changes["due"], changes["hours"]], "discard": [changes["name"]]}).json()
    assert result["ok"] and not result["failed"], result
    now = engagements.get(engagement["id"])["deliverables"][0]
    assert (now["name"], now["due"], now["hours"]) == ("Modelo", "2027-01-22", 14)
    client.post(f"/api/family/proposals/{done['id']}/undo", json={"changes": [changes["due"]]})
    now = engagements.get(engagement["id"])["deliverables"][0]
    assert (now["due"], now["hours"]) == ("2027-01-15", 14)
    store.close()


def test_a_new_scope_point_is_proposed_whole(engagement):
    store = main.proposals
    store.close()
    store.data_dir = main.db.data_dir()
    headers = {"Authorization": f"Bearer {main.token()}", "X-Hoard-Mode": "propose", "X-Agent-Session": "s2"}
    answer = client.post("/api/agent/call", headers=headers, json={"name": "drucker_item_save", "arguments": {"engagement_id": engagement["id"], "kind": "scope", "item": {"title": "Animación de 20 segundos"}}}).json()
    done = answer.get("proposal") or answer["result"]["proposal"]
    assert len(engagements.get(engagement["id"])["items"]["scope"]) == 2
    client.post(f"/api/family/proposals/{done['id']}/decide", json={"keep": "all"})
    assert "Animación de 20 segundos" in [item["title"] for item in engagements.get(engagement["id"])["items"]["scope"]]
    store.close()
