from dataclasses import asdict, dataclass

from listening.intake import list_received_fragments
from listening.receipts import DeliveryReceipt, list_deliveries


@dataclass(frozen=True)
class Reconciliation:
    deliveries: list[DeliveryReceipt]
    differences: list[dict]


def reconcile_deliveries(db, round_id, ranges):
    received = {item.source.occurrence_id: item for item in list_received_fragments(db, round_id)}
    deliveries = list_deliveries(db, round_id)
    delivered = {item.fragment['source']['occurrence_id']: item for item in deliveries}
    expected_order = []
    differences = []
    for entry in ranges:
        if entry['kind'] != 'offered':
            continue
        source = entry['source']
        occurrence = source['occurrence_id']
        expected_order.append(occurrence)
        intake = received.get(occurrence)
        receipt = delivered.get(occurrence)
        if intake is None:
            reason = 'unreceived'
        elif asdict(intake.source) != source:
            reason = 'source_mismatch'
        elif receipt is None:
            reason = 'unclaimed'
        elif receipt.fragment != intake.payload():
            reason = 'source_mismatch'
        else:
            continue
        differences.append({'reason': reason, 'occurrence_id': occurrence})
    extras = (received.keys() | delivered.keys()) - set(expected_order)
    for occurrence in sorted(extras):
        differences.append({'reason': 'unexpected_occurrence', 'occurrence_id': occurrence})
    if not differences and list(delivered) != expected_order:
        differences.append({'reason': 'delivery_order_mismatch'})
    return Reconciliation(deliveries, differences)
