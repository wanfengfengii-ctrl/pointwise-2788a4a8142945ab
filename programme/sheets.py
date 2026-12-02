import json
from dataclasses import asdict, dataclass

from programme.positions import CuePosition, Problem, index_positions, require_id


@dataclass(frozen=True)
class FrozenSheet:
    sheet_id: str
    cues: tuple[CuePosition, ...]

    def payload(self):
        return {'sheet_id': self.sheet_id, 'cues': [asdict(cue) for cue in self.cues]}


def load_sheet(db, sheet_id, cues):
    require_id(sheet_id, 'sheet_id')
    incoming = FrozenSheet(sheet_id, index_positions(cues))
    row = db.execute('SELECT cues FROM sheets WHERE sheet_id = ?', (sheet_id,)).fetchone()
    if row is not None:
        previous = FrozenSheet(sheet_id, tuple(CuePosition(**cue) for cue in json.loads(row['cues'])))
        if previous != incoming:
            raise Problem(409, 'sheet_conflict', 'sheet id already names a different fixed score')
        return previous
    db.execute('INSERT INTO sheets VALUES (?, ?)', (sheet_id, json.dumps(incoming.payload()['cues'])))
    return incoming


def read_sheet(db, sheet_id):
    require_id(sheet_id, 'sheet_id')
    row = db.execute('SELECT cues FROM sheets WHERE sheet_id = ?', (sheet_id,)).fetchone()
    if row is None:
        raise Problem(404, 'unknown_sheet', f'sheet {sheet_id} was not loaded')
    return FrozenSheet(sheet_id, tuple(CuePosition(**cue) for cue in json.loads(row['cues'])))
