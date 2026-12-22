"""SQLite storage in the data directory (``DRUCKER_DATA``, default ``<repo>/data``)."""
from __future__ import annotations

import json
import os
import sqlite3
import uuid
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from pathlib import Path

from . import texts

SCHEMA = """
CREATE TABLE IF NOT EXISTS engagements (
  id TEXT PRIMARY KEY, name TEXT NOT NULL, client_name TEXT NOT NULL DEFAULT '', client_ref TEXT,
  origin TEXT NOT NULL DEFAULT '', status TEXT NOT NULL DEFAULT 'lead', currency TEXT NOT NULL DEFAULT 'EUR',
  budget_min REAL, budget_max REAL, notes TEXT NOT NULL DEFAULT '', denylist TEXT,
  created TEXT NOT NULL, updated TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS items (
  id TEXT PRIMARY KEY, engagement_id TEXT NOT NULL REFERENCES engagements(id) ON DELETE CASCADE,
  kind TEXT NOT NULL, body TEXT NOT NULL, seq INTEGER NOT NULL, created TEXT NOT NULL, updated TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS items_by_eng ON items(engagement_id, kind, seq);
CREATE TABLE IF NOT EXISTS history (
  id INTEGER PRIMARY KEY AUTOINCREMENT, engagement_id TEXT NOT NULL, ts TEXT NOT NULL, action TEXT NOT NULL,
  entity TEXT NOT NULL, entity_id TEXT, summary TEXT NOT NULL, changes TEXT, msg TEXT);
CREATE INDEX IF NOT EXISTS history_by_eng ON history(engagement_id, id);
CREATE TABLE IF NOT EXISTS deliverables (
  id TEXT PRIMARY KEY, engagement_id TEXT NOT NULL REFERENCES engagements(id) ON DELETE CASCADE,
  name TEXT NOT NULL, kind TEXT NOT NULL DEFAULT '', to_deliver_version_id TEXT, created TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS deliverables_by_eng ON deliverables(engagement_id);
CREATE TABLE IF NOT EXISTS versions (
  id TEXT PRIMARY KEY, deliverable_id TEXT NOT NULL REFERENCES deliverables(id) ON DELETE CASCADE,
  n INTEGER NOT NULL, file_ref TEXT NOT NULL, sha256 TEXT, hash_source TEXT NOT NULL DEFAULT 'none',
  note TEXT NOT NULL DEFAULT '', created TEXT NOT NULL, UNIQUE(deliverable_id, n));
CREATE TABLE IF NOT EXISTS comments (
  id TEXT PRIMARY KEY, version_id TEXT NOT NULL REFERENCES versions(id) ON DELETE CASCADE,
  text TEXT NOT NULL, author TEXT NOT NULL DEFAULT '', anchor TEXT, status TEXT NOT NULL DEFAULT 'open',
  fixed_in_version_id TEXT, created TEXT NOT NULL, updated TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS comments_by_version ON comments(version_id);
CREATE TABLE IF NOT EXISTS decision_reviews (
  decision_id TEXT NOT NULL REFERENCES items(id) ON DELETE CASCADE,
  comment_id TEXT NOT NULL REFERENCES comments(id) ON DELETE CASCADE,
  PRIMARY KEY(decision_id, comment_id));
CREATE TABLE IF NOT EXISTS packages (
  id TEXT PRIMARY KEY, version_id TEXT NOT NULL, ready INTEGER NOT NULL, manifest TEXT NOT NULL,
  zip_path TEXT, created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS version_reviews (
  version_id TEXT PRIMARY KEY REFERENCES versions(id) ON DELETE CASCADE, outcome TEXT NOT NULL, checked TEXT NOT NULL,
  note TEXT NOT NULL DEFAULT '', reviewed TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS returns (version_id TEXT PRIMARY KEY REFERENCES versions(id) ON DELETE CASCADE, body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS bases (engagement_id TEXT PRIMARY KEY REFERENCES engagements(id) ON DELETE CASCADE, body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS deliveries (
  request_id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, response TEXT NOT NULL, created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS removed (id TEXT PRIMARY KEY, body TEXT NOT NULL);
"""


def data_dir() -> Path:
    root = Path(os.environ.get("DRUCKER_DATA") or Path(__file__).resolve().parents[1] / "data")
    root.mkdir(parents=True, exist_ok=True)
    return root


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def new_id() -> str:
    return uuid.uuid4().hex[:12]


_shared = ContextVar("drucker_shared_connection", default=None)
_prepared = {}                                               # path of a database -> its schema version once the tables are there


@contextmanager
def sandbox():
    """One transaction that every call to :func:`connect` joins; an exception undoes all of it."""
    with connect():
        pass                                                 # the tables are there before the transaction starts
    db = sqlite3.connect(data_dir() / "drucker.db", timeout=30, check_same_thread=False, isolation_level=None)
    db.row_factory = sqlite3.Row
    token = None
    try:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("BEGIN IMMEDIATE")
        token = _shared.set(db)
        yield db
        db.execute("COMMIT")
    except BaseException:
        if db.in_transaction:
            db.execute("ROLLBACK")
        raise
    finally:
        if token is not None:
            _shared.reset(token)
        db.close()


@contextmanager
def connect():
    if _shared.get() is not None:
        yield _shared.get()
        return
    db = sqlite3.connect(data_dir() / "drucker.db", timeout=30)
    db.row_factory = sqlite3.Row
    try:
        db.execute("PRAGMA foreign_keys=ON")
        _prepare(db)
        with db:
            yield db
    finally:
        db.close()


def _prepare(db):
    """Create what is missing. A database already seen with the same schema version is left alone: most calls only read."""
    path, version = str(data_dir() / "drucker.db"), db.execute("PRAGMA schema_version").fetchone()[0]
    if version and _prepared.get(path) == version:
        return
    db.executescript(SCHEMA)
    for alter in ("ALTER TABLE history ADD COLUMN msg TEXT",  # databases created before history messages were translatable
                  "ALTER TABLE engagements ADD COLUMN kind TEXT NOT NULL DEFAULT 'general'",  # ... and before the engagement type
                  "ALTER TABLE deliverables ADD COLUMN due TEXT", "ALTER TABLE deliverables ADD COLUMN criteria TEXT",
                  "ALTER TABLE deliverables ADD COLUMN hours REAL"):
        try:
            db.execute(alter)
        except sqlite3.OperationalError:
            pass
    _prepared[path] = db.execute("PRAGMA schema_version").fetchone()[0]


def dumps(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def loads(text, default=None):
    return json.loads(text) if text else default


def render_msg(key, params, lang=None):
    """A history message in the asked language; item kinds and comment statuses are translated too."""
    params = dict(params or {})
    if "kind" in params:
        params["kind"] = texts.tr("kind." + params["kind"], lang)
    if "status" in params:
        params["status"] = texts.tr("status." + params["status"], lang)
    return texts.tr(key, lang, **params)


def log(db, engagement_id, action, entity, entity_id, key, params=None, changes=None):
    """Write one history line. ``key`` + ``params`` are kept so the timeline can be shown in either language."""
    db.execute("INSERT INTO history(engagement_id,ts,action,entity,entity_id,summary,changes,msg) VALUES(?,?,?,?,?,?,?,?)",
               (engagement_id, now(), action, entity, entity_id, render_msg(key, params, "en"), dumps(changes) if changes else None,
                dumps({"key": key, "params": params or {}})))
