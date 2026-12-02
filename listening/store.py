import sqlite3
from contextlib import closing, contextmanager


_SCHEMA = '''
CREATE TABLE IF NOT EXISTS received (
    round_id TEXT NOT NULL, occurrence_id TEXT NOT NULL, start INTEGER NOT NULL,
    received_id INTEGER PRIMARY KEY, fragment TEXT NOT NULL,
    UNIQUE (round_id, occurrence_id), UNIQUE (round_id, start)
);
CREATE TABLE IF NOT EXISTS deliveries (
    round_id TEXT NOT NULL, delivery_id INTEGER NOT NULL, occurrence_id TEXT NOT NULL,
    claim_id TEXT NOT NULL, receipt TEXT NOT NULL,
    PRIMARY KEY (round_id, delivery_id), UNIQUE (round_id, occurrence_id), UNIQUE (round_id, claim_id),
    FOREIGN KEY (round_id, occurrence_id) REFERENCES received(round_id, occurrence_id)
);
CREATE TABLE IF NOT EXISTS books (
    book_id TEXT PRIMARY KEY, round_id TEXT NOT NULL UNIQUE, snapshot TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS close_attempts (
    round_id TEXT NOT NULL, close_id TEXT NOT NULL, result TEXT NOT NULL,
    PRIMARY KEY (round_id, close_id)
);
CREATE TABLE IF NOT EXISTS takeovers (
    round_id TEXT PRIMARY KEY, takeover_id TEXT NOT NULL,
    from_desk TEXT NOT NULL, to_desk TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('pending', 'completed')), result TEXT
);
'''


def open_listening_store(path):
    db = sqlite3.connect(path, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA foreign_keys = ON')
    return db


def initialize_listening_store(path):
    with closing(open_listening_store(path)) as db:
        version = db.execute('PRAGMA user_version').fetchone()[0]
        if version not in (0, 1):
            raise RuntimeError(f'unsupported listening database version {version}')
        db.executescript('BEGIN IMMEDIATE;\n' + _SCHEMA + '\nPRAGMA user_version = 1; COMMIT;')


@contextmanager
def listening_transaction(path, *, write=False):
    with closing(open_listening_store(path)) as db:
        db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
        with db:
            yield db
