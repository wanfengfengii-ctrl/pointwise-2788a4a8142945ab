import json
from dataclasses import asdict, dataclass, fields

from programme.positions import Problem, require_id
from release.sources import FragmentSource, frame_digest


@dataclass(frozen=True)
class ReceivedFragment:
    source: FragmentSource
    samples: tuple[str, ...]

    def payload(self):
        return {'source': asdict(self.source), 'samples': list(self.samples)}


def _from_stored(payload):
    data = json.loads(payload)
    return ReceivedFragment(FragmentSource(**data['source']), tuple(data['samples']))


def read_received_fragment(db, round_id, occurrence_id):
    row = db.execute(
        'SELECT fragment FROM received WHERE round_id = ? AND occurrence_id = ?', (round_id, occurrence_id)
    ).fetchone()
    return _from_stored(row['fragment']) if row is not None else None


def list_received_fragments(db, round_id):
    rows = db.execute('SELECT fragment FROM received WHERE round_id = ? ORDER BY received_id', (round_id,))
    return [_from_stored(row['fragment']) for row in rows]


def parse_fragment(round_id, fragment):
    require_id(round_id, 'round_id')
    if not isinstance(fragment, dict) or fragment.keys() != {'source', 'samples'}:
        raise Problem(400, 'invalid_fragment', 'fragment needs source and samples')
    source = fragment['source']
    samples = fragment['samples']
    if not isinstance(source, dict) or source.keys() != {field.name for field in fields(FragmentSource)}:
        raise Problem(400, 'invalid_fragment', 'fragment source fields are incomplete')
    for name in ('round_id', 'occurrence_id', 'cue_id', 'sha256'):
        require_id(source[name], name)
    for name in ('take_id', 'position', 'start', 'stop'):
        if type(source[name]) is not int or not 0 <= source[name] <= 2**63 - 1:
            raise Problem(400, 'invalid_fragment', f'{name} must be a nonnegative integer')
    if not isinstance(samples, list) or not samples or any(not isinstance(frame, str) for frame in samples):
        raise Problem(400, 'invalid_fragment', 'fragment samples must be nonempty text frames')
    try:
        digest = frame_digest(samples)
    except UnicodeError as exc:
        raise Problem(400, 'invalid_fragment', 'fragment frames must encode as UTF-8') from exc
    if (source['round_id'] != round_id or source['stop'] - source['start'] != len(samples)
            or source['sha256'] != digest):
        raise Problem(409, 'source_mismatch', 'fragment does not match its round, range or frame digest')
    return ReceivedFragment(FragmentSource(**source), tuple(samples))


def receive_fragment(db, fragment, evidence):
    source = fragment.source
    if asdict(source) != evidence:
        raise Problem(409, 'source_mismatch', 'fragment does not match the booth dispatch record')
    previous = read_received_fragment(db, source.round_id, source.occurrence_id)
    if previous is not None:
        if previous != fragment:
            raise Problem(409, 'source_mismatch', 'received occurrence has conflicting material')
        return previous
    db.execute(
        'INSERT INTO received (round_id, occurrence_id, start, fragment) VALUES (?, ?, ?, ?)',
        (source.round_id, source.occurrence_id, source.start, json.dumps(fragment.payload())),
    )
    return fragment
