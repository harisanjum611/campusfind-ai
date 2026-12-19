-- CampusFind AI — SQLite schema
-- All timestamps are ISO-8601 UTC strings. Foreign keys are enforced via PRAGMA foreign_keys=ON.

PRAGMA foreign_keys = ON;

-- ---------------------------------------------------------------------------
-- Users (students + admins)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS users (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    full_name       TEXT    NOT NULL CHECK (length(full_name) BETWEEN 2 AND 100),
    email           TEXT    NOT NULL UNIQUE COLLATE NOCASE,
    student_id      TEXT    UNIQUE,
    password_hash   TEXT    NOT NULL,
    role            TEXT    NOT NULL DEFAULT 'student' CHECK (role IN ('student', 'admin')),
    department      TEXT,
    phone           TEXT,
    bio             TEXT    CHECK (bio IS NULL OR length(bio) <= 500),
    avatar_path     TEXT,
    total_points    INTEGER NOT NULL DEFAULT 0 CHECK (total_points >= 0),
    is_active       INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    created_at      TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    last_login_at   TEXT
);

-- ---------------------------------------------------------------------------
-- Campus locations (coordinates are configured by the admin — nullable until placed)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS locations (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT    NOT NULL UNIQUE COLLATE NOCASE CHECK (length(name) BETWEEN 2 AND 100),
    kind        TEXT    NOT NULL DEFAULT 'other'
                CHECK (kind IN ('academic','library','hostel','cafeteria','sports','admin','parking','outdoor','other')),
    latitude    REAL    CHECK (latitude IS NULL OR latitude BETWEEN -90 AND 90),
    longitude   REAL    CHECK (longitude IS NULL OR longitude BETWEEN -180 AND 180),
    description TEXT,
    is_active   INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    created_at  TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    CHECK ((latitude IS NULL) = (longitude IS NULL))
);

-- ---------------------------------------------------------------------------
-- Items: lost and found reports
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS items (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id            INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    type               TEXT    NOT NULL CHECK (type IN ('lost', 'found')),
    title              TEXT    NOT NULL CHECK (length(title) BETWEEN 3 AND 120),
    description        TEXT    NOT NULL CHECK (length(description) BETWEEN 10 AND 2000),
    category           TEXT    NOT NULL,
    color              TEXT,
    brand              TEXT,
    location_id        INTEGER REFERENCES locations(id) ON DELETE SET NULL,
    location_detail    TEXT,
    latitude           REAL    CHECK (latitude IS NULL OR latitude BETWEEN -90 AND 90),
    longitude          REAL    CHECK (longitude IS NULL OR longitude BETWEEN -180 AND 180),
    event_date         TEXT    NOT NULL,
    image_path         TEXT,
    private_details    TEXT,
    status             TEXT    NOT NULL DEFAULT 'open'
                       CHECK (status IN ('open', 'matched', 'claimed', 'returned', 'closed')),
    text_embedding     BLOB,
    image_embedding    BLOB,
    embedding_version  TEXT,
    created_at         TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    updated_at         TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    CHECK ((latitude IS NULL) = (longitude IS NULL))
);
CREATE INDEX IF NOT EXISTS idx_items_type_status ON items(type, status);
CREATE INDEX IF NOT EXISTS idx_items_category    ON items(category);
CREATE INDEX IF NOT EXISTS idx_items_location    ON items(location_id);
CREATE INDEX IF NOT EXISTS idx_items_user        ON items(user_id);

-- ---------------------------------------------------------------------------
-- AI matches between a lost item and a found item
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS matches (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    lost_item_id     INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
    found_item_id    INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
    text_score       REAL    NOT NULL CHECK (text_score BETWEEN 0 AND 1),
    image_score      REAL    CHECK (image_score IS NULL OR image_score BETWEEN 0 AND 1),
    category_score   REAL    CHECK (category_score IS NULL OR category_score BETWEEN 0 AND 1),
    location_score   REAL    CHECK (location_score IS NULL OR location_score BETWEEN 0 AND 1),
    overall_score    REAL    NOT NULL CHECK (overall_score BETWEEN 0 AND 1),
    raw_scores       TEXT,   -- JSON: uncalibrated cosine values (admin review)
    components_used  TEXT,   -- JSON: factors used + effective weights
    status           TEXT    NOT NULL DEFAULT 'suggested'
                     CHECK (status IN ('suggested', 'confirmed', 'dismissed')),
    reviewed_by      INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at       TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    updated_at       TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    UNIQUE (lost_item_id, found_item_id),
    CHECK (lost_item_id <> found_item_id)
);
CREATE INDEX IF NOT EXISTS idx_matches_lost  ON matches(lost_item_id);
CREATE INDEX IF NOT EXISTS idx_matches_found ON matches(found_item_id);

