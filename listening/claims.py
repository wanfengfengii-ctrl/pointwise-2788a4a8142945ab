from listening.receipts import DeliveryReceipt, receipt_for_claim, receipt_for_delivery, record_delivery, store_receipt
from listening.sequence import next_ready_fragment
from listening.store import listening_transaction
from listening.takeover import desk_gate, pending_takeover, read_takeover
from programme.positions import Problem, Reply, require_id, require_integer


def _delivered(receipt):
    return {'status': 'delivered', 'receipt': receipt.payload()}


def claim_next(path, round_id, claim_id, booth_call, desk_id=None):
    require_id(round_id, 'round_id')
    require_id(claim_id, 'claim_id')
    with listening_transaction(path) as db:
        previous = receipt_for_claim(db, round_id, claim_id)
        record = read_takeover(db, round_id)
    if previous is not None:
        return _delivered(previous)
    try:
        inventory = booth_call('/inventory', round_id=round_id)
    except Problem as exc:
        if exc.status == 503 and pending_takeover(record, desk_id):
            return Reply(202, {'status': 'pending'})
        raise
    gate = desk_gate(inventory, record, desk_id)
    if gate == 'retired':
        raise Problem(409, 'desk_retired', 'this desk is not the active desk for the round')
    if gate == 'pending':
        return Reply(202, {'status': 'pending'})
    with listening_transaction(path, write=True) as db:
        previous = receipt_for_claim(db, round_id, claim_id)
        if previous is not None:
            return _delivered(previous)
        readiness = next_ready_fragment(db, round_id, inventory)
        if readiness.fragment is not None:
            if gate == 'ordinary':
                return _delivered(record_delivery(db, round_id, claim_id, readiness.fragment))
            established = booth_call(
                '/desk-claim', round_id=round_id, desk_id=desk_id, claim_id=claim_id,
                occurrence_id=readiness.fragment.source.occurrence_id,
            )
            return _delivered(store_receipt(db, DeliveryReceipt(**established)))
        if readiness.status == 'waiting':
            return {'status': 'waiting', 'reason': readiness.reason, 'offset': readiness.offset}
        return {'status': 'idle'}


def reclaim_delivery(db, round_id, delivery_id):
    require_id(round_id, 'round_id')
    require_integer(delivery_id, 'delivery_id', minimum=1)
    receipt = receipt_for_delivery(db, round_id, delivery_id)
    if receipt is None:
        raise Problem(404, 'unknown_delivery', 'no delivered receipt with this number in the round')
    return _delivered(receipt)
