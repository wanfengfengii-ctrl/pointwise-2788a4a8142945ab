from dataclasses import asdict, dataclass

from programme.positions import Problem, require_id, require_integer
from programme.sheets import read_sheet


@dataclass(frozen=True)
class RoundState:
    round_id: str
    sheet_id: str
    open_position: int
    revision: int
    sealed_by: str | None


def read_round(db, round_id):
    require_id(round_id, 'round_id')
    row = db.execute('SELECT * FROM rounds WHERE round_id = ?', (round_id,)).fetchone()
    if row is None:
        raise Problem(404, 'unknown_round', f'round {round_id} is not open')
    return RoundState(**dict(row))


def open_round(db, round_id, sheet_id, initial_desk=None):
    require_id(round_id, 'round_id')
    if initial_desk is not None:
        require_id(initial_desk, 'initial_desk')
    sheet = read_sheet(db, sheet_id)
    row = db.execute('SELECT sheet_id FROM rounds WHERE round_id = ?', (round_id,)).fetchone()
    if row is None:
        db.execute('INSERT INTO rounds (round_id, sheet_id) VALUES (?, ?)', (round_id, sheet.sheet_id))
        if initial_desk is not None:
            db.execute(
                'INSERT INTO desk_rounds (round_id, initial_desk, active_desk) VALUES (?, ?, ?)',
                (round_id, initial_desk, initial_desk),
            )
    else:
        if row['sheet_id'] != sheet.sheet_id:
            raise Problem(409, 'round_conflict', 'round id already names a round on another sheet')
        registered = read_desk_state(db, round_id)
        current = registered['initial_desk'] if registered is not None else None
        if current != initial_desk:
            raise Problem(409, 'round_conflict', 'round id already names a round with another desk setting')
    return read_round(db, round_id)


def read_desk_state(db, round_id):
    row = db.execute(
        'SELECT initial_desk, active_desk FROM desk_rounds WHERE round_id = ?', (round_id,)
    ).fetchone()
    if row is None:
        return None
    return {'initial_desk': row['initial_desk'], 'active_desk': row['active_desk']}


def require_active(state):
    if state.sealed_by is not None:
        raise Problem(409, 'round_sealed', 'this round is sealed')


def advance_round_revision(db, round_id):
    db.execute('UPDATE rounds SET revision = revision + 1 WHERE round_id = ?', (round_id,))


def seal_round(db, round_id, revision, close_id):
    require_integer(revision, 'revision')
    require_id(close_id, 'close_id')
    state = read_round(db, round_id)
    if state.revision != revision:
        return {'status': 'stale', 'revision': state.revision}
    if state.sealed_by is not None:
        return {'status': 'sealed', **asdict(state)}
    active = db.execute('SELECT 1 FROM takes WHERE round_id = ? AND complete = 0', (round_id,)).fetchone()
    if active is not None:
        return {'status': 'busy', 'revision': state.revision}
    db.execute('UPDATE rounds SET sealed_by = ? WHERE round_id = ?', (close_id, round_id))
    return {'status': 'sealed', **asdict(read_round(db, round_id))}
