from dataclasses import dataclass

from booth.boundaries import read_mode_intervals
from booth.samples import next_sample_offset


@dataclass(frozen=True)
class RangeDecision:
    start: int
    stop: int
    kind: str
    take_id: int
    cue_id: str
    position: int


def classify_capture_period(db, round_id):
    end = next_sample_offset(db, round_id)
    intervals = read_mode_intervals(db, round_id, 0, end)
    batches = db.execute(
        'SELECT * FROM takes WHERE round_id = ? AND start < stop ORDER BY start', (round_id,)
    )
    interval_index = 0
    decisions = []
    for batch in batches:
        while interval_index < len(intervals):
            interval = intervals[interval_index]
            if interval.start >= batch['stop']:
                break
            start = max(interval.start, batch['start'])
            stop = min(interval.stop, batch['stop'])
            if start < stop:
                if interval.mode == 'practice':
                    kind = 'gap'
                elif batch['complete'] or (interval.cut_at_end and stop == interval.stop):
                    kind = 'formal'
                else:
                    kind = 'capture_in_progress'
                decisions.append(RangeDecision(start, stop, kind, batch['take_id'], batch['cue_id'], batch['position']))
            if interval.stop > batch['stop']:
                break
            interval_index += 1
    return end, decisions
