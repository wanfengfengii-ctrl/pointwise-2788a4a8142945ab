from dataclasses import dataclass


class Problem(Exception):
    def __init__(self, status, code, message):
        super().__init__(message)
        self.status = status
        self.code = code

    def body(self):
        return {'error': self.code, 'message': str(self)}


class Reply:
    """A successful route result that must be sent with a non-200 HTTP status."""

    def __init__(self, status, payload):
        self.status = status
        self.payload = payload


def require_id(value, name):
    if not isinstance(value, str) or not value.strip():
        raise Problem(400, 'invalid_input', f'{name} must be nonempty text')
    try:
        value.encode('utf-8')
    except UnicodeError as exc:
        raise Problem(400, 'invalid_input', f'{name} must encode as UTF-8') from exc
    return value


def require_integer(value, name, minimum=0):
    if type(value) is not int or not minimum <= value <= 2**63 - 1:
        raise Problem(400, 'invalid_input', f'{name} must be an integer from {minimum} to {2**63 - 1}')
    return value


@dataclass(frozen=True)
class CuePosition:
    cue_id: str
    position: int
    text: str


def index_positions(cues):
    if not isinstance(cues, list) or not cues:
        raise Problem(400, 'invalid_cues', 'a sheet needs at least one cue')
    positions = []
    seen = set()
    for position, cue in enumerate(cues):
        if not isinstance(cue, dict) or cue.keys() != {'cue_id', 'text'}:
            raise Problem(400, 'invalid_cues', 'each cue needs cue_id and text')
        cue_id = require_id(cue['cue_id'], 'cue_id')
        text = require_id(cue['text'], 'text')
        if cue_id in seen:
            raise Problem(400, 'duplicate_cue', f'cue {cue_id} occurs twice on this sheet')
        seen.add(cue_id)
        positions.append(CuePosition(cue_id, position, text))
    return tuple(positions)


def lookup_position(positions, cue_id):
    require_id(cue_id, 'cue_id')
    for cue in positions:
        if cue.cue_id == cue_id:
            return cue
    raise Problem(404, 'unknown_cue', f'cue {cue_id} is absent from this sheet')
