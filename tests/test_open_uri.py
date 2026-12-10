"""x-family.open: the Hub's own resolver turns an engagement's or a deliverable's URI into the page that shows it."""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from drucker.app import app

ROOT = Path(__file__).resolve().parent.parent
HUB = Path(os.environ.get("HOARD_HUB_DIR") or ROOT.parent / "Hoard Hub")

# (uri, path expected under the app's address)
CASES = [
    ("hoard://drucker/engagement/e_1a2b", "/#/encargos/e_1a2b"),
    ("hoard://drucker/deliverable/d_9f8e", "/#/revision/d_9f8e"),
    ("hoard://drucker/engagement/a%20b", "/#/encargos/a%20b"),
    ("hoard://drucker/item/i_1", "/#/item/i_1"),
    ("hoard://drucker/version/v_1", "/#/version/v_1"),
]
NOT_LINKED = ["hoard://drucker/unknown/i_1"]

RESOLVER = r'''
import json, sys
sys.path.insert(0, sys.argv[1])
from hoard_link.hub.open_uri import declared_patterns, resolve
data = json.loads(sys.stdin.read())
family = data["manifest"].get("x-family") or {}
patterns, errors = declared_patterns(family)
apps = [{"id": data["manifest"]["id"], "name": data["manifest"]["name"], "url": "http://app.test", "state": "running",
         "launchable": True, "family": family}]
print(json.dumps({"patterns": len(patterns), "errors": errors,
                  "results": [resolve(c[0], c[1], apps) for c in data["cases"]]}))
'''


def _manifest() -> dict:
    return json.loads((ROOT / "faustus-plugin.json").read_text(encoding="utf-8"))


def _hub_resolve(tmp_path: Path, cases: list) -> dict:
    python = next((HUB / rel for rel in (".venv/Scripts/python.exe", ".venv/bin/python", "venv/Scripts/python.exe",
                                         "venv/bin/python") if (HUB / rel).is_file()), None)
    if python is None or not (HUB / "hoard_link" / "hub" / "open_uri.py").is_file():
        pytest.skip("the Hub repository (with its venv) is not next to this one; set HOARD_HUB_DIR")
    script = tmp_path / "resolve_with_hub.py"
    script.write_text(RESOLVER, encoding="utf-8")
    out = subprocess.run([str(python), str(script), str(HUB)], input=json.dumps({"manifest": _manifest(), "cases": cases}),
                         capture_output=True, text=True, timeout=120, cwd=str(tmp_path))
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_open_patterns_are_valid_for_the_hub(tmp_path):
    declared = _manifest()["x-family"]["open"]
    assert len(declared) == len({uri.split("/")[3] for uri, _ in CASES})
    answer = _hub_resolve(tmp_path, [])
    assert answer["errors"] == [] and answer["patterns"] == len(declared)



def test_each_uri_opens_the_page_that_shows_it(tmp_path):
    answer = _hub_resolve(tmp_path, [[u, None] for u, _ in CASES] + [[u, None] for u in NOT_LINKED])
    results = answer["results"]
    for (uri, path), res in zip(CASES, results):
        assert res["ok"] and res["exact"], (uri, res)
        assert res["url"] == "http://app.test" + path, (uri, res["url"])
    for uri, res in zip(NOT_LINKED, results[len(CASES):]):
        assert res["exact"] is False and res["url"].rstrip("/") == "http://app.test", uri


def test_the_addresses_resolve_to_saved_records_and_fragments():
    with TestClient(app) as client:
        made = client.post("/api/engagements", json={"name": "Invented engagement"})
        assert made.status_code == 200, made.text
        eid = made.json()["id"]
        assert client.get(f"/api/engagements/{eid}").json()["id"] == eid
        added = client.post(f"/api/engagements/{eid}/deliverables", json={"name": "Invented report", "kind": "report"})
        assert added.status_code == 200, added.text
        did = next(d["id"] for d in client.get(f"/api/engagements/{eid}").json()["deliverables"])
        desk = client.get(f"/api/deliverables/{did}").json()
        # The deliverable page needs its engagement to fill the pickers: the desk names it.
        assert desk["id"] == did and desk["engagement_id"] == eid
        assert client.get("/api/deliverables/nope").status_code == 404
        assert client.get("/api/engagements/nope").status_code == 404

        item = client.post(f"/api/engagements/{eid}/items/scope", json={"title": "Synthetic scope"}).json()
        item_id = item["id"]
        version = client.post(f"/api/deliverables/{did}/versions", json={"file_ref": "https://example.test/output.pdf"}).json()
        vid = version["versions"][0]["id"]
        expected = {
            "engagement": (eid, "encargos", {"engagement_id": eid}),
            "deliverable": (did, "revision", {"engagement_id": eid, "deliverable_id": did}),
            "item": (item_id, "item", {"engagement_id": eid, "kind": "scope"}),
            "version": (vid, "version", {"engagement_id": eid, "deliverable_id": did, "n": 1}),
        }
        for kind, (object_id, page, location) in expected.items():
            response = client.get(f"/api/family/address/{kind}/{object_id}")
            assert response.status_code == 200
            assert response.json() == {"uri": f"hoard://drucker/{kind}/{object_id}", "path": f"/#/{page}/{object_id}", **location}
            assert client.get(f"/api/family/address/{kind}/missing").status_code == 404
        assert client.get(f"/api/family/address/comment/{vid}").status_code == 404
        client.delete(f"/api/engagements/{eid}")
        assert client.get(f"/api/family/address/item/{item_id}").status_code == 404
        assert client.get(f"/api/family/address/version/{vid}").status_code == 404
