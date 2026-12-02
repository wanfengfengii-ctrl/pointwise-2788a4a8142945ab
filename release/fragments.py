import json
from dataclasses import dataclass

from booth.samples import read_raw_range
from programme.positions import Problem


@dataclass(frozen=True)
class PublicFragment:
    round_id: str
    occurrence_id: str
    take_id: int
    cue_id: str
    position: int
    start: int
    stop: int
    frames: tuple[str, ...]


def _fragment(row):
    data = dict(row)
    data['frames'] = tuple(json.loads(data['frames']))
    return PublicFragment(**data)


def find_fragments(db, round_id):
    rows = db.execute('SELECT * FROM fragments WHERE round_id = ? ORDER BY start', (round_id,))
    return [_fragment(row) for row in rows]


def read_fragment(db, round_id, occurrence_id):
    row = db.execute(
        'SELECT * FROM fragments WHERE round_id = ? AND occurrence_id = ?', (round_id, occurrence_id)
    ).fetchone()
    if row is None:
        raise Problem(404, 'unknown_occurrence', 'formal occurrence has not been offered in this round')
    return _fragment(row)


def freeze_fragment(db, round_id, decision):
    if decision.kind != 'formal':
        raise RuntimeError('only a settled formal range can be frozen')
    rows = read_raw_range(db, round_id, decision.start, decision.stop)
    if len(rows) != decision.stop - decision.start or any(row['take_id'] != decision.take_id for row in rows):
        raise RuntimeError('formal range does not match the captured batch')
    occurrence_id = f'{decision.take_id}:{decision.start}'
    frames = tuple(row['text'] for row in rows)
    db.execute(
        'INSERT INTO fragments VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
        (round_id, occurrence_id, decision.take_id, decision.cue_id, decision.position,
         decision.start, decision.stop, json.dumps(frames)),
    )
    return PublicFragment(round_id, occurrence_id, decision.take_id, decision.cue_id, decision.position,
                          decision.start, decision.stop, frames)
