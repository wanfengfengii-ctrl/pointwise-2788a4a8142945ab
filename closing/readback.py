from closing.books import read_book_snapshot
from programme.positions import Problem, require_id


def read_handover_book(db, book_id):
    require_id(book_id, 'book_id')
    book = read_book_snapshot(db, book_id)
    if book is None:
        raise Problem(404, 'unknown_book', 'no signed handover book with this number')
    return book.payload()
