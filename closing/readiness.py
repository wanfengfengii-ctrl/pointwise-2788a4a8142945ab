from dataclasses import dataclass

from closing.reconcile import Reconciliation, reconcile_deliveries


@dataclass(frozen=True)
class CloseReadiness:
    ready: bool
    differences: list[dict]
    reconciliation: Reconciliation | None = None


def check_close_readiness(db, round_id, inventory):
    if inventory['recording']:
        return CloseReadiness(False, [{'reason': 'capture_in_progress'}])
    cursor = 0
    last_position = inventory['last_open_cue']['position']
    for entry in inventory['ranges']:
        if entry['start'] != cursor or not cursor < entry['stop'] <= inventory['end']:
            return CloseReadiness(False, [{'reason': 'coverage_unknown', 'offset': cursor}])
        if entry['kind'] == 'pending':
            return CloseReadiness(False, [{'reason': entry['reason'], 'offset': cursor}])
        if entry['kind'] == 'offered':
            source = entry['source']
            if (source['round_id'] != round_id or source['position'] > last_position
                    or source['start'] != cursor or source['stop'] != entry['stop']):
                return CloseReadiness(False, [{'reason': 'source_mismatch', 'offset': cursor}])
        elif entry['kind'] != 'gap':
            return CloseReadiness(False, [{'reason': 'coverage_unknown', 'offset': cursor}])
        cursor = entry['stop']
    if cursor != inventory['end']:
        return CloseReadiness(False, [{'reason': 'coverage_unknown', 'offset': cursor}])
    reconciliation = reconcile_deliveries(db, round_id, inventory['ranges'])
    return CloseReadiness(not reconciliation.differences, reconciliation.differences, reconciliation)
