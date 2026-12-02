from dataclasses import dataclass

from programme.positions import Problem, require_integer


@dataclass(frozen=True)
class SampleBatch:
    take_id: int
    round_id: str
    cue_id: str
    position: int
    start: int
    stop: int
    complete: bool


def encode_samples(samples):
    if not isinstance(samples, list) or not samples or any(not isinstance(frame, str) for frame in samples):
        raise Problem(400, 'invalid_samples', 'samples must be a nonempty list of text frames')
    try:
        return tuple(frame.encode('utf-8') for frame in samples)
    except UnicodeError as exc:
        raise Problem(400, 'invalid_samples', 'every frame must encode as UTF-8') from exc


def next_sample_offset(db, round_id):
    return db.execute(
        'SELECT COALESCE(MAX(offset) + 1, 0) FROM samples WHERE round_id = ?', (round_id,)
    ).fetchone()[0]


def append_samples(db, batch, frames):
    if batch.complete or batch.stop != next_sample_offset(db, batch.round_id):
        raise RuntimeError('only the active batch may append at the current offset')
    db.executemany(
        'INSERT INTO samples VALUES (?, ?, ?, ?)',
        ((batch.round_id, offset, batch.take_id, frame) for offset, frame in enumerate(frames, batch.stop)),
    )
    stop = batch.stop + len(frames)
    db.execute('UPDATE takes SET stop = ? WHERE take_id = ?', (stop, batch.take_id))
    return stop


def read_raw_range(db, round_id, start, stop):
    require_integer(start, 'start')
    require_integer(stop, 'stop')
    if stop < start:
        raise Problem(400, 'invalid_range', 'stop must be at or after start')
    rows = db.execute(
        'SELECT offset, take_id, data FROM samples WHERE round_id = ? AND offset >= ? AND offset < ? ORDER BY offset',
        (round_id, start, stop),
    )
    return [{'offset': row['offset'], 'take_id': row['take_id'], 'text': row['data'].decode('utf-8')} for row in rows]
