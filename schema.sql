CREATE TABLE IF NOT EXISTS community_cases (
    id TEXT PRIMARY KEY,
    writer TEXT NOT NULL,
    body TEXT,
    published_at TEXT
);

CREATE INDEX IF NOT EXISTS community_cases_published_at
    ON community_cases (published_at DESC, id DESC)
    WHERE published_at IS NOT NULL;

CREATE TABLE IF NOT EXISTS crawl_runs (
    day TEXT PRIMARY KEY
);

CREATE TABLE IF NOT EXISTS github_drafts (
    id TEXT PRIMARY KEY,
    source_url TEXT NOT NULL UNIQUE,
    repo TEXT NOT NULL,
    day TEXT NOT NULL,
    state TEXT NOT NULL CHECK (state IN ('collecting', 'pending', 'failed', 'rejected', 'published')),
    evidence TEXT,
    draft TEXT,
    published_case TEXT,
    error TEXT,
    published_at TEXT
);

CREATE INDEX IF NOT EXISTS github_drafts_state ON github_drafts (state, day);

CREATE TABLE IF NOT EXISTS removed_cases (
    id TEXT PRIMARY KEY,
    removed_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
);
