"""Transactional storage and ranked local search for engineering claims."""

import json
import re
import sqlite3
from contextlib import contextmanager

from .bundle import identifier, sha256, stable_hash, canonical_json

SCHEMA = """
CREATE TABLE IF NOT EXISTS wiki_run (
    run_id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, reviewer TEXT
);
CREATE TABLE IF NOT EXISTS wiki_source (
    revision TEXT PRIMARY KEY, logical_id TEXT NOT NULL, sha256 TEXT NOT NULL,
    metadata TEXT NOT NULL, original BLOB NOT NULL, UNIQUE(logical_id, sha256)
);
CREATE TABLE IF NOT EXISTS wiki_active (
    logical_id TEXT PRIMARY KEY, revision TEXT NOT NULL REFERENCES wiki_source(revision)
);
CREATE TABLE IF NOT EXISTS wiki_history (
    run_id TEXT NOT NULL REFERENCES wiki_run(run_id), logical_id TEXT NOT NULL,
    before_revision TEXT REFERENCES wiki_source(revision),
    revision TEXT NOT NULL REFERENCES wiki_source(revision), PRIMARY KEY(run_id, logical_id)
);
CREATE TABLE IF NOT EXISTS wiki_assertion (
    claim_id TEXT PRIMARY KEY, run_id TEXT NOT NULL REFERENCES wiki_run(run_id),
    topic TEXT NOT NULL, title TEXT NOT NULL, statement TEXT NOT NULL, record TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS wiki_assertion_topic ON wiki_assertion(topic);
CREATE TABLE IF NOT EXISTS wiki_support (
    claim_id TEXT NOT NULL REFERENCES wiki_assertion(claim_id),
    revision TEXT NOT NULL REFERENCES wiki_source(revision), PRIMARY KEY(claim_id, revision)
);
CREATE VIRTUAL TABLE IF NOT EXISTS wiki_fts USING fts5(
    claim_id UNINDEXED, title, text, topics, tokenize='unicode61 remove_diacritics 2'
);
"""

CURRENT = """
    NOT EXISTS (
        SELECT 1 FROM wiki_support s LEFT JOIN wiki_active a ON s.revision = a.revision
        WHERE s.claim_id = c.claim_id AND a.revision IS NULL
    )
"""
SELECT = f"""
SELECT c.*, r.reviewer, ({CURRENT}) AS active
FROM wiki_assertion c JOIN wiki_run r USING(run_id)
"""

WORD = re.compile(r"[\u3400-\u9fff]+|[^\W_\u3400-\u9fff]+", re.UNICODE)
HAN = re.compile(r"[\u3400-\u9fff]+")
STOP_WORDS = set("a an and are as at be by for from how in is it of on or that the this to was what which with".split())


@contextmanager
def open_wiki(path, *, readonly=False):
    if readonly:
        if not path.is_file():
            raise FileNotFoundError(f"Wiki database does not exist: {path}")
        db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True, timeout=15)
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(path, timeout=15)
    try:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        if not readonly:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(SCHEMA)
        yield db
    finally:
        db.close()


def search_tokens(text):
    for token in WORD.findall(text.casefold()):
        if token in STOP_WORDS:
            continue
        if HAN.fullmatch(token) and len(token) > 1:
            yield from (token[i:i + 2] for i in range(len(token) - 1))
        else:
            yield token


def activate(db, batch, source, expected, reviewer):
    meta = source.metadata
    logical_id, revision, digest = (meta[key] for key in ("logical_id", "revision", "sha256"))
    prior = db.execute(
        "SELECT s.revision, s.sha256 FROM wiki_active a JOIN wiki_source s USING(revision) WHERE a.logical_id=?",
        (logical_id,),
    ).fetchone()
    existing = db.execute("SELECT metadata FROM wiki_source WHERE revision=?", (revision,)).fetchone()
    snapshot = canonical_json(meta)
    if existing and existing["metadata"] != snapshot:
        raise ValueError(f"Inconsistent metadata for archived source {logical_id}")
    if prior and prior["revision"] == revision:
        if expected:
            raise ValueError(f"Source {logical_id} is already active")
        return
    if prior and expected != prior["sha256"]:
        raise ValueError(f"Source {logical_id} requires --supersedes {logical_id}={prior['sha256']}")
    if expected and not prior:
        raise ValueError(f"Source {logical_id} has no active edition to replace")
    if prior and not reviewer:
        published = db.execute("""
            SELECT 1 FROM wiki_support s JOIN wiki_assertion c USING(claim_id)
            JOIN wiki_run r USING(run_id) WHERE s.revision=? AND r.reviewer IS NOT NULL LIMIT 1
        """, (prior["revision"],)).fetchone()
        if published:
            raise ValueError(f"Unreviewed evidence cannot replace reviewed source {logical_id}")
    if not existing:
        db.execute("INSERT INTO wiki_source VALUES (?,?,?,?,?)",
                   (revision, logical_id, digest, snapshot, source.content))
    db.execute("INSERT OR REPLACE INTO wiki_active VALUES (?,?)", (logical_id, revision))
    db.execute("INSERT INTO wiki_history VALUES (?,?,?,?)",
               (batch, logical_id, prior["revision"] if prior else None, revision))


