import sqlite3
from contextlib import closing, contextmanager


_SCHEMA = '''
CREATE TABLE IF NOT EXISTS sheets (
    sheet_id TEXT PRIMARY KEY, cues TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS rounds (
    round_id TEXT PRIMARY KEY, sheet_id TEXT NOT NULL REFERENCES sheets(sheet_id),
    open_position INTEGER NOT NULL DEFAULT 0, revision INTEGER NOT NULL DEFAULT 0,
    sealed_by TEXT
);
CREATE TABLE IF NOT EXISTS cue_claims (
    round_id TEXT NOT NULL REFERENCES rounds(round_id), position INTEGER NOT NULL,
    PRIMARY KEY (round_id, position)
);
CREATE TABLE IF NOT EXISTS takes (
    take_id INTEGER PRIMARY KEY, round_id TEXT NOT NULL REFERENCES rounds(round_id),
    cue_id TEXT NOT NULL, position INTEGER NOT NULL, start INTEGER NOT NULL,
    stop INTEGER NOT NULL CHECK (stop >= start),
    complete INTEGER NOT NULL DEFAULT 0 CHECK (complete IN (0, 1)),
    UNIQUE (round_id, take_id)
);
CREATE UNIQUE INDEX IF NOT EXISTS one_active_take ON takes(round_id) WHERE complete = 0;
CREATE INDEX IF NOT EXISTS take_order ON takes(round_id, start, take_id);
CREATE TABLE IF NOT EXISTS samples (
    round_id TEXT NOT NULL, offset INTEGER NOT NULL, take_id INTEGER NOT NULL, data BLOB NOT NULL,
    PRIMARY KEY (round_id, offset),
    FOREIGN KEY (round_id, take_id) REFERENCES takes(round_id, take_id)
);
CREATE TABLE IF NOT EXISTS cuts (
    round_id TEXT NOT NULL REFERENCES rounds(round_id), sequence INTEGER NOT NULL,
    control_id TEXT NOT NULL, action TEXT NOT NULL CHECK (action IN ('stop', 'resume')),
    offset INTEGER NOT NULL, PRIMARY KEY (round_id, sequence), UNIQUE (round_id, control_id)
);
CREATE TABLE IF NOT EXISTS fragments (
    round_id TEXT NOT NULL, occurrence_id TEXT NOT NULL, take_id INTEGER NOT NULL,
    cue_id TEXT NOT NULL, position INTEGER NOT NULL, start INTEGER NOT NULL,
    stop INTEGER NOT NULL CHECK (stop > start), frames TEXT NOT NULL,
    PRIMARY KEY (round_id, occurrence_id), UNIQUE (round_id, start),
    FOREIGN KEY (round_id, take_id) REFERENCES takes(round_id, take_id)
);
CREATE TABLE IF NOT EXISTS desk_rounds (
    round_id TEXT PRIMARY KEY REFERENCES rounds(round_id),
    initial_desk TEXT NOT NULL, active_desk TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS desk_deliveries (
    round_id TEXT NOT NULL, delivery_id INTEGER NOT NULL, claim_id TEXT NOT NULL,
    occurrence_id TEXT NOT NULL, receipt TEXT NOT NULL, desk_id TEXT NOT NULL,
    PRIMARY KEY (round_id, delivery_id), UNIQUE (round_id, claim_id)
);
CREATE TABLE IF NOT EXISTS desk_takeovers (
    round_id TEXT PRIMARY KEY, takeover_id TEXT NOT NULL,
    from_desk TEXT NOT NULL, to_desk TEXT NOT NULL
);
'''


def open_booth_store(path):
    db = sqlite3.connect(path, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA foreign_keys = ON')
    return db


def initialize_booth_store(path):
    with closing(open_booth_store(path)) as db:
        version = db.execute('PRAGMA user_version').fetchone()[0]
        if version not in (0, 1):
            raise RuntimeError(f'unsupported booth database version {version}')
        db.executescript('BEGIN IMMEDIATE;\n' + _SCHEMA + '\nPRAGMA user_version = 1; COMMIT;')


@contextmanager
def booth_transaction(path, *, write=False):
    with closing(open_booth_store(path)) as db:
        db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
        with db:
            yield db
