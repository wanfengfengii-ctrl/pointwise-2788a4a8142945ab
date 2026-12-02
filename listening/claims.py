from listening.receipts import receipt_for_claim, receipt_for_delivery, record_delivery
from listening.sequence import next_ready_fragment
from listening.store import listening_transaction
from programme.positions import Problem, require_id, require_integer


def _delivered(receipt):
    return {'status': 'delivered', 'receipt': receipt.payload()}


def claim_next(path, round_id, claim_id, booth_call):
    require_id(round_id, 'round_id')
    require_id(claim_id, 'claim_id')
    with listening_transaction(path) as db:
        previous = receipt_for_claim(db, round_id, claim_id)
    if previous is not None:
        return _delivered(previous)
    inventory = booth_call('/inventory', round_id=round_id)
    with listening_transaction(path, write=True) as db:
        previous = receipt_for_claim(db, round_id, claim_id)
        if previous is not None:
            return _delivered(previous)
        readiness = next_ready_fragment(db, round_id, inventory)
        if readiness.fragment is not None:
            return _delivered(record_delivery(db, round_id, claim_id, readiness.fragment))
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
