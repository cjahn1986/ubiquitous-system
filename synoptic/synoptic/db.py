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

SCHEMA_VERSION = 5  # 1 = Phase 1; 2 = Phase 2 (questions); 3 = Phase 3 (bibliographic metadata);
#                     4 = Phase 4 (proposals from assisted extraction);
#                     5 = citation labels on pages (pages.label), for texts cited by section (B31, 424a24, 1.14)

ENTITY_TYPES = ("person", "place", "organization", "substance", "organism",
                "concept", "event", "work", "other")
CLAIM_KINDS = ("assertion", "interpretation", "hypothesis")
GRADES = ("A", "B", "C", "D", "E")
STATUSES = ("active", "superseded", "retracted")
STANCES = ("supports", "contradicts", "qualifies", "duplicates")
ROLES = ("subject", "object", "mentioned")
DOC_KINDS = ("pdf", "image", "text", "note")
PAGE_METHODS = ("text", "ocr", "none")
INCLUSION_STATUSES = ("included", "excluded")
PROPOSAL_STATUSES = ("pending", "accepted", "rejected", "withdrawn")
# CSL item types (https://docs.citationstyles.org/en/stable/specification.html#appendix-iii-types)
CSL_TYPES = ("article", "article-journal", "article-magazine", "article-newspaper", "bill", "book",
             "broadcast", "chapter", "dataset", "entry", "entry-dictionary", "entry-encyclopedia",
             "figure", "graphic", "interview", "legal_case", "legislation", "manuscript", "map",
             "motion_picture", "musical_score", "pamphlet", "paper-conference", "patent",
             "personal_communication", "post", "post-weblog", "report", "review", "review-book",
             "song", "speech", "thesis", "treaty", "webpage", "document")
# Phase 3: bibliographic columns added to `documents` (ALTER TABLE, so older databases gain them).
DOC_META_COLUMNS = ("doi", "pmid", "url", "container", "publisher", "volume", "issue", "page_range",
                    "csl_type", "citekey")

# Tables whose writes must come through the gateway.
PROTECTED = ("meta", "documents", "pages", "entities", "entity_aliases", "claims",
             "claim_entities", "claim_links", "audit_log",
             "questions", "question_aspects", "question_claims", "proposals")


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
    label          TEXT,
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

