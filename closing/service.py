import json

from closing.books import book_for_round, save_book
from closing.readiness import check_close_readiness
from listening.store import listening_transaction
from programme.positions import Problem, require_id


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


def close_round(path, round_id, close_id, booth_call):
    require_id(round_id, 'round_id')
    require_id(close_id, 'close_id')
    with listening_transaction(path, write=True) as db:
        previous = _read_attempt(db, round_id, close_id)
        if previous is not None and previous['status'] == 'closed':
            return previous
        book = book_for_round(db, round_id)
        if book is not None:
            return _remember(db, round_id, close_id, status='closed', book_id=book.book_id)
        inventory = booth_call('/inventory', round_id=round_id)
        readiness = check_close_readiness(db, round_id, inventory)
        if not readiness.ready:
            return _remember(db, round_id, close_id, status='pending', differences=readiness.differences)
        seal = booth_call('/seal', round_id=round_id, revision=inventory['revision'], close_id=close_id)
        if seal['status'] != 'sealed':
            reason = 'revision_changed' if seal['status'] == 'stale' else 'capture_in_progress'
            return _remember(db, round_id, close_id, status='pending', differences=[{'reason': reason}])
        book = save_book(db, inventory, seal, readiness.reconciliation.deliveries)
        return _remember(db, round_id, close_id, status='closed', book_id=book.book_id)
