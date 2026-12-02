import argparse
import json
import threading
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from booth.boundaries import read_boundaries
from booth.control import apply_cut, read_cut_result
from booth.desks import record_desk_delivery, record_desk_takeover
from booth.samples import read_raw_range
from booth.store import booth_transaction, initialize_booth_store
from booth.takes import accept_take, finish_interrupted_takes, read_take
from programme.cues import claim_cue
from programme.positions import Problem, Reply
from programme.rounds import open_round, read_round, seal_round
from programme.sheets import load_sheet
from release.dispatch import offer_period, read_dispatch, read_release_inventory


def fields(body, *names):
    for name in names:
        if name not in body:
            raise Problem(400, 'invalid_input', f'missing field {name}')
    return tuple(body[name] for name in names)


class JsonHandler(BaseHTTPRequestHandler):
    def read_body(self):
        try:
            length = int(self.headers.get('Content-Length', ''))
            if length < 0:
                raise ValueError('negative length')
            data = self.rfile.read(length)
            if len(data) != length:
                raise ValueError('incomplete body')
            body = json.loads(data.decode('utf-8'))
        except (ValueError, RecursionError) as exc:
            raise Problem(400, 'invalid_json', 'request must have a complete UTF-8 JSON body') from exc
        if not isinstance(body, dict):
            raise Problem(400, 'invalid_json', 'request JSON must be an object')
        return body

    def do_POST(self):
        try:
            payload = self.route(self.path, self.read_body())
        except Problem as exc:
            status, payload = exc.status, exc.body()
        else:
            if isinstance(payload, Reply):
                status, payload = payload.status, payload.payload
            else:
                status = 200
        try:
            self.send_payload(status, payload)
        except (BrokenPipeError, ConnectionResetError):
            self.close_connection = True

    def send_payload(self, status, payload):
        encoded = json.dumps(payload).encode('ascii')
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)

    def log_request(self, code='-', size='-'):
        return None


class LocalServer(ThreadingHTTPServer):
    daemon_threads = False

    def __init__(self, port, handler):
        super().__init__(('127.0.0.1', port), handler)


def _round_raw(db, round_id, start, stop):
    read_round(db, round_id)
    return {'frames': read_raw_range(db, round_id, start, stop)}


def _round_boundaries(db, round_id):
    read_round(db, round_id)
    return {'boundaries': [asdict(cut) for cut in read_boundaries(db, round_id)]}


class BoothHandler(JsonHandler):
    routes = {
        '/load': (load_sheet, ('sheet_id', 'cues'), True),
        '/round': (read_round, ('round_id',), False),
        '/cue': (claim_cue, ('round_id', 'cue_id'), True),
        '/take': (read_take, ('round_id', 'take_id'), False),
        '/raw': (_round_raw, ('round_id', 'start', 'stop'), False),
        '/cut': (apply_cut, ('round_id', 'control_id', 'action'), True),
        '/cut-result': (read_cut_result, ('round_id', 'control_id'), False),
        '/boundaries': (_round_boundaries, ('round_id',), False),
        '/offer': (offer_period, ('round_id', 'start', 'stop'), True),
        '/source': (read_dispatch, ('round_id', 'occurrence_id'), False),
        '/inventory': (read_release_inventory, ('round_id',), False),
        '/seal': (seal_round, ('round_id', 'revision', 'close_id'), True),
        '/desk-claim': (record_desk_delivery, ('round_id', 'desk_id', 'claim_id', 'occurrence_id'), True),
        '/desk-takeover': (record_desk_takeover, ('round_id', 'takeover_id', 'from_desk', 'to_desk'), True),
    }

    def route(self, path, body):
        if path == '/sample':
            args = fields(body, 'round_id', 'cue_id', 'samples')
            with self.server.capture_lock:
                return asdict(accept_take(self.server.db_path, *args, after_frame=self.server.after_frame))
        if path == '/open':
            args = fields(body, 'round_id', 'sheet_id')
            with booth_transaction(self.server.db_path, write=True) as db:
                return asdict(open_round(db, *args, initial_desk=body.get('initial_desk')))
        route = self.routes.get(path)
        if route is None:
            raise Problem(404, 'unknown_route', 'no such booth route')
        operation, names, write = route
        with booth_transaction(self.server.db_path, write=write) as db:
            result = operation(db, *fields(body, *names))
            if isinstance(result, dict):
                return result
            if hasattr(result, 'payload'):
                return result.payload()
            return asdict(result)


def serve_booth(db_path, port, *, after_frame=None):
    server = LocalServer(port, BoothHandler)
    try:
        initialize_booth_store(db_path)
        finish_interrupted_takes(db_path)
    except BaseException:
        server.server_close()
        raise
    server.db_path = db_path
    server.capture_lock = threading.Lock()
    server.after_frame = after_frame
    return server


def main():
    parser = argparse.ArgumentParser(description='Run the reading studio booth on loopback')
    parser.add_argument('--db', required=True)
    parser.add_argument('--port', required=True, type=int)
    options = parser.parse_args()
    with serve_booth(options.db, options.port) as server:
        server.serve_forever()


if __name__ == '__main__':
    main()
