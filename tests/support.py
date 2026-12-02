import json
import threading
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from booth.http import JsonHandler, LocalServer, serve_booth
from listening.http import post_json, serve_listening
from programme.positions import Problem


def example(filename):
    path = Path(__file__).resolve().parents[1] / 'examples' / filename
    return json.loads(path.read_text(encoding='utf-8'))


class RelayHandler(JsonHandler):
    def route(self, path, body):
        before = self.server.before.pop(path, None)
        if before is not None:
            before()
        payload = post_json(self.server.target, path, **body)
        self.drop_reply = path in self.server.drop_after
        if self.drop_reply:
            self.server.drop_after.remove(path)
        return payload

    def send_payload(self, status, payload):
        if not getattr(self, 'drop_reply', False):
            super().send_payload(status, payload)


class StudioTests(unittest.TestCase):
    desk_id = None

    def setUp(self):
        run = TemporaryDirectory()
        self.addCleanup(run.cleanup)
        self.booth_path = Path(run.name) / 'booth.sqlite'
        self.listening_path = Path(run.name) / 'listening.sqlite'
        self.after_frame = None
        self.services = []
        self.addCleanup(self.stop_services)
        self.start_services()

    def launch(self, server):
        thread = threading.Thread(target=server.serve_forever, kwargs={'poll_interval': 0.01})
        thread.start()
        self.services.append((server, thread))
        return server

    def start_services(self):
        self.booth = self.launch(serve_booth(self.booth_path, 0, after_frame=self.after_frame))
        relay = LocalServer(0, RelayHandler)
        relay.target = self.booth.server_port
        relay.before = {}
        relay.drop_after = set()
        self.relay = self.launch(relay)
        self.listener = self.launch(
            serve_listening(self.listening_path, 0, self.relay.server_port, desk_id=self.desk_id)
        )

    def stop_services(self):
        while self.services:
            server, thread = self.services.pop()
            server.shutdown()
            server.server_close()
            thread.join()

    def reopen(self):
        self.stop_services()
        self.start_services()

    def b(self, path, **body):
        return post_json(self.booth.server_port, path, **body)

    def l(self, path, **body):
        return post_json(self.listener.server_port, path, **body)

    def reject(self, client, path, code, status, **body):
        with self.assertRaises(Problem) as caught:
            client(path, **body)
        self.assertEqual((caught.exception.code, caught.exception.status), (code, status))

    def open_studio(self, round_id='R', sheet=None):
        if sheet is None:
            sheet = example('sheet.json')
        self.b('/load', **sheet)
        return self.b('/open', round_id=round_id, sheet_id=sheet['sheet_id'])

    def sample(self, samples, cue_id='A', round_id='R'):
        return self.b('/sample', round_id=round_id, cue_id=cue_id, samples=samples)

    def cut(self, action, control_id, round_id='R'):
        return self.b('/cut', round_id=round_id, control_id=control_id, action=action)

    def offer(self, start, stop, round_id='R'):
        return self.b('/offer', round_id=round_id, start=start, stop=stop)

    def send(self, fragment, round_id='R'):
        return self.l('/receive', round_id=round_id, fragment=fragment)

    def claim(self, claim_id, round_id='R'):
        return self.l('/claim', round_id=round_id, claim_id=claim_id)

    def receipts(self, round_id='R'):
        return self.l('/deliveries', round_id=round_id)['receipts']

    def delivered(self, claim_id, fragment):
        result = self.claim(claim_id)
        self.assertEqual(result['status'], 'delivered')
        self.assertEqual(result['receipt']['claim_id'], claim_id)
        self.assertEqual(result['receipt']['fragment'], fragment)
        return result['receipt']

    def close_studio(self, close_id='end', round_id='R'):
        return self.l('/close', round_id=round_id, close_id=close_id)


def span(fragment):
    source = fragment['source']
    return [source['start'], source['stop']]
