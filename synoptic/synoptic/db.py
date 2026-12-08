"""Database schema, locations and connections for Synoptic.

Two layers keep the database honest (see BRIEF.md, sections 5 and 7):

* Every INSERT/UPDATE on a Synoptic table calls the SQL function ``syn_gateway()``.
  Only connections opened by this package register that function, so a raw
  ``sqlite3 synoptic.db "INSERT ..."`` fails with "no such function: syn_gateway".
* DELETE is refused outright on every protected table, and the audit log refuses
  UPDATE too. Claims may only change their lifecycle columns (status,
  superseded_by, status_reason); their content is immutable.
"""
from __future__ import annotations

import os
import sqlite3
from pathlib import Path

SCHEMA_VERSION = 1

ENTITY_TYPES = ("person", "place", "organization", "substance", "organism",
                "concept", "event", "work", "other")
CLAIM_KINDS = ("assertion", "interpretation", "hypothesis")
GRADES = ("A", "B", "C", "D", "E")
STATUSES = ("active", "superseded", "retracted")
STANCES = ("supports", "contradicts", "qualifies", "duplicates")
ROLES = ("subject", "object", "mentioned")
DOC_KINDS = ("pdf", "image", "text", "note")
PAGE_METHODS = ("text", "ocr", "none")

# Tables whose writes must come through the gateway.
PROTECTED = ("meta", "documents", "pages", "entities", "entity_aliases", "claims",
             "claim_entities", "claim_links", "audit_log")


def _in(values: tuple[str, ...]) -> str:
    return "(" + ", ".join(f"'{v}'" for v in values) + ")"


SCHEMA = f"""
CREATE TABLE IF NOT EXISTS meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS documents (
    id            INTEGER PRIMARY KEY,
    sha256        TEXT NOT NULL UNIQUE,
    title         TEXT NOT NULL,
    authors       TEXT,
    year          INTEGER,
    kind          TEXT NOT NULL CHECK (kind IN {_in(DOC_KINDS)}),
    original_name TEXT,
    stored_path   TEXT,
    pages         INTEGER NOT NULL DEFAULT 0,
    added_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    notes         TEXT
);

CREATE TABLE IF NOT EXISTS pages (
    document_id    INTEGER NOT NULL REFERENCES documents(id),
    page_no        INTEGER NOT NULL CHECK (page_no >= 1),
    text           TEXT NOT NULL DEFAULT '',
    method         TEXT NOT NULL CHECK (method IN {_in(PAGE_METHODS)}),
    ocr_confidence REAL,
    PRIMARY KEY (document_id, page_no)
);

CREATE VIRTUAL TABLE IF NOT EXISTS pages_fts USING fts5(
    text, content='pages', content_rowid='rowid', tokenize='unicode61 remove_diacritics 2'
);

CREATE TRIGGER IF NOT EXISTS pages_fts_ai AFTER INSERT ON pages BEGIN
    INSERT INTO pages_fts(rowid, text) VALUES (new.rowid, new.text);
END;

CREATE TABLE IF NOT EXISTS entities (
    id          INTEGER PRIMARY KEY,
    name        TEXT NOT NULL,
    type        TEXT NOT NULL CHECK (type IN {_in(ENTITY_TYPES)}),
    description TEXT,
    created_at  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now'))
);
CREATE UNIQUE INDEX IF NOT EXISTS entities_name_type ON entities(name COLLATE NOCASE, type);

CREATE TABLE IF NOT EXISTS entity_aliases (
    entity_id INTEGER NOT NULL REFERENCES entities(id),
    alias     TEXT NOT NULL,
    PRIMARY KEY (entity_id, alias)
);

CREATE TABLE IF NOT EXISTS claims (
    id            INTEGER PRIMARY KEY,
    statement     TEXT NOT NULL CHECK (length(trim(statement)) > 0),
    kind          TEXT NOT NULL CHECK (kind IN {_in(CLAIM_KINDS)}),
    grade         TEXT NOT NULL CHECK (grade IN {_in(GRADES)}),
    document_id   INTEGER NOT NULL,
    page_no       INTEGER NOT NULL,
    quote         TEXT NOT NULL,
    status        TEXT NOT NULL DEFAULT 'active' CHECK (status IN {_in(STATUSES)}),
    superseded_by INTEGER REFERENCES claims(id),
    status_reason TEXT,
    created_at    TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    created_by    TEXT NOT NULL,
    FOREIGN KEY (document_id, page_no) REFERENCES pages(document_id, page_no)
);
CREATE INDEX IF NOT EXISTS claims_doc ON claims(document_id, page_no);

CREATE TABLE IF NOT EXISTS claim_entities (
    claim_id  INTEGER NOT NULL REFERENCES claims(id),
    entity_id INTEGER NOT NULL REFERENCES entities(id),
    role      TEXT NOT NULL DEFAULT 'mentioned' CHECK (role IN {_in(ROLES)}),
    PRIMARY KEY (claim_id, entity_id, role)
);
CREATE INDEX IF NOT EXISTS claim_entities_entity ON claim_entities(entity_id);

CREATE TABLE IF NOT EXISTS claim_links (
    id         INTEGER PRIMARY KEY,
    from_claim INTEGER NOT NULL REFERENCES claims(id),
    to_claim   INTEGER NOT NULL REFERENCES claims(id),
    stance     TEXT NOT NULL CHECK (stance IN {_in(STANCES)}),
    note       TEXT,
    created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    CHECK (from_claim <> to_claim),
    UNIQUE (from_claim, to_claim, stance)
);

CREATE TABLE IF NOT EXISTS audit_log (
    id           INTEGER PRIMARY KEY,
    ts           TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
    actor        TEXT NOT NULL,
    action       TEXT NOT NULL,
    target_table TEXT,
    target_id    INTEGER,
    payload      TEXT
);

-- Claims: content is immutable; only the lifecycle columns may change.
CREATE TRIGGER IF NOT EXISTS claims_immutable
BEFORE UPDATE OF statement, kind, grade, document_id, page_no, quote, created_at, created_by
ON claims BEGIN
    SELECT RAISE(ABORT, 'claims are immutable: supersede or retract instead (syn claim supersede / retract)');
END;

CREATE TRIGGER IF NOT EXISTS audit_log_no_update BEFORE UPDATE ON audit_log BEGIN
    SELECT RAISE(ABORT, 'audit_log is append-only');
END;
"""


