from dataclasses import dataclass


@dataclass(frozen=True)
class CaptureBoundary:
    round_id: str
    sequence: int
    control_id: str
    action: str
    offset: int

    @property
    def mode(self):
        return 'practice' if self.action == 'stop' else 'live'


@dataclass(frozen=True)
class ModeInterval:
    start: int
    stop: int
    mode: str
    cut_at_end: bool


def record_boundary(db, boundary):
    db.execute(
        'INSERT INTO cuts (round_id, sequence, control_id, action, offset) VALUES (?, ?, ?, ?, ?)',
        (boundary.round_id, boundary.sequence, boundary.control_id, boundary.action, boundary.offset),
    )


def read_boundaries(db, round_id):
    rows = db.execute('SELECT * FROM cuts WHERE round_id = ? ORDER BY sequence', (round_id,))
    return [CaptureBoundary(**dict(row)) for row in rows]


def read_mode_intervals(db, round_id, start, stop):
    intervals = []
    cursor = 0
    mode = 'live'
    for cut in read_boundaries(db, round_id):
        if cut.offset > stop:
            break
        left = max(cursor, start)
        if left < cut.offset:
            intervals.append(ModeInterval(left, cut.offset, mode, True))
        cursor = cut.offset
        mode = cut.mode
    left = max(cursor, start)
    if left < stop:
        intervals.append(ModeInterval(left, stop, mode, False))
    return intervals
