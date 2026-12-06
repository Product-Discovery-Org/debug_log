CREATE TABLE IF NOT EXISTS community_cases (
    id TEXT PRIMARY KEY,
    writer TEXT NOT NULL,
    body TEXT,
    published_at TEXT
);

CREATE INDEX IF NOT EXISTS community_cases_published_at
    ON community_cases (published_at DESC, id DESC)
    WHERE published_at IS NOT NULL;
