from programme.positions import Problem, lookup_position
from programme.rounds import advance_round_revision, read_round, require_active
from programme.sheets import read_sheet


def require_open_cue(db, state, cue_id):
    sheet = read_sheet(db, state.sheet_id)
    cue = lookup_position(sheet.cues, cue_id)
    if cue.position > state.open_position:
        raise Problem(409, 'cue_unopened', 'the preceding cue has not opened this position')
    return cue


def claim_cue(db, round_id, cue_id):
    state = read_round(db, round_id)
    cue = require_open_cue(db, state, cue_id)
    claimed = db.execute(
        'SELECT 1 FROM cue_claims WHERE round_id = ? AND position = ?', (round_id, cue.position)
    ).fetchone()
    if claimed is not None:
        return cue
    require_active(state)
    db.execute('INSERT INTO cue_claims VALUES (?, ?)', (round_id, cue.position))
    sheet = read_sheet(db, state.sheet_id)
    if cue.position == state.open_position and cue.position + 1 < len(sheet.cues):
        db.execute(
            'UPDATE rounds SET open_position = ? WHERE round_id = ?', (cue.position + 1, round_id)
        )
    advance_round_revision(db, round_id)
    return cue


def last_open_cue(db, state):
    return read_sheet(db, state.sheet_id).cues[state.open_position]
