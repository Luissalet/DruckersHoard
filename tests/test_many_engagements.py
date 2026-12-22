"""An office with years of engagements opens its page as fast as a new one."""
import sqlite3

from drucker import attention, db, engagements


def test_the_attention_list_does_not_open_the_database_once_per_engagement(monkeypatch):
    for n in range(25):
        engagements.save({"name": f"Engagement {n}"})
    opened, connect = [], sqlite3.connect
    monkeypatch.setattr(db.sqlite3, "connect", lambda *a, **k: opened.append(1) or connect(*a, **k))
    attention.attention()
    assert len(opened) <= 3


def test_the_tables_come_back_when_the_database_is_replaced():
    engagements.save({"name": "Before"})
    for name in ("drucker.db", "drucker.db-wal", "drucker.db-shm"):
        (db.data_dir() / name).unlink(missing_ok=True)
    assert engagements.list_engagements() == []
    assert engagements.save({"name": "After"})["name"] == "After"
