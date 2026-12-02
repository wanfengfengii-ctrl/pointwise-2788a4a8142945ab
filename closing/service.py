import json

from closing.books import book_for_round, save_book
from closing.readiness import check_close_readiness
from listening.store import listening_transaction
from listening.takeover import desk_gate, pending_takeover, read_takeover
from programme.positions import Problem, Reply, require_id


def _read_attempt(db, round_id, close_id):
    row = db.execute(
        'SELECT result FROM close_attempts WHERE round_id = ? AND close_id = ?', (round_id, close_id)
    ).fetchone()
    return json.loads(row['result']) if row is not None else None


def read_close_attempt(db, round_id, close_id):
    require_id(round_id, 'round_id')
    require_id(close_id, 'close_id')
    result = _read_attempt(db, round_id, close_id)
    if result is None:
        raise Problem(404, 'unknown_close', 'no persisted close result with this id')
    return result


def _remember(db, round_id, close_id, **outcome):
    result = {'round_id': round_id, 'close_id': close_id, **outcome}
    db.execute(
        '''INSERT INTO close_attempts VALUES (?, ?, ?)
           ON CONFLICT (round_id, close_id) DO UPDATE SET result = excluded.result''',
        (round_id, close_id, json.dumps(result)),
    )
    return result


def close_round(path, round_id, close_id, booth_call, desk_id=None):
    require_id(round_id, 'round_id')
    require_id(close_id, 'close_id')
    with listening_transaction(path, write=True) as db:
        previous = _read_attempt(db, round_id, close_id)
        if previous is not None and previous['status'] == 'closed':
            return previous
        book = book_for_round(db, round_id)
        if book is not None:
            return _remember(db, round_id, close_id, status='closed', book_id=book.book_id)
        record = read_takeover(db, round_id)
        try:
            inventory = booth_call('/inventory', round_id=round_id)
        except Problem as exc:
            if exc.status == 503 and pending_takeover(record, desk_id):
                pending = _remember(db, round_id, close_id, status='pending',
                                    differences=[{'reason': 'takeover_unverified'}])
                return Reply(202, pending)
            raise
        gate = desk_gate(inventory, record, desk_id)
        if gate == 'retired':
            raise Problem(409, 'desk_retired', 'this desk is not the active desk for the round')
        if gate == 'pending':
            pending = _remember(db, round_id, close_id, status='pending',
                                differences=[{'reason': 'takeover_unverified'}])
            return Reply(202, pending)
        readiness = check_close_readiness(db, round_id, inventory)
        if not readiness.ready:
            return _remember(db, round_id, close_id, status='pending', differences=readiness.differences)
        seal = booth_call('/seal', round_id=round_id, revision=inventory['revision'], close_id=close_id)
        if seal['status'] != 'sealed':
            reason = 'revision_changed' if seal['status'] == 'stale' else 'capture_in_progress'
            return _remember(db, round_id, close_id, status='pending', differences=[{'reason': reason}])
        book = save_book(db, inventory, seal, readiness.reconciliation.deliveries)
        return _remember(db, round_id, close_id, status='closed', book_id=book.book_id)
