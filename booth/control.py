from dataclasses import dataclass

from booth.boundaries import CaptureBoundary, read_boundaries, record_boundary
from booth.samples import next_sample_offset
from programme.positions import Problem, require_id
from programme.rounds import advance_round_revision, read_round, require_active


@dataclass(frozen=True)
class CutResult:
    round_id: str
    control_id: str
    action: str
    offset: int
    sequence: int


def read_cut_result(db, round_id, control_id):
    read_round(db, round_id)
    require_id(control_id, 'control_id')
    row = db.execute('SELECT * FROM cuts WHERE round_id = ? AND control_id = ?', (round_id, control_id)).fetchone()
    if row is None:
        raise Problem(404, 'unknown_control', 'no executed control with this id')
    return CutResult(**dict(row))


def apply_cut(db, round_id, control_id, action):
    state = read_round(db, round_id)
    require_id(control_id, 'control_id')
    if action not in ('stop', 'resume'):
        raise Problem(400, 'invalid_action', 'action must be stop or resume')
    boundaries = read_boundaries(db, round_id)
    for boundary in boundaries:
        if boundary.control_id == control_id:
            if boundary.action != action:
                raise Problem(409, 'control_conflict', 'control id already has a different action')
            return read_cut_result(db, round_id, control_id)
    require_active(state)
    mode = boundaries[-1].mode if boundaries else 'live'
    permitted = 'stop' if mode == 'live' else 'resume'
    if action != permitted:
        raise Problem(409, 'illegal_cut', f'{mode} permits only {permitted}')
    boundary = CaptureBoundary(round_id, len(boundaries) + 1, control_id, action, next_sample_offset(db, round_id))
    record_boundary(db, boundary)
    advance_round_revision(db, round_id)
    return read_cut_result(db, round_id, control_id)