def import_bundle(db, batch, supersedes, reviewer=None):
    if set(supersedes) - batch.sources.keys():
        raise ValueError("Supersession must refer to a source in the bundle")
    fingerprint = stable_hash({
        "claims": batch.claims, "sources": {key: source.metadata for key, source in batch.sources.items()},
        "supersedes": supersedes, "reviewer": reviewer,
    })
    with db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT fingerprint FROM wiki_run WHERE run_id=?", (batch.run_id,)).fetchone()
        if row:
            if row["fingerprint"] != fingerprint:
                raise ValueError("This run ID already identifies a different import")
            return {"run": batch.run_id, "inserted": 0, "replay": True}
        db.execute("INSERT INTO wiki_run VALUES (?,?,?)", (batch.run_id, fingerprint, reviewer))
        for logical_id, source in batch.sources.items():
            activate(db, batch.run_id, source, supersedes.get(logical_id), reviewer)
        for claim in batch.claims:
            claim_id = stable_hash([batch.run_id, claim["id"]])
            statement = claim["statement"]
            if claim["measurement"]:
                statement += f" — {claim['measurement']}"
            db.execute("INSERT INTO wiki_assertion VALUES (?,?,?,?,?,?)",
                       (claim_id, batch.run_id, claim["topic"], claim["title"], statement, canonical_json(claim)))
            revisions = {item["source"]["revision"] for item in claim["evidence"]}
            db.executemany("INSERT INTO wiki_support VALUES (?,?)", ((claim_id, rev) for rev in revisions))
            companion = " ".join([claim["topic"], *claim["aliases"], *claim["conditions"]])
            db.execute("INSERT INTO wiki_fts VALUES (?,?,?,?)",
                       (claim_id, " ".join(search_tokens(claim["title"])),
                        " ".join(search_tokens(statement)), " ".join(search_tokens(companion))))
    return {"run": batch.run_id, "inserted": len(batch.claims), "replay": False}


def materialize(row):
    return {
        **json.loads(row["record"]), "id": row["claim_id"], "statement": row["statement"],
        "run": row["run_id"], "active": bool(row["active"]),
        "reviewer": row["reviewer"], "status": "reviewed" if row["reviewer"] else "candidate",
    }


def query(db, terms=None, *, topic=None, candidates=False, history=False, limit=None):
    if limit is not None and not 1 <= limit <= 1000:
        raise ValueError("Limit must be 1–1000")
    where = ["(r.reviewer IS NOT NULL OR :candidates)", f"(:history OR ({CURRENT}))"]
    args = {"candidates": candidates, "history": history}
    sql = SELECT
    rank = "c.topic, c.claim_id"
    if topic:
        where.append("c.topic=:topic")
        args["topic"] = identifier(topic)
    if terms is not None:
        tokens = list(dict.fromkeys(search_tokens(terms)))[:48]
        if not tokens:
            return
        sql += " JOIN wiki_fts f ON f.claim_id=c.claim_id"
        where.append("wiki_fts MATCH :terms")
        args["terms"] = " OR ".join(f'"{token}"' for token in tokens)
        rank = "bm25(wiki_fts, 0.0, 7.0, 4.0, 2.0), c.claim_id"
    sql += " WHERE " + " AND ".join(where) + " ORDER BY " + rank
    if limit is not None:
        sql += " LIMIT :limit"
        args["limit"] = limit
    for row in db.execute(sql, args):
        yield materialize(row)


def trace(db, claim_id):
    row = db.execute(SELECT + " WHERE c.claim_id=?", (claim_id,)).fetchone()
    if row is None:
        raise ValueError("Claim not found. Supply the full ID returned by query.")
    return materialize(row)


def original(db, revision, destination):
    row = db.execute("SELECT original,sha256,metadata FROM wiki_source WHERE revision=?", (revision,)).fetchone()
    if row is None:
        raise ValueError("Source revision not found")
    if sha256(row["original"]) != row["sha256"]:
        raise ValueError("Stored source digest mismatch")
    with destination.open("xb") as handle:
        handle.write(row["original"])
    return json.loads(row["metadata"])


def status(db):
    return {
        "runs": db.execute("SELECT count(*) FROM wiki_run").fetchone()[0],
        "claims": db.execute("SELECT count(*) FROM wiki_assertion").fetchone()[0],
        "candidate_claims": db.execute("""
            SELECT count(*) FROM wiki_assertion c JOIN wiki_run r USING(run_id) WHERE r.reviewer IS NULL
        """).fetchone()[0],
        "active_sources": [json.loads(row["metadata"]) for row in db.execute("""
            SELECT s.metadata FROM wiki_active a JOIN wiki_source s USING(revision) ORDER BY a.logical_id
        """)],
        "integrity": db.execute("PRAGMA integrity_check").fetchone()[0],
    }
