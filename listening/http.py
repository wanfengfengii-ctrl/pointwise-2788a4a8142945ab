import argparse
import json
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, Request, build_opener

from booth.http import JsonHandler, LocalServer, fields
from closing.readback import read_handover_book
from closing.service import close_round, read_close_attempt
from listening.claims import claim_next, reclaim_delivery
from listening.intake import parse_fragment, receive_fragment
from listening.receipts import list_deliveries
from listening.sequence import next_ready_fragment
from listening.store import initialize_listening_store, listening_transaction
from listening.takeover import request_takeover
from programme.positions import Problem, require_id


def post_json(port, path, **body):
    request = Request(
        f'http://127.0.0.1:{port}{path}', data=json.dumps(body).encode('ascii'),
        headers={'Content-Type': 'application/json'}, method='POST',
    )
    client = build_opener(ProxyHandler({}))
    try:
        with client.open(request, timeout=10) as reply:
            return json.load(reply)
    except HTTPError as exc:
        with exc:
            payload = json.load(exc)
        raise Problem(exc.code, payload['error'], payload['message']) from exc
    except (URLError, OSError, ValueError) as exc:
        raise Problem(503, 'service_unavailable', 'loopback service did not return a valid response') from exc


class ListeningHandler(JsonHandler):
    def booth_call(self, path, **body):
        return post_json(self.server.booth_port, path, **body)

    def receive(self, round_id, payload):
        fragment = parse_fragment(round_id, payload)
        occurrence = fragment.source.occurrence_id
        try:
            evidence = self.booth_call('/source', round_id=round_id, occurrence_id=occurrence)
        except Problem as exc:
            if exc.code == 'unknown_occurrence':
                raise Problem(409, 'source_mismatch', 'occurrence was not offered in this round') from exc
            raise
        inventory = self.booth_call('/inventory', round_id=round_id)
        with listening_transaction(self.server.db_path, write=True) as db:
            receive_fragment(db, fragment, evidence)
            delivered = list_deliveries(db, round_id)
            if any(receipt.fragment['source']['occurrence_id'] == occurrence for receipt in delivered):
                return {'status': 'delivered', 'occurrence_id': occurrence}
            next_item = next_ready_fragment(db, round_id, inventory).fragment
            status = 'received' if next_item is not None and next_item.source.occurrence_id == occurrence else 'waiting'
            return {'status': status, 'occurrence_id': occurrence}

    def route(self, path, body):
        db_path = self.server.db_path
        if path == '/receive':
            return self.receive(*fields(body, 'round_id', 'fragment'))
        if path == '/claim':
            return claim_next(db_path, *fields(body, 'round_id', 'claim_id'), self.booth_call, self.server.desk_id)
        if path == '/close':
            return close_round(db_path, *fields(body, 'round_id', 'close_id'), self.booth_call, self.server.desk_id)
        if path == '/takeover':
            return request_takeover(
                db_path, *fields(body, 'round_id', 'takeover_id', 'from_desk', 'to_desk'),
                self.booth_call, self.server.desk_id,
            )
        with listening_transaction(db_path) as db:
            if path == '/reclaim':
                return reclaim_delivery(db, *fields(body, 'round_id', 'delivery_id'))
            if path == '/deliveries':
                round_id, = fields(body, 'round_id')
                require_id(round_id, 'round_id')
                return {'receipts': [receipt.payload() for receipt in list_deliveries(db, round_id)]}
            if path == '/book':
                return read_handover_book(db, *fields(body, 'book_id'))
            if path == '/close-attempt':
                return read_close_attempt(db, *fields(body, 'round_id', 'close_id'))
        raise Problem(404, 'unknown_route', 'no such listening route')


def serve_listening(db_path, port, booth_port, desk_id=None):
    initialize_listening_store(db_path)
    server = LocalServer(port, ListeningHandler)
    server.db_path = db_path
    server.booth_port = booth_port
    server.desk_id = desk_id
    return server


def main():
    parser = argparse.ArgumentParser(description='Run the reading studio listening service on loopback')
    parser.add_argument('--db', required=True)
    parser.add_argument('--port', required=True, type=int)
    parser.add_argument('--booth-port', required=True, type=int)
    parser.add_argument('--desk-id')
    options = parser.parse_args()
    with serve_listening(options.db, options.port, options.booth_port, desk_id=options.desk_id) as server:
        server.serve_forever()


if __name__ == '__main__':
    main()
