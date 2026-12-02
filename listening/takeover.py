import json
from dataclasses import dataclass

from listening.intake import read_received_fragment
from listening.receipts import DeliveryReceipt, receipt_for_delivery, store_receipt
from listening.store import listening_transaction
from programme.positions import Problem, Reply, require_id


@dataclass(frozen=True)
class TakeoverRecord:
    round_id: str
    takeover_id: str
    from_desk: str
    to_desk: str
    status: str
    result: str | None


def read_takeover(db, round_id):
    row = db.execute('SELECT * FROM takeovers WHERE round_id = ?', (round_id,)).fetchone()
    return TakeoverRecord(**dict(row)) if row is not None else None


def pending_takeover(record, desk_id):
    """This desk started a takeover of the round but has not verified it yet."""
    return record is not None and record.status != 'completed' and record.to_desk == desk_id


def desk_gate(inventory, record, desk_id):
    """Classify how this desk may serve a first-claim or close of the round."""
    desks = inventory.get('desks')
    if desks is None:
        return 'ordinary'
    if desk_id is not None and desk_id == desks['active_desk']:
        if desks['active_desk'] == desks['initial_desk']:
            return 'active'
        if record is not None and record.status == 'completed' and record.to_desk == desk_id:
            return 'active'
        return 'pending'
    if pending_takeover(record, desk_id):
        return 'pending'
    return 'retired'


def _restore_delivery(db, round_id, receipt):
    fragment = receipt.fragment
    source = fragment['source']
    stored = read_received_fragment(db, round_id, source['occurrence_id'])
    if stored is None:
        db.execute(
            'INSERT INTO received (round_id, occurrence_id, start, fragment) VALUES (?, ?, ?, ?)',
            (round_id, source['occurrence_id'], source['start'], json.dumps(fragment)),
        )
    elif stored.payload() != fragment:
        raise Problem(409, 'takeover_conflict', 'backup content conflicts with the established delivery')
    previous = receipt_for_delivery(db, round_id, receipt.delivery_id)
    if previous is None:
        store_receipt(db, receipt)
    elif previous != receipt:
        raise Problem(409, 'takeover_conflict', 'backup deliveries conflict with the established delivery')


def _restore_deliveries(db, round_id, receipts):
    restored_through = 0
    for payload in receipts:
        receipt = DeliveryReceipt(**payload)
        _restore_delivery(db, round_id, receipt)
        if receipt.delivery_id == restored_through + 1:
            restored_through = receipt.delivery_id
    return restored_through


def _pending_payload(round_id, takeover_id):
    return {
        'round_id': round_id, 'takeover_id': takeover_id, 'status': 'pending',
        'active_desk': None, 'restored_through': 0,
    }


def request_takeover(path, round_id, takeover_id, from_desk, to_desk, booth_call, desk_id):
    require_id(round_id, 'round_id')
    require_id(takeover_id, 'takeover_id')
    require_id(from_desk, 'from_desk')
    require_id(to_desk, 'to_desk')
    if desk_id is None or to_desk != desk_id:
        raise Problem(409, 'desk_mismatch', 'takeover target must name this desk')
    with listening_transaction(path, write=True) as db:
        record = read_takeover(db, round_id)
        if record is not None:
            if record.takeover_id != takeover_id:
                raise Problem(409, 'takeover_conflict', 'round already has another takeover order')
            if (record.from_desk, record.to_desk) != (from_desk, to_desk):
                raise Problem(409, 'takeover_conflict', 'takeover id is bound to other desks')
            if record.status == 'completed':
                return json.loads(record.result)
        try:
            ledger = booth_call(
                '/desk-takeover', round_id=round_id, takeover_id=takeover_id,
                from_desk=from_desk, to_desk=to_desk,
            )
        except Problem as exc:
            if exc.status != 503:
                raise
            if record is None:
                db.execute(
                    'INSERT INTO takeovers (round_id, takeover_id, from_desk, to_desk, status) '
                    'VALUES (?, ?, ?, ?, ?)',
                    (round_id, takeover_id, from_desk, to_desk, 'pending'),
                )
            return Reply(202, _pending_payload(round_id, takeover_id))
        restored_through = _restore_deliveries(db, round_id, ledger['deliveries'])
        result = {
            'round_id': round_id, 'takeover_id': takeover_id, 'status': 'completed',
            'active_desk': to_desk, 'restored_through': restored_through,
        }
        db.execute(
            'INSERT INTO takeovers (round_id, takeover_id, from_desk, to_desk, status, result) '
            'VALUES (?, ?, ?, ?, ?, ?) '
            'ON CONFLICT (round_id) DO UPDATE SET status = excluded.status, result = excluded.result',
            (round_id, takeover_id, from_desk, to_desk, 'completed', json.dumps(result)),
        )
        return result
