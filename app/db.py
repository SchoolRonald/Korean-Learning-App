import os
import sqlite3
from pathlib import Path

DB_PATH = os.environ.get("GONGBU_DB", "gongbu.db")

# lesson is the course lesson, or NULL for a word that is only on the common list.
WORDS_TABLE = """CREATE TABLE IF NOT EXISTS {name} (
    id INTEGER PRIMARY KEY,
    hangul TEXT NOT NULL,
    english TEXT NOT NULL,
    lesson INTEGER,
    common_rank INTEGER,
    UNIQUE (hangul, english)
)"""

SCHEMA = WORDS_TABLE.format(name="words") + """;
CREATE TABLE IF NOT EXISTS stats (
    word_id INTEGER PRIMARY KEY REFERENCES words(id),
    attempts INTEGER NOT NULL DEFAULT 0,
    fails INTEGER NOT NULL DEFAULT 0,
    last_seen TEXT
);
CREATE TABLE IF NOT EXISTS sentences (
    id INTEGER PRIMARY KEY,
    english TEXT NOT NULL,
    korean_ref TEXT NOT NULL,
    word_ids TEXT NOT NULL,
    tokens TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS learned (
    word_id INTEGER PRIMARY KEY REFERENCES words(id),
    learned_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS topics (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS topic_scores (
    topic_id INTEGER NOT NULL REFERENCES topics(id),
    word_id INTEGER NOT NULL REFERENCES words(id),
    score REAL NOT NULL,
    PRIMARY KEY (topic_id, word_id)
);
CREATE TABLE IF NOT EXISTS attempts (
    id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL CHECK (kind IN ('word', 'sentence')),
    ref_id INTEGER NOT NULL,
    answer TEXT NOT NULL,
    correct INTEGER NOT NULL,
    ts TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sentence_word_verdicts (
    id INTEGER PRIMARY KEY,
    attempt_id INTEGER NOT NULL REFERENCES attempts(id),
    word_id INTEGER NOT NULL REFERENCES words(id),
    correct INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS grammar_learned (
    point_id TEXT PRIMARY KEY,
    learned_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS grammar_explanations (
    id INTEGER PRIMARY KEY,
    point_id TEXT NOT NULL,
    style TEXT NOT NULL,
    request TEXT,
    content TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS grammar_explanations_point ON grammar_explanations (point_id, style);
CREATE TABLE IF NOT EXISTS grammar_items (
    id INTEGER PRIMARY KEY,
    point_id TEXT NOT NULL,
    type TEXT NOT NULL,
    prompt TEXT NOT NULL,
    answers TEXT NOT NULL,
    reason TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS grammar_items_point ON grammar_items (point_id, type);
CREATE TABLE IF NOT EXISTS grammar_attempts (
    id INTEGER PRIMARY KEY,
    point_id TEXT NOT NULL,
    item_id INTEGER REFERENCES grammar_items(id),
    source TEXT NOT NULL,
    answer TEXT NOT NULL,
    verdict TEXT NOT NULL,
    correct INTEGER NOT NULL,
    ts TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS grammar_attempts_item ON grammar_attempts (item_id);
CREATE TABLE IF NOT EXISTS verb_classes (
    hangul TEXT NOT NULL,
    english TEXT NOT NULL,
    adjective INTEGER,
    class TEXT,
    source TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (hangul, english)
);
CREATE TABLE IF NOT EXISTS learner_records (
    id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL,
    point_id TEXT NOT NULL,
    detail TEXT NOT NULL,
    correct INTEGER,
    used INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS learner_notes (
    id INTEGER PRIMARY KEY,
    text TEXT NOT NULL,
    source TEXT NOT NULL,
    removed INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS grammar_questions (
    id INTEGER PRIMARY KEY,
    point_id TEXT NOT NULL,
    question TEXT NOT NULL,
    answer TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS ask_messages (
    id INTEGER PRIMARY KEY,
    chat_id INTEGER NOT NULL,
    question TEXT NOT NULL,
    answer TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ask_messages_chat ON ask_messages (chat_id);
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


def connect(path=None):
    conn = sqlite3.connect(path or DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def backup(conn):
    """A copy of a database file beside it, made once before a change that rewrites a table."""
    path = conn.execute("PRAGMA database_list").fetchone()[2]
    if not path:
        return
    target = Path(path).with_suffix(".backup.db")
    if not target.exists():
        copy = sqlite3.connect(target)
        conn.backup(copy)
        copy.close()


def make_lesson_optional(conn):
    """SQLite cannot drop NOT NULL from a column, so the words table is rebuilt. Ids stay the same."""
    columns = {r[1] for r in conn.execute("PRAGMA table_info(words)")}
    if not columns or "common_rank" in columns:
        return
    backup(conn)
    conn.commit()
    # Off while the table other tables point to is replaced. It cannot change inside a transaction.
    conn.execute("PRAGMA foreign_keys = OFF")
    try:
        conn.execute("BEGIN")
        conn.execute(WORDS_TABLE.format(name="words_new"))
        conn.execute("INSERT INTO words_new (id, hangul, english, lesson) SELECT id, hangul, english, lesson FROM words")
        conn.execute("DROP TABLE words")
        conn.execute("ALTER TABLE words_new RENAME TO words")
        conn.commit()
    except sqlite3.Error:
        conn.rollback()
        raise
    finally:
        conn.execute("PRAGMA foreign_keys = ON")


def init_db(conn):
    # Topics used to be saved per lesson as one word list. They are cheap to make again.
    if any(r[1] == "max_lesson" for r in conn.execute("PRAGMA table_info(topics)")):
        conn.execute("DROP TABLE topics")
    make_lesson_optional(conn)
    conn.executescript(SCHEMA)
    # Columns added after the first version; CREATE TABLE IF NOT EXISTS skips existing tables.
    columns = {r[1] for r in conn.execute("PRAGMA table_info(sentences)")}
    if "tokens" not in columns:
        conn.execute("ALTER TABLE sentences ADD COLUMN tokens TEXT")
    if "grammar" not in columns:
        conn.execute("ALTER TABLE sentences ADD COLUMN grammar TEXT")
    item_columns = {r[1] for r in conn.execute("PRAGMA table_info(grammar_items)")}
    if "checked" not in item_columns:
        conn.execute("ALTER TABLE grammar_items ADD COLUMN checked TEXT")
    conn.commit()
