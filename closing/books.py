import json
from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class HandoverBook:
    book_id: str
    round_id: str
    sealed_by: str
    revision: int
    last_open_cue: dict
    end: int
    entries: list[dict]

    def payload(self):
        return asdict(self)


def save_book(db, inventory, seal, deliveries):
    round_id = inventory['round_id']
    book = HandoverBook(
        f'book:{round_id}', round_id, seal['sealed_by'], inventory['revision'],
        inventory['last_open_cue'], inventory['end'], [receipt.payload() for receipt in deliveries],
    )
    db.execute('INSERT INTO books VALUES (?, ?, ?)', (book.book_id, round_id, json.dumps(book.payload())))
    return book


def read_book_snapshot(db, book_id):
    row = db.execute('SELECT snapshot FROM books WHERE book_id = ?', (book_id,)).fetchone()
    return HandoverBook(**json.loads(row['snapshot'])) if row is not None else None


def book_for_round(db, round_id):
    row = db.execute('SELECT book_id FROM books WHERE round_id = ?', (round_id,)).fetchone()
    return read_book_snapshot(db, row['book_id']) if row is not None else None
