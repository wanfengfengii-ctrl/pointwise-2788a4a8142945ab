from dataclasses import asdict, dataclass
from hashlib import sha256

from release.fragments import read_fragment


@dataclass(frozen=True)
class FragmentSource:
    round_id: str
    occurrence_id: str
    take_id: int
    cue_id: str
    position: int
    start: int
    stop: int
    sha256: str


def frame_digest(frames):
    digest = sha256()
    for frame in frames:
        data = frame.encode('utf-8')
        digest.update(len(data).to_bytes(8, 'big'))
        digest.update(data)
    return digest.hexdigest()


def source_for_fragment(fragment):
    return FragmentSource(
        fragment.round_id, fragment.occurrence_id, fragment.take_id, fragment.cue_id,
        fragment.position, fragment.start, fragment.stop, frame_digest(fragment.frames),
    )


def read_source_evidence(db, round_id, occurrence_id):
    return source_for_fragment(read_fragment(db, round_id, occurrence_id))


def fragment_payload(fragment):
    return {'source': asdict(source_for_fragment(fragment)), 'samples': list(fragment.frames)}