def _guard_triggers() -> str:
    parts = []
    for t in PROTECTED:
        parts.append(f"""
CREATE TRIGGER IF NOT EXISTS {t}_gate_insert BEFORE INSERT ON {t} BEGIN
    SELECT syn_gateway();
END;
CREATE TRIGGER IF NOT EXISTS {t}_gate_update BEFORE UPDATE ON {t} BEGIN
    SELECT syn_gateway();
END;
CREATE TRIGGER IF NOT EXISTS {t}_no_delete BEFORE DELETE ON {t} BEGIN
    SELECT RAISE(ABORT, '{t}: Synoptic never erases (BRIEF.md ground rule 6); use syn to supersede or retract');
END;""")
    return "\n".join(parts)


# ---------------------------------------------------------------- locations

def home() -> Path:
    """The data folder: $SYNOPTIC_HOME, else <synoptic project>/data."""
    env = os.environ.get("SYNOPTIC_HOME")
    if env:
        return Path(env).expanduser().resolve()
    return Path(__file__).resolve().parents[1] / "data"


def db_path() -> Path:
    return home() / "synoptic.db"


def library_dir() -> Path:
    return home() / "library"


# -------------------------------------------------------------- connections

def _gateway_marker() -> int:
    return 1


def connect(path: Path | str | None = None, *, readonly: bool = False) -> sqlite3.Connection:
    """Open the database. Writes are only possible through connections made here."""
    path = Path(path) if path else db_path()
    if readonly:
        if not path.exists():
            raise FileNotFoundError(f"no Synoptic database at {path}; run `syn init`")
        conn = sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True, check_same_thread=False)
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.create_function("syn_gateway", 0, _gateway_marker, deterministic=True)
    return conn


def init_db(path: Path | str | None = None) -> Path:
    """Create the database (idempotent) and the library folder."""
    path = Path(path) if path else db_path()
    conn = connect(path)
    try:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.executescript(SCHEMA + _guard_triggers())
        with conn:
            conn.execute("INSERT OR IGNORE INTO meta(key, value) VALUES ('schema_version', ?)",
                         (str(SCHEMA_VERSION),))
    finally:
        conn.close()
    (path.parent / "library").mkdir(parents=True, exist_ok=True)
    return path


def is_initialized(path: Path | str | None = None) -> bool:
    path = Path(path) if path else db_path()
    return path.exists()
