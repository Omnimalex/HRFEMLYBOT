"""Per-chat FIFO queue. Index 0 is always the track that is playing."""
from dataclasses import dataclass
from typing import Optional


@dataclass
class Track:
    title: str
    duration: str
    url: str                          # YouTube page URL
    thumbnail_url: str
    requested_by: str
    file_path: Optional[str] = None   # set once downloaded
    next_song: Optional[str] = None   # title of the following track


queues: dict[int, list[Track]] = {}


def _link(chat_id: int) -> None:
    q = queues.get(chat_id, [])
    for i, track in enumerate(q):
        track.next_song = q[i + 1].title if i + 1 < len(q) else None


def add(chat_id: int, track: Track) -> int:
    """Append a track and return its position (0 = plays now)."""
    queues.setdefault(chat_id, []).append(track)
    _link(chat_id)
    return len(queues[chat_id]) - 1


def get_queue(chat_id: int) -> list[Track]:
    return list(queues.get(chat_id, []))


def get_current(chat_id: int) -> Optional[Track]:
    q = queues.get(chat_id)
    return q[0] if q else None


def get_next(chat_id: int) -> Optional[Track]:
    q = queues.get(chat_id, [])
    return q[1] if len(q) > 1 else None


def pop(chat_id: int) -> Optional[Track]:
    """Remove and return the current track."""
    q = queues.get(chat_id)
    if not q:
        return None
    track = q.pop(0)
    _link(chat_id)
    return track


def clear(chat_id: int) -> list[Track]:
    return queues.pop(chat_id, [])
