import json
from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class DeliveryReceipt:
    round_id: str
    claim_id: str
    delivery_id: int
    fragment: dict

    def payload(self):
        return asdict(self)


def record_delivery(db, round_id, claim_id, fragment):
    delivery_id = db.execute(
        'SELECT COALESCE(MAX(delivery_id), 0) + 1 FROM deliveries WHERE round_id = ?', (round_id,)
    ).fetchone()[0]
    receipt = DeliveryReceipt(round_id, claim_id, delivery_id, fragment.payload())
    db.execute(
        'INSERT INTO deliveries VALUES (?, ?, ?, ?, ?)',
        (round_id, delivery_id, fragment.source.occurrence_id, claim_id, json.dumps(receipt.payload())),
    )
    return receipt


def store_receipt(db, receipt):
    db.execute(
        'INSERT INTO deliveries VALUES (?, ?, ?, ?, ?)',
        (receipt.round_id, receipt.delivery_id, receipt.fragment['source']['occurrence_id'],
         receipt.claim_id, json.dumps(receipt.payload())),
    )
    return receipt


def receipt_for_claim(db, round_id, claim_id):
    row = db.execute(
        'SELECT receipt FROM deliveries WHERE round_id = ? AND claim_id = ?', (round_id, claim_id)
    ).fetchone()
    return DeliveryReceipt(**json.loads(row['receipt'])) if row is not None else None


def receipt_for_delivery(db, round_id, delivery_id):
    row = db.execute(
        'SELECT receipt FROM deliveries WHERE round_id = ? AND delivery_id = ?', (round_id, delivery_id)
    ).fetchone()
    return DeliveryReceipt(**json.loads(row['receipt'])) if row is not None else None


def list_deliveries(db, round_id):
    rows = db.execute('SELECT receipt FROM deliveries WHERE round_id = ? ORDER BY delivery_id', (round_id,))
    return [DeliveryReceipt(**json.loads(row['receipt'])) for row in rows]