-- ---------------------------------------------------------------------------
-- Ownership claims (private verification answers — admin-only visibility)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS claims (
    id                      INTEGER PRIMARY KEY AUTOINCREMENT,
    found_item_id           INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
    claimant_id             INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    match_id                INTEGER REFERENCES matches(id) ON DELETE SET NULL,
    lost_item_id            INTEGER REFERENCES items(id) ON DELETE SET NULL,
    identifying_details     TEXT    NOT NULL CHECK (length(identifying_details) BETWEEN 10 AND 2000),
    unique_marks            TEXT,
    contents_description    TEXT,
    proof_note              TEXT,
    status                  TEXT    NOT NULL DEFAULT 'pending'
                            CHECK (status IN ('pending', 'approved', 'rejected', 'returned', 'cancelled')),
    admin_notes             TEXT,
    reviewed_by             INTEGER REFERENCES users(id) ON DELETE SET NULL,
    reviewed_at             TEXT,
    created_at              TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_claims_pending
    ON claims(found_item_id, claimant_id) WHERE status = 'pending';
CREATE INDEX IF NOT EXISTS idx_claims_status ON claims(status);

-- ---------------------------------------------------------------------------
-- In-app notifications
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS notifications (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    type        TEXT    NOT NULL
                CHECK (type IN ('match', 'claim_submitted', 'claim_approved', 'claim_rejected',
                                'item_returned', 'admin', 'reward', 'system')),
    title       TEXT    NOT NULL CHECK (length(title) BETWEEN 1 AND 150),
    message     TEXT    NOT NULL CHECK (length(message) BETWEEN 1 AND 1000),
    link        TEXT,
    is_read     INTEGER NOT NULL DEFAULT 0 CHECK (is_read IN (0, 1)),
    created_at  TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
CREATE INDEX IF NOT EXISTS idx_notifications_user ON notifications(user_id, is_read, created_at);

-- ---------------------------------------------------------------------------
-- Rewards ledger (append-only). dedupe_key prevents duplicate awards.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS rewards (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    points      INTEGER NOT NULL CHECK (points <> 0),
    reason      TEXT    NOT NULL
                CHECK (reason IN ('found_report', 'item_returned', 'helpful_contribution',
                                  'admin_adjustment', 'reversal')),
    item_id     INTEGER REFERENCES items(id) ON DELETE SET NULL,
    claim_id    INTEGER REFERENCES claims(id) ON DELETE SET NULL,
    awarded_by  INTEGER REFERENCES users(id) ON DELETE SET NULL,
    dedupe_key  TEXT    NOT NULL UNIQUE,
    note        TEXT,
    created_at  TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
CREATE INDEX IF NOT EXISTS idx_rewards_user ON rewards(user_id, created_at);

CREATE TABLE IF NOT EXISTS user_badges (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    badge_code  TEXT    NOT NULL,
    awarded_at  TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    UNIQUE (user_id, badge_code)
);

-- ---------------------------------------------------------------------------
-- AI Campus Assistant conversations
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS conversations (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title       TEXT    NOT NULL DEFAULT 'New conversation',
    created_at  TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
    updated_at  TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
CREATE INDEX IF NOT EXISTS idx_conversations_user ON conversations(user_id, updated_at);

CREATE TABLE IF NOT EXISTS conversation_messages (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id  INTEGER NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    role             TEXT    NOT NULL CHECK (role IN ('user', 'assistant')),
    content          TEXT    NOT NULL CHECK (length(content) BETWEEN 1 AND 4000),
    intent           TEXT,
    item_refs        TEXT,   -- JSON list of real item IDs cited in the reply
    created_at       TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
);
CREATE INDEX IF NOT EXISTS idx_messages_conv ON conversation_messages(conversation_id, id);

-- ---------------------------------------------------------------------------
-- Key/value application settings (campus map centre, zoom, etc.)
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS settings (
    key    TEXT PRIMARY KEY,
    value  TEXT NOT NULL
);