-- Phase 2: questions, aspects and the claims gathered under them.
CREATE TABLE IF NOT EXISTS questions (
    id           INTEGER PRIMARY KEY,
    title        TEXT NOT NULL CHECK (length(trim(title)) > 0),
    description  TEXT,
    search_terms TEXT,
    created_at   TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    created_by   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS question_aspects (
    id          INTEGER PRIMARY KEY,
    question_id INTEGER NOT NULL REFERENCES questions(id),
    label       TEXT NOT NULL CHECK (length(trim(label)) > 0),
    description TEXT,
    position    INTEGER NOT NULL DEFAULT 0
);
CREATE UNIQUE INDEX IF NOT EXISTS question_aspects_label ON question_aspects(question_id, label COLLATE NOCASE);

CREATE TABLE IF NOT EXISTS question_claims (
    question_id   INTEGER NOT NULL REFERENCES questions(id),
    claim_id      INTEGER NOT NULL REFERENCES claims(id),
    aspect_id     INTEGER REFERENCES question_aspects(id),
    note          TEXT,
    status        TEXT NOT NULL DEFAULT 'included' CHECK (status IN {_in(INCLUSION_STATUSES)}),
    status_reason TEXT,
    added_at      TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    added_by      TEXT NOT NULL,
    PRIMARY KEY (question_id, claim_id)
);
CREATE INDEX IF NOT EXISTS question_claims_claim ON question_claims(claim_id);

-- Phase 4: claims proposed by an extractor, pending until the owner accepts or rejects them.
CREATE TABLE IF NOT EXISTS proposals (
    id            INTEGER PRIMARY KEY,
    document_id   INTEGER NOT NULL REFERENCES documents(id),
    page_no       INTEGER NOT NULL,
    quote         TEXT NOT NULL,
    statement     TEXT NOT NULL CHECK (length(trim(statement)) > 0),
    kind          TEXT NOT NULL CHECK (kind IN {_in(CLAIM_KINDS)}),
    grade         TEXT NOT NULL CHECK (grade IN {_in(GRADES)}),
    entities      TEXT NOT NULL DEFAULT '[]',
    question_id   INTEGER REFERENCES questions(id),
    aspect        TEXT,
    rationale     TEXT,
    batch         TEXT,
    proposed_by   TEXT NOT NULL,
    proposed_at   TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ','now')),
    status        TEXT NOT NULL DEFAULT 'pending' CHECK (status IN {_in(PROPOSAL_STATUSES)}),
    decided_by    TEXT,
    decided_at    TEXT,
    decision_note TEXT,
    claim_id      INTEGER UNIQUE REFERENCES claims(id),
    FOREIGN KEY (document_id, page_no) REFERENCES pages(document_id, page_no)
);
CREATE INDEX IF NOT EXISTS proposals_status ON proposals(status, document_id, page_no);

CREATE TRIGGER IF NOT EXISTS proposals_immutable
BEFORE UPDATE OF document_id, page_no, quote, statement, kind, grade, entities, question_id, aspect,
                 rationale, batch, proposed_by, proposed_at ON proposals BEGIN
    SELECT RAISE(ABORT, 'proposals are immutable: accept with edits, or reject and propose again');
END;

CREATE TRIGGER IF NOT EXISTS proposals_decided_once
BEFORE UPDATE ON proposals WHEN old.status <> 'pending' BEGIN
    SELECT RAISE(ABORT, 'a decided proposal stays decided (accepted, rejected or withdrawn)');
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


def schema_version(conn: sqlite3.Connection) -> int:
    try:
        row = conn.execute("SELECT value FROM meta WHERE key = 'schema_version'").fetchone()
    except sqlite3.OperationalError:
        return 0
    return int(row[0]) if row else 0


def _apply_schema(conn: sqlite3.Connection) -> int:
    """Create anything missing (all statements are IF NOT EXISTS) and record the version.
    Returns the version the database was at before."""
    before = schema_version(conn)
    conn.executescript(SCHEMA + _guard_triggers())
    have = {r[1] for r in conn.execute("PRAGMA table_info(documents)")}
    for col in DOC_META_COLUMNS:
        if col not in have:
            conn.execute(f"ALTER TABLE documents ADD COLUMN {col} TEXT")
    if "label" not in {r[1] for r in conn.execute("PRAGMA table_info(pages)")}:
        conn.execute("ALTER TABLE pages ADD COLUMN label TEXT")   # v5: citation label (e.g. B31, 424a24)
    conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS documents_citekey ON documents(citekey) "
                 "WHERE citekey IS NOT NULL")
    conn.commit()
    with conn:
        conn.execute("INSERT OR IGNORE INTO meta(key, value) VALUES ('schema_version', ?)",
                     (str(SCHEMA_VERSION),))
        if before and before < SCHEMA_VERSION:
            conn.execute("UPDATE meta SET value = ? WHERE key = 'schema_version'", (str(SCHEMA_VERSION),))
            conn.execute("INSERT INTO audit_log(actor, action, target_table, payload) VALUES (?,?,?,?)",
                         ("synoptic", "schema.migrate", "meta",
                          f'{{"from": {before}, "to": {SCHEMA_VERSION}}}'))
    return before


def init_db(path: Path | str | None = None) -> Path:
    """Create the database (idempotent, migrates older versions) and the library folder."""
    path = Path(path) if path else db_path()
    conn = connect(path)
    try:
        conn.execute("PRAGMA journal_mode = WAL")
        _apply_schema(conn)
    finally:
        conn.close()
    (path.parent / "library").mkdir(parents=True, exist_ok=True)
    return path


def ensure_schema(path: Path | str | None = None) -> int | None:
    """Migrate an existing database to the current schema. Returns the old version if it
    migrated, else None."""
    path = Path(path) if path else db_path()
    if not path.exists():
        return None
    conn = connect(path)
    try:
        if schema_version(conn) >= SCHEMA_VERSION:
            return None
        return _apply_schema(conn)
    finally:
        conn.close()


def is_initialized(path: Path | str | None = None) -> bool:
    path = Path(path) if path else db_path()
    return path.exists()
