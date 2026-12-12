CREATE TABLE IF NOT EXISTS episodes (
    seq INTEGER PRIMARY KEY,
    episode_id TEXT NOT NULL UNIQUE,
    session_id TEXT NOT NULL,
    speaker TEXT NOT NULL,
    timestamp TEXT NOT NULL,
    text TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS immutable_episode_update BEFORE UPDATE ON episodes
BEGIN SELECT RAISE(ABORT, 'Episodes are immutable'); END;
CREATE TRIGGER IF NOT EXISTS immutable_episode_delete BEFORE DELETE ON episodes
BEGIN SELECT RAISE(ABORT, 'Episodes are immutable'); END;

CREATE TABLE IF NOT EXISTS memories (
    memory_id INTEGER PRIMARY KEY,
    memory_type TEXT NOT NULL CHECK (memory_type IN
        ('fact', 'preference', 'event', 'decision', 'hypothetical')),
    status TEXT NOT NULL CHECK (status IN ('pending','confirmed','rejected','forgotten')),
    pinned INTEGER NOT NULL DEFAULT 0 CHECK (pinned IN (0,1) AND (pinned=0 OR status='confirmed')),
    recall_enabled INTEGER NOT NULL DEFAULT 1
        CHECK (recall_enabled IN (0,1) AND (pinned=0 OR recall_enabled=1))
);
CREATE TABLE IF NOT EXISTS memory_revisions (
    revision_id INTEGER PRIMARY KEY,
    memory_id INTEGER NOT NULL REFERENCES memories,
    memory_type TEXT NOT NULL CHECK (memory_type IN
        ('fact', 'preference', 'event', 'decision', 'hypothetical')),
    content TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('confirmed','superseded','forgotten')),
    valid_from TEXT NOT NULL,
    valid_to TEXT CHECK (valid_to >= valid_from),
    CHECK ((status='confirmed') = (valid_to IS NULL))
);
CREATE UNIQUE INDEX IF NOT EXISTS one_current_revision
    ON memory_revisions(memory_id) WHERE valid_to IS NULL;

-- Evidence becomes visible through approved_revision_id only on approval.
CREATE TABLE IF NOT EXISTS proposals (
    proposal_id INTEGER PRIMARY KEY,
    action TEXT NOT NULL CHECK (action IN ('new','reinforce','change')),
    memory_id INTEGER NOT NULL REFERENCES memories,
    base_revision_id INTEGER REFERENCES memory_revisions,
    content TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','confirmed','rejected')),
    created_at TEXT NOT NULL,
    approved_revision_id INTEGER REFERENCES memory_revisions,
    CHECK ((action='new') = (base_revision_id IS NULL)),
    CHECK ((status='confirmed') = (approved_revision_id IS NOT NULL))
);
CREATE INDEX IF NOT EXISTS proposal_queue ON proposals(status, memory_id);
CREATE INDEX IF NOT EXISTS evidence_parent ON proposals(approved_revision_id);
CREATE TABLE IF NOT EXISTS sources (
    proposal_id INTEGER NOT NULL REFERENCES proposals,
    episode_id TEXT NOT NULL REFERENCES episodes(episode_id),
    quote TEXT NOT NULL CHECK (length(CAST(quote AS BLOB)) > 0),
    PRIMARY KEY(proposal_id, episode_id, quote)
);
CREATE TRIGGER IF NOT EXISTS verify_quote BEFORE INSERT ON sources
WHEN NOT EXISTS (
    SELECT 1 FROM episodes WHERE episode_id=NEW.episode_id
    AND instr(CAST(text AS BLOB), CAST(NEW.quote AS BLOB)) > 0
)
BEGIN SELECT RAISE(ABORT, 'Expected an exact episode quote'); END;

CREATE TABLE IF NOT EXISTS audit_log (
    entry_id INTEGER PRIMARY KEY,
    timestamp TEXT NOT NULL,
    action TEXT NOT NULL,
    details TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS digest_cursor (
    id INTEGER PRIMARY KEY CHECK (id=1),
    consumed INTEGER NOT NULL DEFAULT 0,
    offered INTEGER REFERENCES episodes(seq)
);
INSERT OR IGNORE INTO digest_cursor(id) VALUES (1);

CREATE VIRTUAL TABLE IF NOT EXISTS episode_fts USING fts5(
    text, content='episodes', content_rowid='seq'
);
CREATE VIRTUAL TABLE IF NOT EXISTS memory_fts USING fts5(
    content, content='memory_revisions', content_rowid='revision_id'
);
CREATE TRIGGER IF NOT EXISTS index_episode AFTER INSERT ON episodes
BEGIN INSERT INTO episode_fts(rowid,text) VALUES (NEW.seq,NEW.text); END;
CREATE TRIGGER IF NOT EXISTS index_revision AFTER INSERT ON memory_revisions
BEGIN INSERT INTO memory_fts(rowid,content) VALUES (NEW.revision_id,NEW.content); END;

CREATE TRIGGER IF NOT EXISTS reindex_correction AFTER UPDATE OF content ON memory_revisions
WHEN OLD.content <> NEW.content
BEGIN
    INSERT INTO memory_fts(memory_fts,rowid,content) VALUES ('delete',OLD.revision_id,OLD.content);
    INSERT INTO memory_fts(rowid,content) VALUES (NEW.revision_id,NEW.content);
END;

CREATE TABLE IF NOT EXISTS sentinel_config (
    id INTEGER PRIMARY KEY CHECK(id=1),
    settings TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS passive_recall_log (
    entry_id INTEGER PRIMARY KEY,
    timestamp TEXT NOT NULL,
    mode TEXT NOT NULL CHECK(mode IN ('live','shadow')),
    query_text TEXT NOT NULL,
    listen_output TEXT NOT NULL,
    candidates_json TEXT NOT NULL,
    decision TEXT NOT NULL CHECK(decision IN
        ('injected','shadow_match','withheld','cooldown_blocked','skipped')),
    selected_memory_id INTEGER REFERENCES memories,
    score REAL CHECK(score BETWEEN 0 AND 1),
    reason TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS live_injections ON passive_recall_log(selected_memory_id, timestamp)
    WHERE decision='injected' AND mode='live';
-- Reinforcements and quick corrections refresh recency without replacing the revision.
CREATE TABLE IF NOT EXISTS evidence_activity (
    revision_id INTEGER PRIMARY KEY REFERENCES memory_revisions,
    updated_at TEXT NOT NULL
);
