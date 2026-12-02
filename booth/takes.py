from booth.samples import SampleBatch, append_samples, encode_samples, next_sample_offset
from booth.store import booth_transaction
from programme.cues import require_open_cue
from programme.positions import Problem, require_integer
from programme.rounds import advance_round_revision, read_round, require_active


def read_take(db, round_id, take_id):
    require_integer(take_id, 'take_id', minimum=1)
    row = db.execute('SELECT * FROM takes WHERE round_id = ? AND take_id = ?', (round_id, take_id)).fetchone()
    if row is None:
        raise Problem(404, 'unknown_take', 'no such sample batch in this round')
    data = dict(row)
    data['complete'] = bool(data['complete'])
    return SampleBatch(**data)


def accept_take(path, round_id, cue_id, samples, after_frame=None):
    frames = encode_samples(samples)
    with booth_transaction(path, write=True) as db:
        state = read_round(db, round_id)
        require_active(state)
        cue = require_open_cue(db, state, cue_id)
        offset = next_sample_offset(db, round_id)
        take_id = db.execute(
            'INSERT INTO takes (round_id, cue_id, position, start, stop) VALUES (?, ?, ?, ?, ?)',
            (round_id, cue.cue_id, cue.position, offset, offset),
        ).lastrowid
        advance_round_revision(db, round_id)
    try:
        for frame in frames:
            with booth_transaction(path, write=True) as db:
                batch = read_take(db, round_id, take_id)
                stop = append_samples(db, batch, (frame,))
                advance_round_revision(db, round_id)
            if after_frame is not None:
                after_frame(round_id, stop)
    finally:
        with booth_transaction(path, write=True) as db:
            db.execute('UPDATE takes SET complete = 1 WHERE take_id = ?', (take_id,))
            advance_round_revision(db, round_id)
            completed = read_take(db, round_id, take_id)
    return completed


def finish_interrupted_takes(path):
    with booth_transaction(path, write=True) as db:
        rounds = db.execute('SELECT round_id FROM takes WHERE complete = 0').fetchall()
        for row in rounds:
            advance_round_revision(db, row['round_id'])
        db.execute('UPDATE takes SET complete = 1 WHERE complete = 0')
