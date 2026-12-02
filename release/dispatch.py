from dataclasses import asdict

from programme.cues import last_open_cue
from programme.positions import Problem, require_id, require_integer
from programme.rounds import advance_round_revision, read_desk_state, read_round, require_active
from release.coverage import first_unsettled_range, read_capture_coverage
from release.eligibility import classify_capture_period
from release.fragments import find_fragments, freeze_fragment
from release.sources import fragment_payload, read_source_evidence


def offer_period(db, round_id, start, stop):
    state = read_round(db, round_id)
    require_integer(start, 'start')
    require_integer(stop, 'stop')
    if stop < start:
        raise Problem(400, 'invalid_range', 'stop must be at or after start')
    fragments = []
    gaps = []
    pending = []
    if start == stop:
        return {'status': 'settled', 'fragments': fragments, 'gaps': gaps, 'pending': pending}
    end, decisions = classify_capture_period(db, round_id)
    frozen = {fragment.start: fragment for fragment in find_fragments(db, round_id)}
    created = False
    for decision in decisions:
        left = max(start, decision.start)
        right = min(stop, decision.stop)
        if left >= right:
            continue
        if decision.kind == 'formal':
            fragment = frozen.get(decision.start)
            if fragment is None:
                require_active(state)
                fragment = freeze_fragment(db, round_id, decision)
                created = True
            fragments.append(fragment_payload(fragment))
        elif decision.kind == 'gap':
            gaps.append({'start': left, 'stop': right})
        else:
            pending.append({'start': left, 'stop': right, 'reason': decision.kind})
    if stop > end:
        pending.append({'start': max(start, end), 'stop': stop, 'reason': 'not_captured'})
    if created:
        advance_round_revision(db, round_id)
    return {'status': 'waiting' if pending else 'settled', 'fragments': fragments, 'gaps': gaps, 'pending': pending}


def read_dispatch(db, round_id, occurrence_id):
    read_round(db, round_id)
    require_id(occurrence_id, 'occurrence_id')
    return asdict(read_source_evidence(db, round_id, occurrence_id))


def read_release_inventory(db, round_id):
    state = read_round(db, round_id)
    coverage = read_capture_coverage(db, round_id)
    recording = db.execute('SELECT 1 FROM takes WHERE round_id = ? AND complete = 0', (round_id,)).fetchone()
    return {
        'round_id': round_id,
        'revision': state.revision,
        'sealed_by': state.sealed_by,
        'last_open_cue': asdict(last_open_cue(db, state)),
        'end': coverage.end,
        'recording': recording is not None,
        'ranges': coverage.ranges,
        'first_unsettled': first_unsettled_range(coverage),
        'desks': read_desk_state(db, round_id),
    }
