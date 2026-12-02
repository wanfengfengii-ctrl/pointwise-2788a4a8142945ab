import json

from programme.positions import Problem, require_id
from programme.rounds import read_desk_state, read_round
from release.fragments import read_fragment
from release.sources import fragment_payload


def _deliveries_view(db, round_id, active_desk):
    rows = db.execute(
        'SELECT receipt FROM desk_deliveries WHERE round_id = ? ORDER BY delivery_id', (round_id,)
    ).fetchall()
    return {'active_desk': active_desk, 'deliveries': [json.loads(row['receipt']) for row in rows]}


def record_desk_delivery(db, round_id, desk_id, claim_id, occurrence_id):
    """Persist a first-claim of an enabled round into the shared ledger.

    The booth assigns the delivery number and stores the canonical receipt so a
    standby desk can restore it after a takeover. Replays of the same claim id
    return the established receipt.
    """
    require_id(round_id, 'round_id')
    require_id(desk_id, 'desk_id')
    require_id(claim_id, 'claim_id')
    require_id(occurrence_id, 'occurrence_id')
    read_round(db, round_id)
    registration = read_desk_state(db, round_id)
    if registration is None:
        raise Problem(409, 'desk_round_disabled', 'round was not opened with a listening desk')
    row = db.execute(
        'SELECT receipt FROM desk_deliveries WHERE round_id = ? AND claim_id = ?', (round_id, claim_id)
    ).fetchone()
    if row is not None:
        receipt = json.loads(row['receipt'])
        if receipt['fragment']['source']['occurrence_id'] != occurrence_id:
            raise Problem(409, 'delivery_conflict', 'claim id already names another delivery')
        return receipt
    if desk_id != registration['active_desk']:
        raise Problem(409, 'desk_retired', 'this desk is not the active desk for the round')
    fragment = fragment_payload(read_fragment(db, round_id, occurrence_id))
    delivery_id = db.execute(
        'SELECT COALESCE(MAX(delivery_id), 0) + 1 FROM desk_deliveries WHERE round_id = ?', (round_id,)
    ).fetchone()[0]
    receipt = {'round_id': round_id, 'claim_id': claim_id, 'delivery_id': delivery_id, 'fragment': fragment}
    db.execute(
        'INSERT INTO desk_deliveries VALUES (?, ?, ?, ?, ?, ?)',
        (round_id, delivery_id, claim_id, occurrence_id, json.dumps(receipt), desk_id),
    )
    return receipt


def record_desk_takeover(db, round_id, takeover_id, from_desk, to_desk):
    """Persist the one-time desk takeover of an enabled round.

    Once the takeover is established the old desk is retired: its later claims
    can no longer be signed. The response carries every delivery established
    before the takeover so the standby desk can restore them in order.
    """
    require_id(round_id, 'round_id')
    require_id(takeover_id, 'takeover_id')
    require_id(from_desk, 'from_desk')
    require_id(to_desk, 'to_desk')
    state = read_round(db, round_id)
    registration = read_desk_state(db, round_id)
    if registration is None:
        raise Problem(409, 'desk_round_disabled', 'round was not opened with a listening desk')
    existing = db.execute(
        'SELECT takeover_id, from_desk, to_desk FROM desk_takeovers WHERE round_id = ?', (round_id,)
    ).fetchone()
    if existing is not None:
        if (existing['takeover_id'], existing['from_desk'], existing['to_desk']) == (takeover_id, from_desk, to_desk):
            return _deliveries_view(db, round_id, existing['to_desk'])
        raise Problem(409, 'takeover_conflict', 'round already established another takeover')
    if state.sealed_by is not None:
        raise Problem(409, 'round_sealed', 'this round is sealed')
    if from_desk != registration['active_desk'] or from_desk == to_desk:
        raise Problem(409, 'takeover_conflict', 'takeover desks do not match the active desk')
    db.execute(
        'INSERT INTO desk_takeovers VALUES (?, ?, ?, ?)', (round_id, takeover_id, from_desk, to_desk)
    )
    db.execute('UPDATE desk_rounds SET active_desk = ? WHERE round_id = ?', (to_desk, round_id))
    return _deliveries_view(db, round_id, to_desk)
