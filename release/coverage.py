from dataclasses import asdict, dataclass

from release.eligibility import classify_capture_period
from release.fragments import find_fragments
from release.sources import source_for_fragment


@dataclass(frozen=True)
class CaptureCoverage:
    end: int
    ranges: list[dict]


def read_capture_coverage(db, round_id):
    end, decisions = classify_capture_period(db, round_id)
    offered = {fragment.start: fragment for fragment in find_fragments(db, round_id)}
    ranges = []
    for decision in decisions:
        entry = {'start': decision.start, 'stop': decision.stop}
        if decision.kind == 'gap':
            entry['kind'] = 'gap'
        elif decision.kind == 'capture_in_progress':
            entry.update(kind='pending', reason='capture_in_progress')
        else:
            fragment = offered.get(decision.start)
            if fragment is None:
                entry.update(kind='pending', reason='unoffered')
            else:
                entry.update(kind='offered', source=asdict(source_for_fragment(fragment)))
        ranges.append(entry)
    return CaptureCoverage(end, ranges)


def first_unsettled_range(coverage):
    return next((entry for entry in coverage.ranges if entry['kind'] == 'pending'), None)
