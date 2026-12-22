"""A deliverable that is taken out and put back keeps its versions, its comments and what was said of them."""
import pytest

from drucker import db, engagement_proposals, engagements, tools

TABLES = ("deliverables", "versions", "comments", "version_reviews")


def rows():
    with db.connect() as conn:
        return {table: [dict(row) for row in conn.execute(f"SELECT * FROM {table} ORDER BY 1")] for table in TABLES}


@pytest.mark.parametrize("by_tool", [False, True])
def test_undoing_a_removal_brings_back_everything(by_tool):
    engagement = engagements.save({"name": "Informe", "client_name": "Faro"})["id"]
    tools.call("drucker_deliverable_save", {"engagement_id": engagement, "name": "Libro", "criteria": ["Con tildes"]})
    deliverable = rows()["deliverables"][0]["id"]
    tools.call("drucker_version_add", {"deliverable_id": deliverable, "file_ref": "hoard://atlas/file/1", "note": "Primera"})
    version = rows()["versions"][0]["id"]
    tools.call("drucker_comment_add", {"version_id": version, "text": "Falta la portada", "author": "Begoña"})
    tools.call("drucker_version_review", {"version_id": version, "outcome": "changes", "note": "La portada"})
    before, store, uri = rows(), engagement_proposals.create(tools.call), f"hoard://drucker/engagement/{engagement}"
    if by_tool:
        store.plan("drucker_deliverable_delete", {"deliverable_id": deliverable}, write=True, agent="x", mode="propose")()
        assert rows() == before
        pid = store.list(uri=uri)["proposals"][0]["id"]
    else:
        pid = store.open(uri, "Quitar", changes=[{"path": f"deliverables/{deliverable}", "op": "delete"}])["id"]
    store.decide(pid, keep="all")
    assert not any(rows().values())
    assert store.undo(pid)["conflicts"] == [] and rows() == before
