from dataclasses import asdict, dataclass

from listening.intake import ReceivedFragment, list_received_fragments
from listening.receipts import list_deliveries


@dataclass(frozen=True)
class DeliveryReadiness:
    status: str
    reason: str | None = None
    offset: int | None = None
    fragment: ReceivedFragment | None = None


def read_waiting_prefix(db, round_id, inventory):
    received = {fragment.source.occurrence_id: fragment for fragment in list_received_fragments(db, round_id)}
    delivered = {receipt.fragment['source']['occurrence_id'] for receipt in list_deliveries(db, round_id)}
    cursor = 0
    for entry in inventory['ranges']:
        if entry['start'] != cursor or not cursor < entry['stop'] <= inventory['end']:
            return DeliveryReadiness('waiting', 'coverage_unknown', cursor)
        if entry['kind'] == 'pending':
            return DeliveryReadiness('waiting', entry['reason'], cursor)
        if entry['kind'] == 'offered':
            occurrence = entry['source']['occurrence_id']
            if occurrence not in delivered:
                fragment = received.get(occurrence)
                if fragment is None:
                    return DeliveryReadiness('waiting', 'unreceived', cursor)
                if asdict(fragment.source) != entry['source']:
                    return DeliveryReadiness('waiting', 'source_mismatch', cursor)
                return DeliveryReadiness('ready', fragment=fragment)
        elif entry['kind'] != 'gap':
            return DeliveryReadiness('waiting', 'coverage_unknown', cursor)
        cursor = entry['stop']
    if cursor != inventory['end']:
        return DeliveryReadiness('waiting', 'coverage_unknown', cursor)
    if inventory['recording']:
        return DeliveryReadiness('waiting', 'capture_in_progress', cursor)
    return DeliveryReadiness('idle')


def next_ready_fragment(db, round_id, inventory):
    return read_waiting_prefix(db, round_id, inventory)
